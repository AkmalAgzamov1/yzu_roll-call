# YZU roll call

Скрипт, который каждые 30–60 секунд проверяет, открыт ли roll call в приложении
YZU, и если да, шлёт уведомление в Telegram. Отмечаюсь я сам (пока что, потом допишем скрипт чтобы он сам подписывал от моего имени)
Статус: кода пока нет, проверяем, можно ли получать статус roll call с сервера.

## Осталось сделать

- [ ] Настроить HTTP Toolkit и подключить телефон
- [ ] Проверить приложение на телефоне: `adb shell pm path edu.yzu.mobileportal`
- [ ] Посмотреть, виден ли запрос при открытии страницы 點名
- [ ] Написать скрипт для сервера с уведомлением в Telegram
- [ ] Проверить на реальной паре

need to rent a cheap server to keep it working or leave my laptop on with the script running, 
второе плохая идея, но для первой версии сойдет.

Что уже выяснили, инструкции и запасной план: [NOTES.md](NOTES.md).

## Как запустить

Открой PowerShell, вставь всё сразу и нажми Enter:

```powershell
& "$env:USERPROFILE\.claude\scripts\start-emulator.ps1"
adb -s emulator-5580 wait-for-device shell -n 'until getprop sys.boot_completed | grep -q 1; do sleep 2; done'
cd "$env:USERPROFILE\Desktop\yzu_roll-call"
python watcher.py
```

Подожди пару минут, пока загрузится эмулятор. Когда появится `watching`, всё
работает: во время пар скрипт раз в минуту проверяет roll call и пишет в Telegram.
Вне пар он просто ждёт.

- Не закрывай PowerShell и эмулятор, свернуть можно. Ноут держи на зарядке и не
  закрывай крышку, иначе он уснёт и проверки остановятся.
- Остановить: `Ctrl + C`.
- Проверить прямо сейчас, не дожидаясь пары: `python watcher.py --once`.
- Запускай эмулятор только этой командой, не через Android Studio: он может
  откатиться к старому снимку, и приложение с входом пропадёт.

Один раз перед первым запуском:

1. В эмуляторе установи YZU App из Play Store и войди в свой аккаунт. Язык
   приложения: английский.
2. Подключи Telegram-бота: `python watcher.py --setup`.
