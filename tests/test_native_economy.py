import json
import tempfile
import sqlite3
import unittest
from pathlib import Path
from offline_casual.storage import Save
from offline_casual.native_economy import LocalEconomy, LOCAL_ITEM_BASE, atomic_cfg, read_cfg
from offline_casual.native_profile import ensure_local_profile
from test_native_profile import rating_snapshot


class NativeEconomyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.folder, self.inventory = self.root/'bridge', self.root/'inventory'
        self.folder.mkdir(); self.inventory.mkdir()
        self.save = Save(self.root/'profile.sqlite3')
        self.save.config['starting_player_armory'] = True
        self.service = LocalEconomy(self.folder, self.inventory, 'a'*32, self.save)
        atomic_cfg(self.folder/'store_catalog.cfg', {'OfflineStoreCatalog': {'bridge': 'a'*32, 'items': {
            '42': {'kind': 'weapon', 'name': 'Sandvich'},
            '167': {'kind': 'taunt', 'name': 'High Five'},
            '940': {'kind': 'cosmetic', 'name': 'Hat'},
            '1071': {'kind': 'weapon', 'name': 'Golden Frying Pan'},
            '5021': {'kind': 'key', 'name': 'Decoder Ring'},
            '5041': {'kind': 'case', 'name': 'Supply Crate', 'requires_key': 1,
                     'keys': {'5021': 1}, 'drops': {'940': {'quality': 6}}},
            '6000': {'kind': 'key', 'name': 'Unrelated key'},
        }}})
        self.service.load_catalog()

    def tearDown(self):
        self.save.close(); self.temp.cleanup()

    def request(self, cart, identity='1'*16):
        return {'bridge': 'a'*32, 'id': identity, 'action': 'checkout', 'cart': cart}

    def add_existing_item(self, definition):
        with self.save.db:
            cursor = self.save.db.execute('INSERT INTO inventory(item,quality,created) VALUES(?,?,?)',
                                          (f'tf2:{definition}', 'Unique', 0))
            self.save.db.execute('INSERT INTO native_item_data VALUES(?,?)',
                                 (cursor.lastrowid, json.dumps(self.service.catalog[definition])))
        return LOCAL_ITEM_BASE + cursor.lastrowid

    def test_imported_rank_and_local_match_xp_are_independent(self):
        owner = ensure_local_profile(self.inventory)
        with self.save.db:
            self.save.db.execute('UPDATE profile SET xp=3957')
        self.service.publish()
        state_path = self.folder/'store_state.cfg'
        self.assertEqual(read_cfg(state_path, 'OfflineStoreState', 100000)['casual_xp'], '3957')

        snapshot = self.inventory/'inventory.bin'
        for xp, level in ((484590, 178), (0, 1)):
            snapshot.write_bytes(rating_snapshot(owner, xp))
            self.service.publish()
            state = read_cfg(state_path, 'OfflineStoreState', 100000)
            self.assertEqual(int(state['casual_xp']), xp)
            self.assertEqual(int(state['casual_level']), level)
            self.assertEqual(state['xp'], '3957')

    def test_checkout_is_atomic_and_replaying_receipt_does_not_charge_twice(self):
        request = self.request({'5041': '1', '5021': '1', '42': '1', '167': '1'})
        receipt = self.service.transact(request)
        self.assertEqual(receipt['cost'], 275)
        self.assertEqual(self.save.summary()['coins'], 225)
        self.assertEqual(self.service.transact(request), receipt)
        self.assertEqual(self.save.summary()['coins'], 225)
        self.assertEqual(len(self.save.summary()['inventory']), 4)

    def test_changing_contents_under_an_existing_id_is_rejected(self):
        self.service.transact(self.request({'5041': '1'}))
        with self.assertRaises(ValueError):
            self.service.transact(self.request({'5041': '2'}))
        self.assertEqual(self.save.summary()['coins'], 475)

    def test_price_is_authoritative_and_insufficient_funds_roll_back(self):
        request = self.request({'5041': '21'})
        request['cost'] = '0'
        with self.assertRaises(ValueError):
            self.service.transact(request)
        self.assertEqual(self.save.summary()['coins'], 500)
        self.assertFalse(self.save.summary()['inventory'])

    def test_unknown_item_and_invalid_quantities_do_not_partially_buy_cart(self):
        for cart in ({'5041': '1', '9999': '1'}, {'5041': '-1'}, {'5041': '0'}, {'5041': '101'},
                     {'5041': '1', '1071': '1'}, {'940': '1'}, {'6000': '1'}, {}):
            with self.assertRaises(ValueError):
                self.service.transact(self.request(cart))
        self.assertEqual(self.save.summary()['coins'], 500)
        self.assertFalse(self.save.summary()['inventory'])

    def test_old_bridge_cannot_spend_coins(self):
        request = self.request({'5041': '1'}); request['bridge'] = 'b'*32
        with self.assertRaises(ValueError): self.service.transact(request)
        self.assertEqual(self.save.summary()['coins'], 500)

    def test_malformed_bridge_file_does_not_stop_the_client_service(self):
        (self.folder/'store_request.cfg').write_text('"OfflineStoreRequest" { "broken"')
        with self.assertLogs(level='WARNING'):
            self.service.poll()
        self.assertEqual(self.save.summary()['coins'], 500)

    def test_catalog_uses_local_price_policy_and_local_item_namespace(self):
        self.service.write_pricesheet()
        sheet = read_cfg(self.folder/'store_prices.cfg', 'prices', 100000)
        self.assertEqual(set(sheet['categories']), {'Cases', 'Tools', 'Weapons', 'Taunts'})
        self.assertEqual(set(sheet['entries']), {'42', '167', '5021', '5041'})
        self.assertEqual(sheet['entries']['5041']['base_price'], '25')
        self.assertNotIn('market_entries', sheet)
        self.service.transact(self.request({'5041': '1'})); self.service.publish()
        exported = read_cfg(self.inventory/'local_items.cfg', 'OfflineLocalItems', 100000)
        case = exported['items'][str(LOCAL_ITEM_BASE + 1)]
        self.assertEqual(case['definition'], '5041')
        self.assertEqual(case['quality'], '6')
        self.assertEqual(case['opening_included'], '0')

    def test_purchased_key_opens_purchased_case_once(self):
        result = self.service.transact(self.request({'5041': '1', '5021': '1'}))
        request = {'bridge': 'a'*32, 'id': '2'*16, 'action': 'open_case', 'item': str(result['items'][0])}
        unboxed = self.service.transact(request)
        self.assertEqual(self.service.transact(request), unboxed)
        self.assertEqual([row['item'] for row in self.save.summary()['inventory']], ['tf2:940'])
        self.assertEqual(self.save.summary()['coins'], 425)

    def test_case_purchased_with_opening_included_preserves_existing_key(self):
        self.add_existing_item(5021)
        self.service.catalog[5041]['opening_included'] = True
        case = self.add_existing_item(5041)
        self.service.transact({'bridge': 'a'*32, 'id': '2'*16, 'action': 'open_case', 'item': str(case)})
        self.assertEqual({row['item'] for row in self.save.summary()['inventory']}, {'tf2:5021', 'tf2:940'})

    def test_steam_item_id_cannot_be_used_as_a_local_case(self):
        with self.assertRaises(ValueError):
            self.service.transact({'bridge': 'a'*32, 'id': '3'*16, 'action': 'open_case', 'item': '123456789'})
        self.assertEqual(self.save.summary()['coins'], 500)

    def test_wrong_key_is_not_consumed_and_the_correct_key_is_required(self):
        self.service.catalog[6000] = {'kind': 'key', 'name': 'Different key'}
        self.add_existing_item(6000)
        case = self.add_existing_item(5041)
        with self.assertRaises(ValueError):
            self.service.transact({'bridge': 'a'*32, 'id': '4'*16,
                                   'action': 'open_case', 'item': str(case)})
        self.assertEqual(len(self.save.summary()['inventory']), 2)
        self.add_existing_item(5021)
        self.service.transact({'bridge': 'a'*32, 'id': '6'*16,
                               'action': 'open_case', 'item': str(case)})
        self.assertEqual({r['item'] for r in self.save.summary()['inventory']}, {'tf2:6000', 'tf2:940'})

    def test_keyless_container_uses_its_own_pool_without_spending_a_key(self):
        self.service.catalog[7000] = {'kind': 'case', 'name': 'Gift', 'requires_key': False,
                                      'keys': [], 'drops': {42: 11}}
        self.add_existing_item(5021)
        bought = self.service.transact(self.request({'7000': '1'}))
        self.service.transact({'bridge': 'a'*32, 'id': '4'*16,
                               'action': 'open_case', 'item': str(bought['items'][0])})
        inventory = self.save.summary()['inventory']
        self.assertEqual({row['item'] for row in inventory}, {'tf2:42', 'tf2:5021'})
        self.assertEqual(next(row for row in inventory if row['item']=='tf2:42')['quality'], 'Strange')

    def test_one_mann_co_key_type_opens_multiple_ordinary_crate_series(self):
        self.service.catalog[5041]['series'] = 2
        self.service.catalog[7100] = {'kind': 'case', 'name': 'Another crate series',
                                      'series': 7, 'requires_key': True, 'keys': [5021], 'drops': {940: 6}}
        self.add_existing_item(5021)
        self.add_existing_item(5021)
        cases = [self.add_existing_item(definition) for definition in (5041, 7100)]
        for number, item in enumerate(cases, 4):
            self.service.transact({'bridge':'a'*32,'id':str(number)*16,'action':'open_case','item':str(item)})
        self.assertEqual(len(self.save.summary()['inventory']), 2)
        self.assertTrue(all(row['item']=='tf2:940' for row in self.save.summary()['inventory']))

    def test_previously_purchased_case_gets_schema_contents_without_losing_it(self):
        self.service.transact(self.request({'5041':'1'}))
        self.save.db.execute('UPDATE native_item_data SET data=?', ('{"kind":"case","name":"Supply Crate"}',))
        self.save.db.commit()
        row = self.save.summary()['inventory'][0]
        self.assertEqual(self.service.metadata(row)['drops'], {940: 6})
        self.assertEqual(self.service.metadata(row)['keys'], [5021])

    def test_imported_cases_are_independent_copies_and_consumption_survives_reimport(self):
        original = {'OfflineImportedContainers': {'bridge': 'a'*32, 'items': {
            '12345': {'kind': 'case', 'definition': 5041, 'series': 9, 'position': 17,
                      'requires_key': 1, 'keys': {'5021': 1}, 'drops': {'42': {'quality': 11}}},
            '12346': {'kind': 'key', 'definition': 5021, 'position': 18}}}}
        path = self.folder/'store_imports.cfg'
        atomic_cfg(path, original); contents = path.read_bytes()
        self.service.import_containers(); self.service.publish()
        inventory = self.save.summary()['inventory']
        crate = next(row for row in inventory if row['item']=='tf2:5041')
        self.assertEqual(self.service.metadata(crate)['series'], 9)
        self.service.transact({'bridge': 'a'*32, 'id': '4'*16, 'action': 'open_case',
                               'item': str(LOCAL_ITEM_BASE + crate['id'])})
        self.service.import_stamp = None
        self.service.import_containers(); self.service.publish()
        self.assertEqual(len(self.save.summary()['inventory']), 1)
        self.assertEqual(self.save.summary()['inventory'][0]['item'], 'tf2:42')
        self.assertEqual(self.save.summary()['coins'], 500)
        self.assertEqual(path.read_bytes(), contents)
        exported = read_cfg(self.inventory/'local_items.cfg', 'OfflineLocalItems', 100000)
        self.assertEqual(set(exported['hidden_imports']), {'12345','12346'})

    def test_receipt_and_inventory_survive_reopening_database(self):
        request = self.request({'5041': '1'})
        self.service.transact(request)
        self.save.close(); self.save = Save(self.root/'profile.sqlite3')
        self.service = LocalEconomy(self.folder, self.inventory, 'a'*32, self.save)
        self.service.transact(request)
        self.assertEqual(self.save.summary()['coins'], 475)
        self.assertEqual(len(self.save.summary()['inventory']), 1)

    def test_starting_weapons_are_free_and_do_not_duplicate_owned_or_purchased_items(self):
        self.add_existing_item(42)
        self.service.armory = {42:{'kind':'weapon','name':'Bought'},
                               59:{'kind':'weapon','name':'Owned watch'},
                               60:{'kind':'weapon','name':'Missing watch'}}
        self.service.owned_weapons = {59}
        self.service.owned_ready = True; self.service.armory_dirty = True
        balance = self.save.summary()['coins']
        self.service.grant_starting_weapons()
        self.assertEqual(self.save.summary()['coins'], balance)
        self.assertEqual([r['item'] for r in self.save.summary()['inventory']], ['tf2:60','tf2:42'])
        self.service.armory_dirty = True
        self.service.grant_starting_weapons()
        self.assertEqual(len(self.save.summary()['inventory']), 2)
        self.service.publish()
        exported = read_cfg(self.inventory/'local_items.cfg','OfflineLocalItems',100000)
        self.assertEqual({r['definition'] for r in exported['items'].values()}, {'42','60'})

    def test_starting_armory_waits_for_the_imported_inventory_before_granting(self):
        self.service.armory = {60:{'kind':'weapon','name':'Watch'}}
        self.service.armory_dirty = True
        self.service.grant_starting_weapons()
        self.assertFalse(self.save.summary()['inventory'])
        atomic_cfg(self.folder/'store_imports.cfg', {'OfflineImportedContainers': {
            'bridge':'a'*32, 'items':{}, 'owned_weapons':{}}})
        self.service.import_containers();self.service.grant_starting_weapons()
        self.assertEqual(self.save.summary()['inventory'][0]['item'], 'tf2:60')

    def test_starting_grant_rolls_back_the_whole_batch_on_failure(self):
        self.service.armory = {42:{'kind':'weapon','name':'First'},60:{'kind':'weapon','name':'Second'}}
        self.service.owned_ready = True;self.service.armory_dirty = True
        self.save.db.execute("CREATE TRIGGER deny_second BEFORE INSERT ON inventory WHEN NEW.item='tf2:60' BEGIN SELECT RAISE(ABORT,'fixture failure'); END")
        with self.assertRaises(sqlite3.IntegrityError): self.service.grant_starting_weapons()
        self.assertFalse(self.save.summary()['inventory'])
        self.assertEqual(self.save.summary()['coins'], 500)
        self.assertTrue(self.service.armory_dirty)

    def test_catalog_rejects_a_cosmetic_disguised_as_starting_weapon(self):
        atomic_cfg(self.folder/'store_catalog.cfg', {'OfflineStoreCatalog': {'bridge':'a'*32,
            'items':{'42':{'name':'Weapon','kind':'weapon'}},
            'armory':{'940':{'name':'Hat','kind':'cosmetic'}}}})
        with self.assertRaisesRegex(ValueError,'starting weapon'): self.service.load_catalog()
        self.assertFalse(self.save.summary()['inventory'])

    def test_new_native_profile_omits_empty_blocks_but_still_unlocks_the_armory(self):
        self.service.armory = {60:{'name':'Watch','kind':'weapon'}}
        atomic_cfg(self.folder/'store_imports.cfg', {'OfflineImportedContainers': {
            'bridge':'a'*32, 'inventory_ready':1}})
        self.service.import_containers();self.service.grant_starting_weapons()
        self.assertEqual(self.save.summary()['inventory'][0]['item'], 'tf2:60')
        self.assertEqual(self.save.summary()['coins'],500)

    def test_player_armory_can_be_disabled_while_bot_equipment_is_used(self):
        self.save.config['starting_player_armory'] = False
        self.service.armory = {60:{'name':'Watch','kind':'weapon'}}
        self.service.owned_ready = True; self.service.armory_dirty = True
        self.service.grant_starting_weapons()
        self.assertFalse(self.save.summary()['inventory'])


if __name__ == '__main__': unittest.main()
