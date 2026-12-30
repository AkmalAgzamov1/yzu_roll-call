import unittest
from datetime import datetime
from unittest import mock
import watcher as w

N = lambda *labels: [(l, (0, 100, 100, 150), False) for l in labels]
CLOSED = N("At the moment（ 2026-12-30 14:37 ）\nthere is no roll call activity for this class or the roll call activity has just ended.\n", "Close")
COURSES = N("Navigate up", "My Courses", "Timetable", "Roll Call", "Lecture Material")
OPEN = N("Navigate up", "Introduction to Computer Networks", "Submit")   # guess: real one not seen yet


class T(unittest.TestCase):
    def test_classify(self):
        for nodes, want in [(CLOSED, "closed"), (COURSES, "courses"), (N("My Courses", "Library", "Logout"), "home"),
                            (N("Yuan Ze University isn't responding", "Close app", "Wait"), "anr"),
                            (N("Navigate up", "*", "*", "*"), "loading"), ([], "loading"),
                            (N("Phone", "Google search"), "launcher"), (OPEN, "other")]:
            self.assertEqual(w.classify(nodes), want)

    def test_never_taps_other_buttons(self):
        with mock.patch.object(w, "adb") as adb:
            for label in ("Submit", "Logout", "Close app", "OK", "Course Selection", ""):
                with self.assertRaises(RuntimeError):
                    w.tap(N(label), label)
            adb.assert_not_called()

    def run_check(self, screens):
        with mock.patch.object(w, "screen", side_effect=screens), mock.patch.object(w, "adb"), \
             mock.patch.object(w, "log"), mock.patch.object(w.time, "sleep"), \
             mock.patch.object(w, "tap", wraps=w.tap) as tap:
            return w.check(), [c.args[1] for c in tap.call_args_list]

    def test_check(self):
        self.assertEqual(self.run_check([COURSES, N("*"), CLOSED]), ("closed", ["Roll Call", "Close"]))
        self.assertEqual(self.run_check([COURSES, OPEN, OPEN, OPEN]), ("open", ["Roll Call", "Navigate up"]))
        # half-loaded page followed by the "no roll call" message is not an alert
        self.assertEqual(self.run_check([COURSES, OPEN, OPEN, CLOSED])[0], "closed")

    def test_schedule(self):
        at = lambda d, h, m: w.current_class(datetime(2026, 12, d, h, m, tzinfo=w.TAIPEI))   # 28 = Monday
        self.assertIn("Mandarin", at(30, 16, 5))
        self.assertIn("Computer Networks", at(30, 12, 0))
        for args in [(30, 14, 37), (30, 16, 4), (30, 18, 1), (27, 10, 0)]:
            self.assertIsNone(at(*args))

    def watch(self, results):
        class Stop(Exception): pass
        with mock.patch.object(w, "check", side_effect=results), mock.patch.object(w, "log"), \
             mock.patch.object(w, "current_class", return_value="X"), \
             mock.patch.object(w, "notify", return_value=True) as n, \
             mock.patch.object(w.time, "sleep", side_effect=[None] * (len(results) - 1) + [Stop]):
            with self.assertRaises(Stop):
                w.watch({})
        return [c.args[1][0] for c in n.call_args_list]

    def test_alerts(self):
        F = w.CheckFailed("x")
        self.assertEqual(self.watch(["closed", "closed"]), [])
        self.assertEqual(self.watch(["open"] * 5), ["🔔"] * 3)
        self.assertEqual(self.watch(["open", "closed", "open"]), ["🔔"] * 2)
        self.assertEqual(self.watch([F, F, F, F, "closed"]), ["⚠", "✅"])


unittest.main()
