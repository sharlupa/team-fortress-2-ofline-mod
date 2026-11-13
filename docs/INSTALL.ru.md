# Установка и первый матч

## Автоматический запуск: Linux x86-64

Обновите проект и запустите:

```bash
git pull --ff-only
./launch.sh
```

Лаунчер ищет установленную Steam TF2 и автоматически начинает подготовку/запуск. Чтобы сначала изменить настройки, откройте `python3 -m offline_casual gui` и нажмите **«Играть»** после выбора карты. Отдельных кнопок установки сервера/менеджера больше нет.

Если TF2 не найдена, выберите её через «Обзор…» **во второй строке «Клиент TF2 (app 440)»**. Первую строку можно оставить заполненной автоматически:

| Поле | Что выбрать | Пример Linux |
|---|---|---|
| **Сервер TF2 (app 232250)** — первая строка | По умолчанию уже указан отдельный каталог; он создаётся и заполняется автоматически | `<проект>/work/user-data/runtime/server` |
| **Клиент TF2 (app 440)** — вторая строка | Корень обычной Steam-игры: внутри `tf_linux64` и `tf` | `/home/user/.local/share/Steam/steamapps/common/Team Fortress 2` |

Нужны заранее установленная и один раз запущенная обычная TF2, работающий Steam, а для первой подготовки — интернет и минимум **20 ГиБ свободного места**. Steam Offline Mode настраивается обычными средствами Steam. Автоустановщик не входит в аккаунт: app 232250 скачивается через anonymous.

Кнопка «Играть» выполняет подготовку в фоновом потоке, затем запускает сервер. Она сначала использует `steamcmd` из PATH (в том числе уже работающий в Bedrock); если его нет, скачивает частную копию в `work/user-data/runtime/steamcmd`. Этой Linux-утилите нужны 32-битные системные библиотеки. Установщик не меняет системные пакеты или stratum. В присланном логе пользователя SteamCMD уже запускается и подключается, значит именно эта зависимость его текущую ошибку не объясняет.

Далее автоматически ставятся Metamod 1.12.0-git1229, SourceMod **1.13.0-git7492**, NavBot **0.1.2-pr2, sm-dev** и менеджер. URL и SHA256 закреплены в `offline_casual/data/runtime-linux.json`; непроверенный архив не устанавливается. После готовности ботов/навигации клиент TF2 запускается и подключается к loopback. Генерация отсутствующей `.smnav` включена по умолчанию и может занять несколько минут.

В первой строке нельзя указывать папку проекта, Steam или обычный TF2-клиент. Можно указать другой **пустой** отдельный каталог, уже установленный dedicated server или его существующую подпапку `tf`. Посторонние/изменённые файлы не затираются. Повторный запуск готового сервера не вызывает SteamCMD и не обращается к сети установщиком. Проверка Steam Offline Mode и настоящего матча на целевой системе всё ещё обязательна.

«Остановить» отменяет подготовку; уже скачанные пакеты и данные SteamCMD сохраняются. Повторное «Играть» продолжает установку. Прогресс виден в окне, подробности SteamCMD — `work/user-data/setup.log`; запуск сервера — `work/user-data/server.log`. Для другого `--state` пути относительны выбранному каталогу сохранения.

Лаунчер не содержит инвентаря/магазина: целевая интеграция использует штатные экраны TF2 и ещё разрабатывается. [Ограничения штатного интерфейса](NATIVE_TF2_UI.ru.md).

### Ошибка SteamCMD «Missing configuration»

В присланном логе anonymous login завершился успешно, но SteamCMD не получил конфигурацию app **232250** и не установил сервер. Этот ID менять на app 440 не нужно. Лаунчер явно задаёт платформу Linux, выполняет `app_info_update 1` и повторяет загрузку до трёх раз. Он проверяет не только код завершения, но и наличие серверных файлов и завершённый appmanifest. Повтор не гарантирует исправление постоянной ошибки на стороне Steam/соединения: после трёх неудач показываются ошибка и путь к логу. Глобальный Steam-кэш пользователя не удаляется.

## Системная зависимость лаунчера: Tk

