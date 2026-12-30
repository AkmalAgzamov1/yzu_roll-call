"""YZU roll call watcher.

During class times, once a minute, opens the Roll Call page of the YZU app in the
Android emulator and sends a Telegram message if a roll call seems to be open.
It never checks in: tap() refuses anything outside SAFE_TAPS.

  python watcher.py --setup   connect your Telegram bot (token is typed hidden)
  python watcher.py --once    one check right now, result printed only
  python watcher.py           watch during class times
"""
import argparse, getpass, json, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

DIR = Path(__file__).resolve().parent
CONFIG, LOG = DIR / "config.json", DIR / "watcher.log"
SERIAL, APP = "emulator-5580", "edu.yzu.mobileportal"
ACTIVITY = APP + "/crc64c36255d77ffd7efd.MainActivity"
TAIPEI = timezone(timedelta(hours=8))
INTERVAL = 60          # seconds between checks
EARLY = 5              # start this many minutes before class
MAX_ALERTS = 3         # alerts per open roll call
FAILS_BEFORE_WARNING = 3

# Monday = 0. From the timetable in the app, semester 1151.
CLASSES = {
    0: [("09:10", "12:00", "Smart Manufacturing", "R3105"),
        ("15:10", "18:00", "Embedded System Design and Practice", "R1008")],
    1: [("09:10", "12:00", "English Presentation Skills", "R1109"),
        ("13:10", "16:00", "Introduction to Artificial Intelligence", "R5003")],
    2: [("09:10", "12:00", "Introduction to Computer Networks", "R70110"),
        ("16:10", "18:00", "Mandarin Chinese(II)", "R2103")],
    3: [("09:10", "12:00", "Academic English Writing", "R1115"),
        ("13:10", "16:00", "Service and Technology Management", "R1501B")],
    4: [("13:10", "16:00", "Next Generation Networking", "R1102")],
}

# The only things this script may ever tap. "Close" only on the "no roll call" message.
SAFE_TAPS = {"My Courses", "Roll Call", "Close", "Navigate up", "Wait"}
CLOSED_TEXT = "no roll call activity"


class CheckFailed(Exception):
        pass


def log(msg):
    line = f"{datetime.now(TAIPEI):%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


