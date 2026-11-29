# Установка TF2 Offline Casual на Windows x64

## Что понадобится

- Установленная в Steam **Team Fortress 2**. Запустите её один раз, чтобы Steam завершил первоначальную настройку.
- Установленный в Steam **Source SDK Base 2013 Multiplayer**. Найдите его в библиотеке Steam, включив фильтр **Инструменты**, и установите стандартную ветку без выбора бета-версии.
- **Python 3.11 или новее**. При установке с python.org включите **Add Python to PATH**. [Скачать Python](https://www.python.org/downloads/windows/).

## Первый запуск

1. Скачайте [архив Windows x64](https://github.com/sharlupa/team-fortress-2-ofline-mod/releases/download/v0.1.1-alpha/tf2-offline-casual-v0.1.1-alpha-windows-x86_64.zip) из раздела Assets.
2. Распакуйте весь архив в папку, куда у вас есть доступ на запись, например `C:\Games\TF2-Offline-Casual`.
3. Откройте Steam и оставьте его запущенным. В распакованной папке дважды щёлкните `launch.bat`.
4. В меню мода выберите **«Найти игру» → «Свободный» (Casual)**, отметьте карты и начните поиск. При первом поиске мод подготовит локальный сервер. Если для карты потребуется сгенерировать навигацию ботов, подключение может занять несколько минут.

Архив содержит DLL мода, Metamod, SourceMod и NavBot. Движок берётся из установленного SDK, карты и игровые ресурсы — из установленной TF2. Сохранения и журналы лежат в `work\user-data` внутри папки мода.

## Если запуск не удался

- **Python не найден.** Откройте новый `cmd` и проверьте `py -3 --version` или `python --version`. После установки Python заново откройте `launch.bat`.
- **Мод не нашёл TF2 или SDK.** Откройте в Steam «Свойства → Установленные файлы → Обзор», чтобы узнать фактические пути. Из папки мода выполните команду в `cmd`, подставив свои пути.

  ```bat
  launch.bat --tf2 "D:\SteamLibrary\steamapps\common\Team Fortress 2" --sdk-runtime "E:\SteamLibrary\steamapps\common\Source SDK Base 2013 Multiplayer"
  ```

- **Сервер не подготовился или матч не открылся.** Посмотрите `work\user-data\launcher.log` и `work\user-data\server.log`. Для следующего матча серверный журнал может лежать в `work\user-data\next-match\server.log`.

Это альфа-версия. Лаунчер и подготовка сервера из архива проверены под Wine. Полный матч на Windows ещё не проверен.

Для разработчиков есть [сборка из исходников](NATIVE_CASUAL.ru.md#windows-x64).