Для CLI не нужен Tk. Для графического интерфейса нужны модуль `_tkinter`, совместимые системные Tcl/Tk и доступный графический сеанс. Ошибка `ImportError: libtk8.6.so: cannot open shared object file` означает, что загрузчик Python не нашёл требуемую библиотеку Tk; обновление исходников проекта само её не установит.

Проверьте используемый интерпретатор и загрузку библиотек:

```bash
python3 -m offline_casual diagnose-gui
python3 -c 'import sys; print(sys.executable)'
python3 -c 'import tkinter; print(tkinter.TkVersion)'
```

Команда `diagnose-gui` не открывает окно и не утверждает, что дисплей/шрифты доступны. На системах без Tk она возвращает код 2 с диагностикой; остальные команды CLI работают без графических зависимостей.

| Дистрибутив используемого Python | Установка средствами этого дистрибутива |
|---|---|
| Arch Linux | `sudo pacman -S tk` |
| Debian/Ubuntu | `sudo apt install python3-tk` |
| Fedora | `sudo dnf install python3-tkinter` |

В **Bedrock Linux** библиотека, установленная в другой stratum, может быть недоступна этому Python. Сначала определите stratum:

```bash
brl which python3
brl list
```

Если `brl which python3` показывает stratum с именем **arch**, используйте именно её:

```bash
sudo strat -r arch pacman -S tk
strat -r arch python3 -c 'import tkinter; print(tkinter.TkVersion)'
strat -r arch python3 -m offline_casual gui
```

`arch` здесь — пример имени stratum, а не автоматическое определение вашей системы. Для stratum Debian с именем `debian` команда установки будет `sudo strat -r debian apt install python3-tk`, а проверка/запуск — через `strat -r debian python3`. Выполняйте запуск из корня репозитория в своём пользовательском графическом сеансе; права администратора нужны только для установки системного пакета.