# ---------- emulator ----------
def adb(*args, timeout=20):
    try:
        p = subprocess.run(["adb", "-s", SERIAL, *args], capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise CheckFailed("the emulator is not answering")
    if p.returncode:
        raise CheckFailed("adb: " + p.stderr.decode("utf-8", "replace").strip()[:150])
    return p.stdout.decode("utf-8", "replace")


def parse(xml):
    """[(label, (x1, y1, x2, y2), clickable)] for every labelled element."""
    nodes = []
    for n in ET.fromstring(xml[xml.index("<?xml"):]).iter("node"):
        label = (n.get("text") or n.get("content-desc") or "").strip()
        if label:
            box = tuple(map(int, re.findall(r"\d+", n.get("bounds"))))
            nodes.append((label, box, n.get("clickable") == "true"))
    return nodes


def screen():
    # Remove the old dump first, so a failed dump can never be read as a fresh screen.
    out = adb("shell", "rm -f /sdcard/w.xml; uiautomator dump /sdcard/w.xml >/dev/null 2>&1; cat /sdcard/w.xml 2>/dev/null; true")
    try:
        return parse(out)
    except (ValueError, ET.ParseError):
        return []


def tap(nodes, label):
    if label not in SAFE_TAPS:
        raise RuntimeError(f"refusing to tap {label!r}")
    for text, (x1, y1, x2, y2), clickable in nodes:
        if text == label:
            # Menu labels sit under their icon; the icon is the button.
            y = (y1 + y2) // 2 if clickable else y1 - 85
            adb("shell", "input", "tap", str((x1 + x2) // 2), str(y))
            return
    raise CheckFailed(f"button {label!r} not found")


def classify(nodes):
    """Which screen is this? See the tests for real examples."""
    labels = [t for t, _, _ in nodes]
    text = " ".join(labels)
    if CLOSED_TEXT in text.lower():
        return "closed"
    if "isn't responding" in text:
        return "anr"
    if "Roll Call" in labels and "Timetable" in labels:
        return "courses"
    if "My Courses" in labels and "Logout" in labels:
        return "home"
    if "Login" in labels or "Password" in labels:
        return "login"
    if any(l in labels for l in ("Phone", "Google search")):
        return "launcher"
    content = [l for l in labels if l not in ("Navigate up", "*") and l.strip("*-_ \n\r")]
    return "other" if content else "loading"


def goto_courses():
    """Get to the My Courses menu from wherever the app is."""
    end, backs = time.time() + 45, 0
    while time.time() < end:
        nodes = screen()
        where = classify(nodes)
        if where == "courses":
            return nodes
        if where == "login":
            raise CheckFailed("the app is logged out, log in again in the emulator")
        if where == "home":
            tap(nodes, "My Courses")
        elif where == "closed":
            tap(nodes, "Close")
        elif where == "anr":
            tap(nodes, "Wait")
        elif where == "launcher":
            adb("shell", "am", "start", "-n", ACTIVITY)
            time.sleep(3)
        elif backs < 3 and any(l == "Navigate up" for l, _, _ in nodes):
            tap(nodes, "Navigate up")
            backs += 1
        elif backs >= 3 or where == "other":
            adb("shell", "am", "force-stop", APP)
            adb("shell", "am", "start", "-n", ACTIVITY)
            backs = 0
            time.sleep(5)
        time.sleep(1.5)
    raise CheckFailed("could not reach the My Courses page")


def check():
    """'closed' or 'open'. Raises CheckFailed when it cannot tell."""
    tap(goto_courses(), "Roll Call")
    end, seen = time.time() + 25, 0
    while time.time() < end:
        time.sleep(1.5)
        nodes = screen()
        where = classify(nodes)
        if where == "closed":
            tap(nodes, "Close")
            return "closed"
        if where == "anr":
            tap(nodes, "Wait")
        elif where == "other":
            seen += 1
            if seen >= 3:      # stayed for 3 looks in a row: not a page still loading
                log("page text: " + " | ".join(l.replace("\n", " ") for l, _, _ in nodes)[:600])
                if any(l == "Navigate up" for l, _, _ in nodes):
                    tap(nodes, "Navigate up")
                return "open"
            continue
        seen = 0
    raise CheckFailed("the Roll Call page did not load")


# ---------- schedule and alerts ----------
def current_class(now):
    for start, end, name, room in CLASSES.get(now.weekday(), []):
        s = datetime.strptime(start, "%H:%M").time()
        e = datetime.strptime(end, "%H:%M").time()
        begin = datetime.combine(now.date(), s, now.tzinfo) - timedelta(minutes=EARLY)
        if begin <= now <= datetime.combine(now.date(), e, now.tzinfo):
            return f"{name} ({room})"
    return None


def telegram(token, method, **params):
    data = urllib.parse.urlencode(params).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/{method}", data, timeout=15) as r:
            return json.load(r)["result"]
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Telegram error {e.code}") from None
    except OSError as e:
        raise RuntimeError(f"no connection to Telegram ({type(e).__name__})") from None


def notify(cfg, text):
    for attempt in range(3):
        try:
            telegram(cfg["token"], "sendMessage", chat_id=cfg["chat_id"], text=text)
            return True
        except RuntimeError as e:
            log(f"alert not sent: {e}")
            time.sleep(3)
    return False


def setup():
    token = getpass.getpass("Paste the bot token from @BotFather (it stays hidden), then Enter: ").strip()
    bot = telegram(token, "getMe")["username"]
    print(f"Bot found. Open https://t.me/{bot} , press Start and send it any message. Waiting up to 2 minutes...")
    end = time.time() + 120
    while time.time() < end:
        for u in telegram(token, "getUpdates"):
            chat = u.get("message", {}).get("chat", {})
            if chat.get("type") == "private":
                cfg = {"token": token, "chat_id": chat["id"]}
                CONFIG.write_text(json.dumps(cfg), encoding="utf-8")
                print("Test message sent, all set." if notify(cfg, "✅ YZU roll call alerts are connected.") else "Could not send the test message.")
                return
        time.sleep(2)
    sys.exit("No message arrived. Run --setup again.")


def watch(cfg):
    log("watching")
    alerts = fails = 0
    while True:
        started, lesson = time.time(), current_class(datetime.now(TAIPEI))
        if not lesson:
            alerts = fails = 0
        else:
            try:
                state = check()
                log(f"{lesson}: {state}")
                if fails >= FAILS_BEFORE_WARNING:
                    notify(cfg, "✅ Roll call checks are working again.")
                fails = 0
                if state == "closed":
                    alerts = 0
                elif alerts < MAX_ALERTS and notify(cfg, f"🔔 Roll call looks open: {lesson}. Check in on your phone now!"):
                    alerts += 1
            except CheckFailed as e:
                fails += 1
                log(f"{lesson}: check failed: {e}")
                if fails == FAILS_BEFORE_WARNING:
                    notify(cfg, f"⚠️ I can't check roll call right now ({e}). Watch the app yourself.")
        time.sleep(max(1, INTERVAL - (time.time() - started)))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--setup", action="store_true")
    p.add_argument("--once", action="store_true")
    a = p.parse_args()
    if a.setup:
        setup()
    elif a.once:
        t = time.time()
        try:
            print(f"roll call: {check()} ({time.time() - t:.0f}s)")
        except CheckFailed as e:
            sys.exit(f"check failed: {e}")
    elif not CONFIG.exists():
        sys.exit("Telegram is not connected yet. Run: python watcher.py --setup")
    else:
        try:
            watch(json.loads(CONFIG.read_text(encoding="utf-8")))
        except KeyboardInterrupt:
            log("stopped")


if __name__ == "__main__":
    main()
