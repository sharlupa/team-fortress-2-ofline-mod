# Архитектура первой версии

Уточнение интерфейса: Python/Tk используется для настройки и запуска, без экранов магазина/инвентаря. Требуются штатные VGUI-экраны TF2. Их подключение к локальному сохранению требует отдельного клиентского SDK-мода и ещё не реализовано; текущая схема ниже описывает существующий серверный прототип. Решение: [NATIVE_TF2_UI.ru.md](NATIVE_TF2_UI.ru.md).

```mermaid
flowchart LR
  U -->|первая установка: HTTPS / SteamCMD| P[Закреплённые MM / SM 1.13 / NavBot / app 232250]
  U[Python / Tk launcher] -->|cfg / process argv| S[Отдельный TF2 dedicated server]
  U --> DB[(Независимый SQLite)]
  S --> M[SourceMod Casual Manager]
  M -->|проверенные natives| N[NavBot C++ AI / navigation]
  M -->|необязательный server command| R[Randomizer + Econ Data]
  M -->|append-only JSONL / status.cfg| U
  C[Обычный TF2 client -insecure] -->|127.0.0.1:27015| S
```

В диаграмме отсутствует соединение с официальной экономикой. Сам клиент/Steam могут иметь собственные фоновые соединения, если запущены онлайн; для полностью офлайн-сеанса пользователь включает Steam Offline Mode после подготовки файлов. Наш runtime не требует внешнего сервиса, LLM или API.

## Структура репозитория

```text
offline_casual/
  cli.py                 команды установки, запуска, импорт, экономика
  gui.py                 отдельный локальный интерфейс Tk
  session.py             validation, manifest, launch, process lifecycle
  lifecycle.py           Linux identity/pidfd, orphan stop, stale marker, mutex
  setup_runtime.py       отдельный сервер: SteamCMD, пакеты, retry, cancel
  discovery.py           чтение Steam libraries / безопасный cfg import
  profiles.py            persistent bot pool, archetypes, NavBot difficulty
  catalog.py             адаптация закреплённого списка оружия
  keyvalues.py           строгий ограниченный reader/writer cfg
  storage.py             SQLite, transactions, idempotent rewards, backup
  data/economy.json      локальные цены и веса, не официальные odds
  data/runtime-linux.json версии, HTTPS URL и SHA256 Linux пакетов
sourcemod/scripting/
  offline_casual.sp       жизненный цикл, population, identities, menus
  include/offline_casual/
    guard.inc            dedicated / loopback / insecure guard
    navigation.inc       generation, diagnostics, preliminary connectivity
    loadouts.inc         optional Randomizer/Econ Data bridge
    rewards.inc          события и append-only journal
    tactics.inc          редкие skill-dependent decisions через perception
third_party/             закреплённые headers/configs и лицензии
configs/                 проверяемые примеры и manifest регрессии карт
scripts/                 provisioning, offline build, GUI smoke test
tests/                   реальные tests автономных операций
docs/                    исследование, установка, ограничения, regression
dependencies.lock.json   provenance и зафиксированный toolchain
build/                   скомпилированный smx и build report, generated
work/                    журналы, пользовательские сохранения, scratch
```

## Контракты модулей

**Casual Manager → NavBot:** конструктор `NavBot(name)`, `NavBotManager.GetNavBotByIndex`, `SetSkillLevel`, delayed `joinclass`, `SendPluginCommand(FOLLOW_ENTITY, ...)`. Менеджер не реализует собственную физику, стрельбу или A* параллельно NavBot. Не следует устанавливать рядом второй population/AI manager на тех же fake clients.

**Perception → дополнительные решения:** `GetPrimaryKnownThreatIndex(sensor, true)` и `IsAbleToSeeEntity(sensor, ally, true)`. Отступление к Medic / сопровождение Engineer — краткие plugin commands с cooldown 6–12 секунд. Они не передают неизвестных противников и не вмешиваются в прицеливание. Значения `style` и `cosmetic_theme` в SQLite пока metadata; не выдаются за реализованные отдельные поведения/outfits.

**Навигация:** `NavBotNavMesh.IsLoaded/Generate/GetNearestNavArea`, forwards stuck и compute-failure. При наличии более нового `ComputeTravelDistance` и `GetCostSoFar` проверка связности выполняется от одного spawn к не более 32 найденным целям; cost не учитывает всю физику класса, team restrictions и логику stages. В закреплённом release этих двух диагностических natives нет, проверка пропускается с сообщением. Результат никогда не переводит карту в `verified`.