Если библиотека установлена, а ошибка сохраняется, проверьте Python и пакет Tk внутри одной stratum. Для Python собственной сборки системный пакет `_tkinter` от другого интерпретатора может не подходить. Не исправляйте зависимость символической ссылкой между несовместимыми версиями `libtk`: требуется согласованная сборка Python/Tcl/Tk. Руководство по контекстам Bedrock: [официальные команды `brl which` и `strat`](https://bedrocklinux.org/0.7/commands.html).

## Ручная подготовка: расширенный вариант / Windows

На Linux для обычного запуска этот раздел не нужен. На Windows автоподготовка пока отсутствует; требуется совместимая ручная серверная установка.

1. Установите TF2 (app 440), запустите её обычным способом, убедитесь, что Steam может затем работать в Offline Mode.
2. Установите TF2 dedicated server в **отдельный каталог**, например `D:\TF2OfflineServer` или `/games/tf2-offline-server`. Не копируйте мод в `Team Fortress 2/tf/custom` и не заменяйте клиентские DLL/SO.
3. Используйте официальный [SteamCMD](https://developer.valvesoftware.com/wiki/SteamCMD). Пример после установки SteamCMD:

```bash
steamcmd +force_install_dir /games/tf2-offline-server +login anonymous +app_info_update 1 +app_update 232250 validate +quit
```

На Windows запустите `steamcmd.exe` с соответствующим абсолютным `+force_install_dir`. Скачивание игры занимает существенное место; эта команда не выполнялась автоматически в разработческой среде.

4. В **серверную** папку `tf` установите [Metamod:Source](https://www.sourcemm.net/downloads.php), [SourceMod 1.13](https://www.sourcemod.net/downloads.php) и [NavBot sm-dev 0.1.2-pr2](https://github.com/caxanga334/NavBot/releases/tag/0.1.2-pr2). Для TF2 x64 нужны SM 1.13 с int64 Address и соответствующая SM-dev сборка NavBot. SM 1.12 не подходит этому плагину. Полный пакет NavBot содержит extension, gamedata, configs, data, translations; одного `.ext.so/.dll` недостаточно.
5. Заголовки API NavBot закреплены на `1b9a264b60d63932d0409d226402d8ee3a2f4054`; готовая Linux extension закреплена отдельно в runtime lock. Два более новых диагностических native в release отсутствуют, поэтому предварительный connectivity audit пропускается с сообщением, а не мешает загрузке менеджера. При сборке NavBot из source используйте [его build instructions](https://github.com/caxanga334/NavBot/tree/1b9a264b60d63932d0409d226402d8ee3a2f4054), matching MM/SM/HL2SDK. Наличие всех остальных нужных символов проверено в закреплённом бинарнике, но игровой runtime smoke всё равно нужен.
6. Необязательно: установите [Randomizer](https://github.com/FortyTwoFortyTwo/Randomizer), [TF Econ Data](https://github.com/nosoop/SM-TFEconData) и [TF2Attributes](https://github.com/FlaminSarge/tf2attributes), как требует README Randomizer. Мост менеджера выключает случайные triggers классов/оружия/косметики на данном сервере и использует прямую выдачу заданных наборов. Без этих компонентов базовые матчи используют штатные наборы NavBot; `--weapons` явно отключается с диагностикой.

Никакие пароли, Steam API keys и session tokens проекту не нужны. Первоначальная подготовка не считается офлайн-действием; после неё файлы и инструкции доступны локально.

## Сборка и установка менеджера

Из корня исходников:

```bash
python3 scripts/fetch_toolchain.py
python3 scripts/build.py --scripting work/toolchain/addons/sourcemod/scripting
python3 -m offline_casual install --server /games/tf2-offline-server --tf2 '/games/Team Fortress 2'
```

Если есть `build/offline_casual.smx` из пакета, повторная сборка не обязательна. Заголовки и соответствующий исходный код включены в пакет. Runtime-совместимость определяется игровым тестом, а не фактом успешной сборки.

`install` создаёт следующие owned-файлы:

```text
tf/addons/sourcemod/plugins/offline_casual.smx
tf/addons/sourcemod/configs/offline_casual/profiles.cfg
tf/addons/sourcemod/configs/offline_casual/weapons.cfg
tf/addons/sourcemod/configs/navbot/tf/bot_difficulty.custom.cfg
.offline-casual-install.json
```

`play` добавляет управляемый `configs/offline_casual/session.cfg`. При повторной установке изменённый пользователем файл не затирается: сделайте резервную копию, затем явно разрешите конфликт самостоятельно перемещением этого файла. Установщик не заменяет `gameinfo.txt`, `server.cfg`, Steam cfg или исходные game binaries.

## Запуск

```bash
python3 -m offline_casual maps --server /games/tf2-offline-server
python3 -m offline_casual play --server /games/tf2-offline-server --map koth_viaduct --min 6 --max 18 --tf2 '/games/Team Fortress 2'
```

Настройки:

| Флаг | Значение |
|---|---|
| `--performance low` | 12 maxplayers, population cycle 8 сек. |
| `--performance balanced` | 18 maxplayers, cycle 5 сек.; значение по умолчанию |
| `--performance high` | 24 maxplayers, cycle 3 сек. |
| `--min 6 --max 18` | Диапазон общего числа участников, включая человека; максимум не выше профиля |
| `--weapons` | Включить установленный мост Randomizer/Econ Data |
| `--generate-nav` | Если отсутствует mesh, вызвать генератор NavBot; может надолго блокировать сервер |
| `--warmup 120` | После загрузки nav дать настоящим ботам играть 120 секунд до входа человека |

Для полностью локальной игры включите Offline Mode в Steam. Лаунчер запускает dedicated с `-insecure -ip 127.0.0.1 -port 27015 +sv_lan 1 +sv_cheats 1`. `sv_cheats` используется для блокировки обычного зачёта достижений; команды изменения урона/скорости/noclip не выполняются. Если клиент указан, он запускается отдельно с `-insecure +connect 127.0.0.1:27015`. Обычный запуск TF2 из Steam не использует этот менеджер, поскольку плагины установлены только на отдельном сервере.

Лаунчер не умеет перенастраивать уже запущенный обычный TF2-клиент. Перед «Играть» завершите прежний клиент, чтобы новый запуск принял требуемые параметры. Запуск Steam и подготовка его Offline Mode выполняются обычными средствами Steam; проект не подменяет Steam API.

Без `--tf2` сервер работает до Ctrl+C, и подключиться можно вручную к loopback. GUI: `python3 -m offline_casual gui`; те же настройки доступны без консольных команд. В матче меню вызывается сообщением `!oc` или консольной `sm_oc`.

## Навигация

NavBot использует `tf/addons/sourcemod/data/navbot/tf/<map>.smnav`. Штатный `tf/maps/<map>.nav` не является тем же форматом. В upstream есть импорт; не переименовывайте `.nav` в `.smnav` вручную.

Если нет mesh, генерация запрашивается флагом или `sm_oc_nav_generate` из серверной консоли/локального меню. Полная генерация дорогая и не должна запускаться в середине важной игры. По окончании mesh нужно проверить обеими командами и на каждом этапе карты. Повторный запрос не запускается, пока текущая генерация считается активной; при её ошибке потребуется новый запуск/анализ лога.

Штатные навигационные hints TF2 для NavBot описаны в [его документации](https://github.com/caxanga334/NavBot/blob/1b9a264b60d63932d0409d226402d8ee3a2f4054/docs/navmesh/gamespecific/TF2.md). Начните с маленькой KOTH-карты, затем CP/PL, после этого проверяйте CTF/PLR/многоэтапные карты. Ни одна из них не помечена этим проектом как уже испытанная.

## Диагностика

Проверьте серверные `meta list`, `sm version`, `sm exts list`, `sm plugins list` и sourceMod error logs. Эти команды выполняются в локальной серверной консоли, а не на официальном сервере. Проверить наличие SM/MM можно только после загрузки карты.

| Симптом | Проверка |
|---|---|
| Нет `status.cfg` / клиент ждёт | `work/user-data/server.log`, gamedata errors, обязательные NavBot natives, загружен ли `.smx` |
| `Requires dedicated -insecure...` | Используйте launcher, loopback и LAN; listen server первой версией не поддерживается |
| `nav_loaded=0` | Mesh отсутствует/не читается/генерация не закончилась; смотрите error log и совместимость `.smnav` |
| Нет нестандартного оружия | Параметр `--weapons`, плагины Randomizer/Econ Data/Attributes, их gamedata, сообщения `weapon bridge disabled` |
| Бот сменил профильный класс | NavBot имеет собственный team-need class selector; предпочтение профиля не является жёстким запретом |
| XP не меняется | Launcher должен читать server `events.jsonl`; один loopback-человек, значимые события, тот же `--state` |
| Пустые русские подписи | Используйте Unicode-capable Tk со шрифтами; на проверенной Linux-среде работает `/usr/bin/python3` / Tk 8.6 |
| Running lock после аварии | Проверьте PID в `.offline-casual-running/pid` и отсутствие srcds/его child-процессов. Только затем удалите этот конкретный lock-каталог. Автоматического убийства процесса по устаревшему PID нет |

Если NavBot не загружается, не отключайте runtime guard и не переносите плагины в обычную онлайн-установку «для проверки». Исправьте совместимость отдельной серверной сборки.

## Сохранения

```bash
python3 -m offline_casual import-local '/games/Team Fortress 2'
python3 -m offline_casual set-level 42
python3 -m offline_casual backup /backups/offline-profile-2026-11-13.sqlite3
python3 -m offline_casual export /backups/offline-profile-2026-11-13.json
```

`set-level` меняет исключительно локальный XP; текущий ранг Steam импортировать из обычного cfg нельзя. Файл backup/export должен быть новым: чужой/существующий файл не перезаписывается. SQLite backup — полный восстанавливаемый save; JSON — читаемый экспорт, автоматического JSON import пока нет. Для восстановления остановите лаунчер и используйте **копию** backup как `profile.sqlite3` в новом пустом `--state`-каталоге; не смешивайте старые WAL/SHM с другим основным файлом.

Цены и таблица кейса: `offline_casual/data/economy.json`; это настройки проекта, без заявлений об официальных odds. Для изменения своего пула ботов сначала сделайте backup, редактируйте экспорт/профили в отдельной ветке; UI-редактор ботов ещё не реализован.

## Удаление

Остановите сервер и выполните `python3 -m offline_casual uninstall --server <separate server root>`. Изменённые owned-файлы сохранятся и будут перечислены. Все пользовательские сохранения, журналы и unrelated-файлы сохраняются. Для удаления MM/SM/NavBot используйте инструкции их пакетов в отдельном dedicated-каталоге. Самостоятельное удаление всей выделенной серверной установки допустимо после резервного копирования; обычную TF2 трогать не требуется.
