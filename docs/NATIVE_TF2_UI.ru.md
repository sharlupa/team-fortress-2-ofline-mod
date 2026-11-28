> Обновление: отдельный SDK-клиент и локальный Casual уже реализованы. Текущий запуск и оставшиеся ограничения описаны в [NATIVE_CASUAL.ru.md](NATIVE_CASUAL.ru.md). Ниже сохранено исходное исследование интерфейсов SDK; его планы не являются актуальным статусом реализации.

# Штатные рюкзак и магазин TF2

Принятое требование: лаунчер только готовит и запускает матч. Инвентарь, экипировка, магазин и открытие кейсов должны использовать привычные экраны **внутри TF2**, без магазина в Python и без замены на SourceMod-меню. Существующие экономические вкладки лаунчера удалены. **Штатные экраны ещё не подключены к локальному профилю.** Запуск обычной TF2 сейчас не означает, что её настоящий магазин стал офлайн-магазином.

## Проверенные исходники Valve

Исследован официальный `ValveSoftware/source-sdk-2013`, SHA **`e1f1fd42271805072f052051c26c21caa2c87b04`**. Проверено чтением исходников, не запуском клиента:

| Реальный файл/API | Найденное поведение | Что требуется для офлайн-мода |
|---|---|---|
| [econ_item_inventory.h](https://github.com/ValveSoftware/source-sdk-2013/blob/e1f1fd42271805072f052051c26c21caa2c87b04/src/game/shared/econ/econ_item_inventory.h), `CPlayerInventory` | Общая модель предметов, item handles, `GetSOC()`, callbacks обновления | Изолированный local item provider, корректные IDs и уведомления существующих панелей |
| [econ_item_inventory.cpp](https://github.com/ValveSoftware/source-sdk-2013/blob/e1f1fd42271805072f052051c26c21caa2c87b04/src/game/shared/econ/econ_item_inventory.cpp), `UpdateLocalInventory`, `RequestInventory` | Подписка на inventory shared-object cache; источник определяется Steam/account data | Отдельный локальный источник в SDK-клиенте, без записи официального inventory и без GC-прокси |
| [backpack_panel.cpp](https://github.com/ValveSoftware/source-sdk-2013/blob/e1f1fd42271805072f052051c26c21caa2c87b04/src/game/client/econ/backpack_panel.cpp) | Существующая VGUI-панель использует `InventoryManager()->GetLocalInventory()` | Повторно использовать эту панель, меняя provider, а не рисовать новый рюкзак |
| [tf_item_inventory.cpp](https://github.com/ValveSoftware/source-sdk-2013/blob/e1f1fd42271805072f052051c26c21caa2c87b04/src/game/shared/tf/tf_item_inventory.cpp), `LoadLocalLoadout`, `SaveLocalLoadout` | Есть `cfg/local_loadout.txt`, но это loadout, не полный автономный инвентарь | Сохранить поддержку loadout и добавить связь с независимыми локальными предметами |
| [tf_gc_client.cpp](https://github.com/ValveSoftware/source-sdk-2013/blob/e1f1fd42271805072f052051c26c21caa2c87b04/src/game/client/tf/tf_gc_client.cpp), `WebapiInventoryThink` | В SDK есть получение inventory через официальный Web API с auth ticket; это не офлайн-провайдер | Не перенаправлять запросы на поддельный сервис; local provider должен обходиться без этих запросов |
| [store_panel.cpp](https://github.com/ValveSoftware/source-sdk-2013/blob/e1f1fd42271805072f052051c26c21caa2c87b04/src/game/client/econ/store/store_panel.cpp), `RequestPricesheet`, `LoadPricesheet`, `DoCheckout` | Каталог/цены приходят GC-сообщением `CMsgStoreGetUserDataResponse`; checkout запускает purchase job. Есть debug-only ветка загрузки `store.txt` | Сохранить штатные store panels, заменить источник каталога и checkout только в отдельном моде. Локальные покупки не должны доходить до Steam purchase job |
| [econ_store.cpp](https://github.com/ValveSoftware/source-sdk-2013/blob/e1f1fd42271805072f052051c26c21caa2c87b04/src/game/shared/econ/econ_store.cpp), `CEconStorePriceSheet::InitFromKV` | Price sheet включает entries, category metadata и currency price points | Полный проверенный snapshot и корректное отображение локальных монет вместо денежной валюты |

SourceMod на отдельном сервере не может заменить клиентский `InventoryManager` или `CStorePanel::DoCheckout` в немодифицированной retail TF2. Изменение одного `.res`/HUD также не заменяет источник данных и обработчик покупки. Поэтому выполнение принятого требования требует отдельной сборки client/server SDK-мода с привычным VGUI, а не установки ещё одного `.smx`.

SDK-сборка должна быть отдельной установкой и использовать игровые ресурсы через штатные механизмы Source. Оригинальные DLL/SO клиента не перезаписываются. Совместимость этой сборки с NavBot/SourceMod и актуальными механиками retail TF2 нужно будет проверять заново. **Нативный адаптер не написан и не собран этим коммитом; не выдаём список точек расширения за готовую интеграцию.** Лицензия SDK — [SOURCE 1 SDK LICENSE](https://github.com/ValveSoftware/source-sdk-2013/blob/e1f1fd42271805072f052051c26c21caa2c87b04/LICENSE); код Valve не копируется в GPL-ядро этого репозитория.

## Актуальная информация магазина

`items_game.txt` описывает определения предметов и их характеристики, но не гарантирует актуальный ассортимент, цены и акции Mann Co. Store. Эти данные в прочитанном SDK приходят от GC отдельно. Снимок локальной схемы нельзя назвать сегодняшним каталогом магазина без проверки источника.

В полностью офлайн-режиме доступны только ранее сохранённые данные. Они должны иметь версию/дату и отметку актуальности. Обновление до текущего состояния требует подключения и поддерживаемого официального способа получения данных; никаких выдуманных «официальных» цен или перенаправления GC-запросов не добавлено. Цены для локальных покупок будут отдельными игровыми значениями без денежной стоимости.

Добавлена **реальная read-only команда** подготовки доступных локальных файлов:

```bash
python3 -m offline_casual cache-tf2-data --tf2 '/путь/к/Team Fortress 2' --destination work/tf2-data-cache
```

Она ищет только `tf/scripts/items/items_game.txt` и `tf/scripts/items/unencrypted/store.txt`, копирует найденные файлы в отдельный кэш с SHA256 и пишет manifest с `steam.inf`, временем снимка и списком отсутствующих файлов. Формат файлов сохраняется без преобразования. Если файлов нет или они находятся только внутри VPK, команда явно сообщает об отсутствии; VPK она не извлекает. Найденный `store.txt` также **не сертифицируется как текущий официальный price sheet**. Команда не включает нативный магазин и ничего не меняет в Steam/клиенте.

## Какие сведения нужны от установленной TF2

Не копируйте всю TF2, VPK, карты, Steam userdata, DLL/SO или `config.cfg` в репозиторий. Для выяснения текущей установки достаточно маленького отчёта:

```bash
python3 -m offline_casual support-report --tf2 '/путь/к/Team Fortress 2' --output work/tf2-support.json
```

Если отдельный сервер уже установлен, добавьте `--server '/путь/к/tf2-offline-server'`. Затем можно скопировать **только `work/tf2-support.json`** в `support/tf2-support.json` вашего репозитория. Отчёт содержит выбранные пути, наличие ожидаемых executable/addons, имена NavBot-бинарников и разрешённые version-поля `tf/steam.inf`. Пароли, Steam-сессии, inventory, cfg и содержимое бинарных файлов не читаются. Отчёт может содержать имя пользователя в пути; при желании замените этот фрагмент перед отправкой.

Этот отчёт поможет выбрать правильный клиент/сервер и целевые версии. Он не заменяет установку игры и SDK runtime в среде, где нужно проводить реальные игровые испытания.
