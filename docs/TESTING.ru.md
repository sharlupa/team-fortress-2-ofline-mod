# Проверки и приёмка

## Автоматические автономные проверки

```bash
python3 -m unittest discover -s tests -v
python3 scripts/build.py --scripting work/toolchain/addons/sourcemod/scripting
```

GUI при наличии DISPLAY и ImageMagick `import` для скриншота:

```bash
python3 scripts/gui_smoke.py --screenshot work/launcher.png
```

Без скриншота ImageMagick не нужен. Для headless CI потребуется X-сервер. В исходной среде проверка выполнена на локальном Xorg dummy-display и системном Python с Tk 8.6. Shared desktop computer-use tool отказал при инициализации; вместо этого GUI действительно был запущен на отдельном X-display, не заменён статичным макетом.

Результаты проверяют: отсутствие overspend при конкурентных покупках; exactly-once расход case/key; rollback при отказе RNG; сохранения после restart; идемпотентность событий/ротацию/partial write; SQLite backup c WAL; read-only importer; pool concurrency; отказ установки в client tree/через symlink; конфликты манифеста; сохранение изменённых/unrelated файлов при uninstall; ограничения запуска. Они не проверяют игровой баланс или TF2 ABI.

Регрессия запуска Linux: при соседних `srcds_run`, `srcds_run_64` и `srcds_linux64` выбирается x64 wrapper; legacy-only установка отвергается. Отдельный процесс fixture проверяет, что прямой x64 fallback получает `LD_LIBRARY_PATH` с `bin/linux64` и сохраняет родительское окружение. Эти проверки предотвращают ошибку выбора из присланного лога, но не проверяют настоящую `replay_srv.so`.

Текущий GUI smoke проверяет отсутствие экранов покупок, два поля путей, ошибку пустого клиента, нормализацию серверной подпапки `tf`, поиск карт, автоматический путь сервера и вызов подготовки отдельным потоком с последующим запуском из main thread. Сохраняется существующий SQLite-инвентарь. Подготовка и запуск в этом тесте заменены явными fixtures; это не тест TF2 или штатного рюкзака.

Также открывается настоящее Tk-окно журналов: сверяются полный путь и отображение строки `FATAL ERROR: Could not load: replay_srv.so` из специально созданного fixture-файла. Частный пользовательский лог в репозиторий не добавляется.

`test_setup_runtime.py` воспроизводит присланную строку `ERROR! Failed to install app '232250' (Missing configuration)` в runner fixture. Проверяются ограниченные повторы, отказ считать exit 0 успехом без файлов/завершённого манифеста, отсутствие сетевых вызовов при повторном запуске, отмена молчащего дочернего процесса, повтор после отмены/недостатка места, SHA, опасные архивы и сохранение изменённых файлов. Миниатюрные архивы и srcds fixture не являются игровыми компонентами.

Регрессия конфликта `funcommands.games.txt`: owned gamedata остаётся без перезаписи при повторной подготовке и восстановлении `incomplete`; обычный повторный запуск готовой установки не вызывает сеть/переустановку. Отдельно проверяются отказ принять чужую gamedata, ссылка наружу и сохранение запрета на изменённые бинарники. Такой же файловый сценарий пройден на реальных закреплённых MM/SM/NavBot архивах, с тестовым комментарием в настоящем `funcommands.games.txt`. Это проверка установщика, не подлинности обновления или игрового ABI.

Дополнительно реальные закреплённые архивы MM/SM/NavBot распакованы установщиком совместно с менеджером: 1199 файлов без конфликтов. Настоящий SteamCMD bootstrap с `+quit` возвращает код 126 / Exec format error в среде разработки; app 232250 и матч поэтому не проверены. На машине пользователя SteamCMD из присланного лога проходит подключение — его ошибка Missing configuration проверяется отдельно от этой зависимости среды.

Ручной тест автоподготовки на целевой Linux-системе: начать с пустого `--state`, нажать «Играть», подтвердить отдельный сервер и установку закреплённых пакетов; отменить и продолжить загрузку; после успешного матча отключить сеть и повторить запуск. Сохранить setup/server/SM logs и runtime manifest. Не объявлять этот сценарий пройденным по результатам fixture-тестов.

## Обязательный runtime smoke

До статуса «играбельно» запишите TF2 build ID (серверная команда `version`), ОС/архитектуру, вывод `meta list`, `sm version`, `sm exts list`, `sm plugins list`, SHA NavBot и хеши map/mesh. Сохраните логи запуска и ошибок SM.

