# Комплекты ботов

В каталоге 154 записи с комплектами, включая 36 новых сочетаний и одно прежнее альтернативное название набора Spy. Полный каталог находится в `offline_casual/profiles.py` и экспортируется в `bot_kits.cfg`. Ниже перечислены основные роли.

Выбор комплекта закреплён за ID профиля и классом. Сохранённые нестандартные наборы любимого класса сохраняются. Часть профилей со стандартным комплектом получает альтернативный при экспорте матча. У опытных профилей вероятность альтернативы выше.

Лобби подбирает новичков с навыком 0–4, опытных ботов с навыком 11–15 и игроков среднего уровня 5–10. Когда в нужной группе нет свободных профилей, берётся другой доступный бот. Между крайними уровнями время распознавания цели меняется с 1,00 до 0,20 секунды, скорость наведения с 65 до 485 градусов в секунду и интервал обновления точки прицеливания с 0,62 до 0,08 секунды. Предугадывание снарядов, уклонение и приоритет выстрелов в голову включаются на разных уровнях.

## Оформление оружия

Опытные боты получают совместимые окрашенные версии стандартного оружия из схемы TF2, несколько вариантов износа и рескины, включая праздничные модели. Особые механические комплекты сохраняют свои определения оружия. Шанс Strange и Killstreak растёт с уровнем и навыком. У ветеранов бывают Specialized и Professional Killstreak с блеском и эффектом серии. Killstreak использует штатные счётчики TF2. Strange считает настоящие убийства конкретным оружием на текущей карте, включая убийства ботов, и сохраняет счётчик между возрождениями. При смене карты счётчик начинается заново.

## Редкий Spy

KlownBot в Offline Casual использует ИИ Spy из NavBot с максимальным навыком. У него золотая сковородка Strange Killstreak, «Амбассадор», «Звон смерти», Hat of Cards с эффектом Burning Flames, Lurker’s Leathers и Sneaky Spats of Sneaking. NavBot выбирает жучок для построек, сковородку для удара в спину и револьвер по ситуации. Перед попыткой атаки Spy опускает взведённый «Звон смерти» обычным действием класса. Счётчик серии сбрасывается при смерти. Счётчик Strange продолжает считать убийства до смены карты.

Автоматический шанс составляет 0,1% при запуске матча. Чтобы вызвать его вручную, введи `sm_oc_rare_spy` в консоли TF2 или `!oc_rare_spy` в чате локального матча. В заполненном лобби он заменяет обычного бота. Одновременно может играть один KlownBot.

Ник меняется в поле `name` файла `configs/rare-spy.json`. Изменение подхватывается при запуске следующего матча. Поле `chance_per_10000` задаёт автоматический шанс. Значение `0` оставляет ручной вызов.