**Loadouts:** базовый код не имеет зависимости от TF2Items native. Optional TF Econ Data natives помечены optional и проверяются через `GetFeatureStatus`. Мост в Randomizer использует реальные документированные `sm_rndsetweapon` и `sm_rndsetslotweapon`; команды формируются только из int userid и проверенного списка числовых defindex, без пользовательской строки консоли. Выдача ботам не применяется, если текущий класс отличается от профиля. Навыки handling конкретного оружия остаются в NavBot; наличие совместимого набора ещё не доказывает качественное поведение.

**Профили:** `Save.pool()` создаёт пул один раз в транзакции и сохраняет его в SQLite. Установка экспортирует KeyValues в независимый сервер. Повторная генерация при смене карты не происходит. В одной игре один profile ID не назначается двум управляемым ботам. Локальный metadata level не записывается в официальный scoreboard как Steam Casual rank.

**Server → Save:** JSONL-строка `{"id":"<session uuid>:<sequence>","kind":"kill"}`. Разрешённые kinds — kill, assist, capture, defend, heal, participation, win. Сервер пишет только события единственного loopback-человека. Heal учитывает союзника и не вознаграждает self-regen; Dead Ringer fake death пропускается. Sequence восстанавливается из append-only journal при reload плагина.

**Save → XP:** в одной SQL-транзакции `INSERT OR IGNORE` event ID и обновление XP/монет. Повторное воспроизведение после crash не начисляет награду второй раз. Курсор чтения учитывает inode/size и не потребляет неполную последнюю строку; идентификаторы защищают от повторной обработки после ротации. Журнал должен быть append-only: не редактируйте его на месте во время матча. Это локальное сохранение пользователя, а не система защиты от модификации офлайн-валюты.

**Economy:** покупки — условное SQL-списание при достаточном балансе и выдача в той же транзакции. Unbox — `BEGIN IMMEDIATE`, проверка и расход ровно одного case/key, выбор с заданными весами, вставка награды/истории. Ошибка random source или отсутствие consumable откатывает транзакцию. Backup использует SQLite backup API, включая незачекпойнченные WAL-данные.

**Profile importer:** только чтение libraryfolders/appmanifest и ограниченного набора числовых cfg-переменных: sensitivity, volume, fov_desired, fps_max, cl_autoreload. Нет входа в аккаунт, паролей, cookie, session token или выдуманного успешного получения GC-предметов. Результат — независимый snapshot в SQLite; он автоматически не применяется обратно в оригинальный cfg.

## Изоляция и жизненный цикл

Установщик отвергает каталог с клиентскими executable, appmanifest 440 и вложенность server/client. Дополнительные файлы пишутся только под отдельный server root, symlink-выход за root запрещён. Существующий посторонний/изменённый файл не перезаписывается. Манифест хранит SHA256; uninstall сохраняет изменения и локальные данные.

Сервер запускается argv-массивом, без shell-команды из пользовательской строки. Параметры жёстко задают loopback, insecure и LAN. Дополнительный runtime guard отказывает при несоответствии. `.offline-casual-running` исключает два управляемых сеанса на одном сервере. На POSIX создаётся отдельная process group; остановка отправляет сигнал всей группе, включая дочерний srcds. На Windows запускается dedicated executable напрямую.

Также устанавливается и проверяется `sv_cheats 1`: в официальном [achievement manager SDK](https://github.com/ValveSoftware/source-sdk-2013/blob/master/src/game/shared/achievementmgr.cpp) использование cheats отмечается для блокировки обычного зачёта достижений. Команды изменения урона/скорости/noclip не исполняются. Это дополнительная мера изоляции прогрессии; фактическое поведение retail TF2 необходимо подтвердить runtime-тестом. Сам факт запуска обычного клиента может отражаться в Steam playtime и локальных cfg — полностью исключить такие собственные записи клиента серверный плагин не может.

Лаунчер ждёт `status.cfg` с совпадающим session UUID и `nav_loaded=1`, затем может выдержать настоящий прогрев. Если NavBot/SM не загрузились, клиент автоматически не подключается к «якобы готовому» матчу. Нет синтетического server-ready ответа.

## Будущие интерфейсы

Следующая стадия ИИ должна расширять NavBot tasks/capabilities; отдельный C++ backend логично выделять только после подтверждения, что конкретного API не хватает. Backend косметики обязан проверять schema/equip-region conflicts, реальные particle IDs и отображение клиентом. Генератор поздних матчей должен выдавать типизированные mode snapshots, а каждый applicator — применять цели/таймеры/respawnrooms/stage и проверять инварианты. Эти модули пока не заменены псевдокодом или фиктивными success-флагами.