1. Сеть отключена, Steam Offline Mode заранее подготовлен. Запустить standalone server через launcher на `koth_viaduct`.
2. Подтвердить аргументы insecure/LAN/loopback, `sv_cheats 1` для блокировки обычного зачёта достижений, отсутствие listener на внешнем адресе. Подключиться единственным человеком. Несоответствие runtime guard должно отключать менеджер. Проверить, что gameplay не изменён cheat-командами, а официальные достижения не выдаются.
3. Проверить `status.cfg`: правильный UUID, nav loaded, ненулевые bots. В логах нет `unknown native`, invalid pointer, gamedata error или repeated runtime exception.
4. За 10–15 минут участники постепенно входят/выходят, лимиты соблюдаются, у ботов уникальные profile names; человек не теряет свой слот. После карты/перезапуска встреченный профиль имеет прежние имя/навык/предпочтение.
5. Проверить за RED и BLU достижение цели и завершение раунда. Застревание/path failure должно появляться в диагностике, а не скрываться телепортами.
6. С мостом оружия: текущий класс видит только свои schema-valid варианты в `!oc`. Проверить реальные атрибуты, ammo, meters и passives, а не только model/defindex. Набор бота соответствует классу; errors приводят к stock fallback с логом.
7. Совершить kill/assist/capture/defend/600 ally-healing, выиграть раунд. Проверить XP и coins после перезапуска. Dead Ringer fake death и self-heal не дают соответствующую награду. Повторное чтение одного journal не меняет баланс.
8. Остановить launcher. На Linux не остаётся дочернего srcds после остановки process group. Создать backup, восстановить в новом `--state`, сравнить профиль/пул/инвентарь.
9. Выполнить uninstall. Unrelated server cfg, изменённые пользователем owned-файлы и saves сохраняются. Оригинальный Steam-инвентарь/официальный ранг не меняются; обычная TF2 запускается через Steam без серверных плагинов.

## Карты и цели

Исходная таблица: `configs/map-regression.json`, все записи `untested`. Для принятия карты недостаточно получить `nav_loaded=1` или положительный preliminary audit.

| Режим | Что наблюдать в действительном матче |
|---|---|
| KOTH | Захват, защита, контратака, реальный отсчёт правильного командного таймера, победа |
| 5CP | Доступность следующей точки в цепочке, смена attack/defend, корректный respawn, не штурм закрытой точки |
| Attack/Defend | Обе команды, все этапы `cp_dustbowl`, открытие spawn/дверей и перенос Engineer-frontline |
| Payload | Push/defend, checkpoint, rollback, overtime и финальная точка |
| Multistage Payload | Все stages `pl_goldrush`, обновление cart/spawn/направления маршрутов |
| CTF | Захват, перенос, падение и возврат intel, корректный маршрут к capture zone |
| PLR | Обе тележки, необходимость push vs defend, финиш и overtime |
| Arena | Единственная жизнь, переход от боя к точке, отсутствие поведения, требующего respawn; CP fallback upstream требует особой проверки |
| SD / PASS Time / PD / RD | Настоящие специальные цели, перенос/доставка, опасные зоны, победа; отсутствие TDM fallback вместо цели |

Каждая карта: минимум 2 полных матча за каждую команду; многoэтапные — все этапы; nav-generation отдельно от hand-authored mesh. Записывайте долю stuck, objectives reached, время до первой meaningful action, errors и реальные выигранные/проигранные раунды. При провале укажите конкретный stage/zone и верните статус `failed`.

## ИИ по классам

| Класс | Минимальная проверка |
|---|---|
| Scout | Double jump/переходы, flank, cap, milk support, retreat при потере преимущества |
| Soldier | Blast jump между hints/на высоту, ammo/health threshold, вторичное оружие; Gardener — отдельный пока незавершённый тест |
| Pyro | Ограниченный reaction airblast/reflect, отсутствие реакции через стену, тушение Medic/Engineer; combo chain отдельно |
| Demoman | Sticky trap в проходе, detonations после реального обнаружения, shield charge/hybrid, корректные melee ranges |
| Heavy | Spin-up/позиция, дистанция, retreat, использование еды для союзника |
| Engineer | Build spot, upgrade/repair, teleporter routes, relocation, mini-sentry с Gunslinger |
| Medic | Разумный heal target, overheal, cover, escape, crossbow/Über и отсутствие знания невидимых врагов |
| Sniper | Подходящая линия видимости, смена позиции, реакции и human-limited aim без instant lock |
| Spy | Disguise/cloak, выбор жертвы, backstab angle, sap, уход после раскрытия, различия оружия |

Сравнивайте одинаковые seed/map/loadout для skill groups 0/5/10/15: reaction latency, decision success, objective contribution, retreat survival и ошибки позиционирования. Нельзя оценивать mastery только процентом попаданий.

## Производительность и обновления

Прогоны при 12/18/24 участниках, записать CPU model, memory, server tick/frame time p50/p95/p99, долю дорогих path queries, число видимых врагов и mesh size. Навигационная генерация измеряется отдельно. Не выдавать частоту population timer за ограничение стоимости всех native AI updates.

После любого обновления TF2/SM/MM/NavBot/gamedata сначала runtime smoke, затем регрессия затронутых классов/режимов. Скомпилированный `.smx` не гарантирует, что native extension смогла загрузиться и вызовы безопасны.