Оригинальный тренировочный мод для `tr_klownbot` можно скачать отдельно. [KlownBot на GameBanana](https://gamebanana.com/mods/600474)

## Источники и границы

- [Weapon Synergy, Technomancer/Pkms](https://steamcommunity.com/sharedfiles/filedetails/?id=287563704): идеи дополнения оружия, например Frontier Justice/Gunslinger, Jarate/Bushwacka и запасное огнестрельное оружие при ограниченном основном. Старые численные характеристики не переносятся.
- [Soldier Guide, nedoplatek](https://steamcommunity.com/sharedfiles/filedetails/?id=1599502959): разделение снаряжения на Roamer, Pocket и Banner, варианты Black Box/Concheror.
- [How to be a good Casual Medic, ostrich](https://steamcommunity.com/sharedfiles/filedetails/?id=3462472995): варианты четырёх медипушек и лечебного/вспомогательного оружия.
- Фактические ID, доступность классу, слоты и типы предметов проверяются по установленной схеме TF2 в SDK-сервере. Ни одно руководство не считается доказательством совместимости с текущей игрой.

Отдельной игровой проверки требуют связки с airblast, тримпинг, управление Wrangler и выбор подкласса по ситуации. У Market Gardener есть отдельная тактика ракетного прыжка и удара в воздухе.

Для Combo Pyro добавлена короткая последовательность, проверяющая текущее оружие (215/39/38). Профили навыка ниже 6 используют обычное поведение NavBot; у остальных есть дополнительная задержка реакции, вероятность попытки и пауза между попытками. После замеченного поджигания бот выбирает ракетницу, а при расстоянии до 90 единиц и навыке от 10 — Axtinguisher. Попытка обрывается при потере видимости, смене цели, неуязвимости, опасном здоровье, выходе из дистанции или истечении короткого срока. Преследование и прицеливание выполняет NavBot; дополнительных попаданий, поджиганий, урона или снап-поворотов код не создаёт.

Переключатель сервера: `oc_combo_pyro 0/1`, по умолчанию включён. `oc_tactics_status` сохраняет диагностические счётчики в `addons/sourcemod/data/offline_casual/tactics.cfg`; `oc_tactics_diagnostics 1` включает периодический экспорт. `flare_selected` и `melee_selected` подтверждают активное оружие; `flare_fired` — изменение штатного времени выстрела. Эти счётчики сами по себе не означают попадания. Демонстрационные перемещения и мишени из тестовой оснастки не входят в игровой плагин.

Medic с текущим Vaccinator (998) и навыком от 5 переключает сопротивление под активное оружие видимого уже замеченного противника. Проверяются огнестрельные семейства, ракетницы/гранатомёты и огнемёты/ракетницы Pyro; неизвестное оружие и ближний бой не превращаются в догадку по классу. Скрытый, замаскированный или невидимый враг не даёт сведений о своём настоящем оружии. При потере видимости выбор сохраняется до нового наблюдения.

Переключение идёт штатными нажатиями и отпусканиями reload, с зависящей от навыка задержкой. Поля сопротивления, заряда и здоровья код не записывает. Лечение, перемещение, выбор пациента и использование зарядов остаются у NavBot; пока активен заряд или другое оружие Medic, переключений нет. Новички пользуются обычным поведением. Серверный переключатель: `oc_vaccinator 0/1`, по умолчанию включён. Диагностика `oc_tactics_status` добавляет текущий/желаемый режим, число reload-входов и подтверждённых соответствий режима наблюдённому типу угрозы.

Полный список ниже — собственная подборка проекта с учётом руководств и схемы, не рейтинг популярности или эффективности. Учебное оружие без урона не используется.

## Scout

- `stock`: Scattergun (13) + Pistol (23) + Bat (0).
- `support`: Scattergun (13) + Mad Milk (222) + Fan O War (355).
- `duelist`: Scattergun (13) + Pretty Boy Pocket Pistol (773) + Boston Basher (325).
- `mobility`: Soda Popper (448) + Winger (449) + Atomizer (450).
- `close_pressure`: Force A Nature (45) + Pistol (23) + Wrap Assassin (648).
- `midrange`: Shortstop (220) + Flying Guillotine (812) + Wrap Assassin (648).
- `flank`: Back Scatter (1103) + Winger (449) + Holy Mackerel (221).

## Sniper

- `stock`: Sniper Rifle (14) + SMG (16) + Kukri (3).
- `jarate`: Sniper Rifle (14) + Jarate (58) + Bushwacka (232).
- `huntsman`: Huntsman (56) + SMG (16) + Kukri (3).
- `bushman`: Sniper Rifle (14) + Darwin Danger Shield (231) + Tribalman Shiv (171).
- `machina`: Machina (526) + SMG (16) + Bushwacka (232).
- `bazaar`: Bazaar Bargain (402) + Razorback (57) + Bushwacka (232).
- `classic`: Classic (1098) + Jarate (58) + Kukri (3).

## Soldier

- `stock`: Rocket Launcher (18) + Shotgun (10) + Shovel (6).
- `roamer`: Rocket Launcher (18) + Gunboats (133) + Escape Plan (775).
- `pocket`: Rocket Launcher (18) + Shotgun (10) + Disciplinary Action (447).
- `banner`: Rocket Launcher (18) + Buff Banner (129) + Escape Plan (775).
- `battalion`: Rocket Launcher (18) + Battalion Backup (226) + Disciplinary Action (447).
- `sustain`: Black Box (228) + Concheror (354) + Escape Plan (775).
- `direct_hit`: Direct Hit (127) + Shotgun (10) + Escape Plan (775).
- `gardener`: Rocket Launcher (18) + Gunboats (133) + Market Gardener (416). Подбирается для ботов с навыком от 8 из 15.

## Demoman

- `stock`: Grenade Launcher (19) + Stickybomb Launcher (20) + Bottle (1).
- `demoknight`: Ali Baba Wee Booties (405) + Chargin Targe (131) + Eyelander (132).
- `hybrid`: Grenade Launcher (19) + Tide Turner (1099) + Eyelander (132).
- `iron_bomber`: Iron Bomber (1151) + Stickybomb Launcher (20) + Bottle (1).
- `trapper`: Grenade Launcher (19) + Scottish Resistance (130) + Pain Train (154).
- `tide_knight`: Bootlegger (608) + Tide Turner (1099) + Claidheamh Mor (327).
- `explosive_hybrid`: Iron Bomber (1151) + Splendid Screen (406) + Half Zatoichi (357).

## Medic

- `stock`: Syringe Gun (17) + Medi Gun (29) + Bonesaw (8).
- `support`: Crusader Crossbow (305) + Medi Gun (29) + Amputator (304).
- `kritz`: Crusader Crossbow (305) + Kritzkrieg (35) + Ubersaw (37).
- `quickfix`: Crusader Crossbow (305) + Quick Fix (411) + Amputator (304).
- `vaccinator`: Crusader Crossbow (305) + Vaccinator (998) + Ubersaw (37).
- `survival`: Blutsauger (36) + Medi Gun (29) + Ubersaw (37).
- `mobile`: Overdose (412) + Quick Fix (411) + Amputator (304).

## Heavy

- `stock`: Minigun (15) + Shotgun (11) + Fists (5).
- `support`: Tomislav (424) + Sandvich (42) + Gloves of Running Urgently (239).
- `sustain`: Minigun (15) + Sandvich (42) + Gloves of Running Urgently (239).
- `ambush`: Tomislav (424) + Dalokohs Bar (159) + Gloves of Running Urgently (239).
- `defense`: Brass Beast (312) + Shotgun (11) + Gloves of Running Urgently (239).
- `slow`: Natascha (41) + Shotgun (11) + Eviction Notice (426).
- `brawler`: Minigun (15) + Family Business (425) + Killing Gloves of Boxing (43).

## Pyro

- `stock`: Flame Thrower (21) + Shotgun (12) + Fire Axe (2).
- `combo`: Degreaser (215) + Flare Gun (39) + Axtinguisher (38).
- `engineer_guard`: Flame Thrower (21) + Shotgun (12) + Homewrecker (153).
- `backburner`: Backburner (40) + Shotgun (12) + Back Scratcher (326).
- `phlog`: Phlogistinator (594) + Scorch Shot (740) + Back Scratcher (326).
- `dragon`: Dragon Fury (1178) + Shotgun (12) + Powerjack (214).
- `flare_pressure`: Flame Thrower (21) + Detonator (351) + Powerjack (214).

## Spy

- `stock`: Revolver (24) + Sapper (735) + Knife (4) + Invis Watch (30).
- `cloak`: Ambassador (61) + Sapper (735) + Spycicle (649) + Cloak and Dagger (60).
- `feign`: L Etranger (224) + Sapper (735) + Knife (4) + Dead Ringer (59).
- `kunai`: Diamondback (525) + Sapper (735) + Conniver Kunai (356) + Dead Ringer (59).
- `trickster`: L Etranger (224) + Sapper (735) + Big Earner (461) + Invis Watch (30).
- `marksman`: Ambassador (61) + Sapper (735) + Knife (4) + Invis Watch (30).
- `infiltrator`: L Etranger (224) + Sapper (735) + Your Eternal Reward (225) + Cloak and Dagger (60).

## Engineer

- `stock`: Shotgun (9) + Pistol (22) + Wrench (7).
- `battle`: Frontier Justice (141) + Pistol (22) + Gunslinger (142).
- `building_support`: Rescue Ranger (997) + Wrangler (140) + Jag (329).
- `metal`: Widowmaker (527) + Pistol (22) + Wrench (7).
- `teleporter`: Shotgun (9) + Pistol (22) + Eureka Effect (589).
- `projectile_guard`: Shotgun (9) + Short Circuit (528) + Jag (329).
- `revenge`: Frontier Justice (141) + Wrangler (140) + Southern Hospitality (155).

## Проверка

На отдельном сервере `koth_harvest_final` команда `oc_bot_loadouts_validate` проверила 63 комплекта: 0 несовместимых. Отчёт: `work/native-build/bot-loadouts-test/kit-validation-evidence.cfg`. Отдельный снимок фактических сущностей ботов: `equipment-evidence.cfg` в той же папке. Проверка схемы не заменяет полный матч с каждым набором.

## Внешность виртуальных игроков

SDK выбирает косметику из установленной схемы TF2. Среди опытных ботов встречаются готовые ансамбли и собственные сочетания из отдельных аксессуаров. В проверенной схеме у каждого класса 169–204 подходящих отдельных предмета. Проверяются класс, наличие модели, ограничения праздников, свойства отдельных предметов и симметричные конфликты областей экипировки, включая уже выбранные оружие, ботинки и щиты. Наборы с бонусом исключаются. Вариант закреплён за виртуальным профилем и классом.

ID виртуального игрока и класс определяют постоянный внешний вид. Часть ботов остаётся без косметики. Новички получают обычные награды за достижения, например Ghostly Gibus, Pyrovision Goggles, Spiral Sallet и Full Head of Steam. Остальные чаще носят по два или три предмета, в том числе окрашенные аксессуары. У опытных профилей высокого уровня шанс получить одну шапку Unusual с эффектом 13 или 14 растёт с навыком и уровнем.

`oc_native_bot_cosmetics 0` отключает подбор перед появлением новых комплектов; уже закэшированные комплекты следует обновить сменой карты/перезапуском матча. `oc_bot_cosmetics_validate` экспортирует каталог, `oc_bot_loadouts_status` — ожидаемые и фактические косметические сущности, качество, атрибут эффекта и модель. При проверке моделей учитываются отрицательные индексы потоковой загрузки Source: значения ниже −1 являются допустимыми dynamic model indices.

В `work/runtime-checks/bot-cosmetics/rare` сохранены 18 снимков: три бота последовательно проходят все девять классов и повторное возрождение. Подтверждены 106 наблюдений реально надетых косметических предметов и шесть наблюдений Unusual с атрибутом эффекта. Это не число разных предметов или разных ботов. В `starter` — ещё 18 снимков, только бесплатная косметика и отсутствие Unusual. Эти проверки подтверждают серверные сущности/модели и сохранение экипировки; вид каждого эффекта на клиенте ещё требует игровой приёмки.
