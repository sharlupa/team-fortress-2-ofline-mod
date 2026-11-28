import random
import threading
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from offline_casual.matchmaking import choose_map, map_weights
from offline_casual.keyvalues import dumps, parse
from offline_casual.native_queue import (
    LocalMatch, QueueService, casual_population, read_endpoint_port, read_request, write_response,
)


class MapSelectionTests(unittest.TestCase):
    def test_unchecked_and_uninstalled_maps_never_enter_the_draw(self):
        rng = random.Random(440)
        for _ in range(200):
            self.assertEqual(choose_map(['ctf_2fort', 'pl_upward'], ['ctf_2fort', 'cp_dustbowl'], rng), 'ctf_2fort')

    def test_observed_map_is_more_likely_but_unobserved_maps_remain_possible(self):
        rng = random.Random(440)
        choices = [choose_map(['ctf_2fort', 'koth_viaduct'], ['ctf_2fort', 'koth_viaduct'], rng) for _ in range(2000)]
        self.assertGreater(choices.count('ctf_2fort'), 1300)
        self.assertGreater(choices.count('koth_viaduct'), 200)

    def test_duplicates_do_not_multiply_a_maps_probability(self):
        self.assertEqual(map_weights(['ctf_2fort', 'ctf_2fort'], ['ctf_2fort']), map_weights(['ctf_2fort'], ['ctf_2fort']))

    def test_empty_selection_does_not_silently_choose_an_excluded_map(self):
        for selected in ([], ['cp_dustbowl']):
            with self.assertRaises(ValueError): choose_map(selected, ['ctf_2fort'])

    def test_map_names_cannot_inject_engine_commands(self):
        with self.assertRaises(ValueError): choose_map(['ctf_2fort;quit'], ['ctf_2fort'])


class QueueProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.bridge = 'a'*32
        self.request = {'bridge': self.bridge, 'id': '1'*16, 'action': 'queue', 'maps': {'ctf_2fort': '1'}}

    def tearDown(self): self.temp.cleanup()

    def write(self, request):
        (self.folder/'request.cfg').write_text(dumps({'OfflineCasualRequest': request}))

    def test_only_current_client_requests_are_accepted(self):
        self.write(self.request)
        self.assertEqual(read_request(self.folder, self.bridge), self.request)
        self.assertIsNone(read_request(self.folder, 'b'*32))

    def test_bad_request_is_rejected(self):
        for key, value in [('id', '../invalid'), ('action', 'exec'), ('maps', 'not a map object')]:
            with self.subTest(key=key):
                self.write({**self.request, key: value})
                with self.assertRaises(ValueError): read_request(self.folder, self.bridge)

    def test_response_has_request_identity_and_no_console_command(self):
        write_response(self.folder, self.bridge, self.request['id'], 'ready', 'Матч найден\nПодключение', 27016)
        data = parse((self.folder/'response.cfg').read_text())['OfflineCasualResponse']
        self.assertEqual(data['id'], self.request['id'])
        self.assertEqual(data['bridge'], self.bridge)
        self.assertNotIn('command', data)
        self.assertEqual(data['port'], '27016')
        self.assertEqual(data['message'], 'Матч найден Подключение')

    def test_ready_cannot_default_to_an_unverified_or_injected_port(self):
        for port in (None, 0, -1, 65536, '27015;quit', True):
            with self.subTest(port=port), self.assertRaises(ValueError):
                write_response(self.folder, self.bridge, self.request['id'], 'ready', 'ready', port)

    def test_endpoint_uses_bound_port_of_current_session_only(self):
        path = self.folder/'server/tf/addons/sourcemod/data/offline_casual/endpoint.cfg'
        path.parent.mkdir(parents=True)
        path.write_text(dumps({'OfflineCasualEndpoint': {'session': 'new-session', 'port': 27016}}))
        self.assertEqual(read_endpoint_port(self.folder/'server', 'new-session'), 27016)
        self.assertIsNone(read_endpoint_port(self.folder/'server', 'old-session'))

    def test_invalid_endpoint_cannot_supply_a_console_command_or_remote_address(self):
        path = self.folder/'server/tf/addons/sourcemod/data/offline_casual/endpoint.cfg'
        path.parent.mkdir(parents=True)
        for value in ('0', '-1', '65536', '27015;quit', '1.2.3.4:27015', {}):
            path.write_text(dumps({'OfflineCasualEndpoint': {'session': 'current', 'port': value}}))
            self.assertIsNone(read_endpoint_port(self.folder/'server', 'current'))
        path.write_text(dumps({'OfflineCasualEndpoint': 'bad object'}))
        self.assertIsNone(read_endpoint_port(self.folder/'server', 'current'))

    def test_search_forwards_actual_port_instead_of_busy_default(self):
        server = self.folder/'server'
        path = server/'tf/addons/sourcemod/data/offline_casual/endpoint.cfg'
        path.parent.mkdir(parents=True)
        session = 'b'*32
        path.write_text(dumps({'OfflineCasualEndpoint': {'session': session, 'port': 27016}}))
        service = QueueService(self.folder, self.bridge, server, self.folder, self.folder/'client', {},
                               prepare=lambda *args, **kwargs: server)
        cancel = threading.Event()
        match = LocalMatch(self.request, server, cancel=cancel)
        service.seen = (self.request['id'], 'queue')
        process = Mock(); process.poll.return_value = None
        try:
            with patch('offline_casual.native_queue.maps', return_value=[{'name': 'ctf_2fort'}]), \
                 patch('offline_casual.native_queue.plan', return_value={'session': session}), \
                 patch('offline_casual.native_queue.launch', return_value=(process, self.folder/'lock')), \
                 patch('offline_casual.native_queue.read_status', return_value={
                     'session': session, 'nav_loaded': '1', 'bots': '1', 'target': '1'}), \
                 patch('offline_casual.native_queue.stop_server'), \
                 patch('offline_casual.native_queue.clear_lock'), \
                 patch.object(cancel, 'wait', side_effect=lambda _: cancel.set()):
                service.run_match(match)
            response = parse((self.folder/'response.cfg').read_text())['OfflineCasualResponse']
            self.assertEqual(response['state'], 'ready')
            self.assertEqual(response['port'], '27016')
        finally:
            service.close()

    def test_cancel_stops_active_work_and_does_not_submit_another_match(self):
        with patch.object(QueueService, 'run_match') as work:
            service = QueueService(self.folder, self.bridge, self.folder/'server', self.folder, self.folder/'client', {})
            try:
                self.write(self.request)
                service.poll()
                candidate = service.candidate
                candidate.future.result(timeout=2)
                event = candidate.cancel
                self.write({**self.request, 'action': 'cancel'})
                service.poll()
                self.assertTrue(event.is_set())
                self.assertIsNone(service.pending)
                self.assertEqual(work.call_count, 1)
                response = parse((self.folder/'response.cfg').read_text())['OfflineCasualResponse']
                self.assertEqual(response['state'], 'cancelled')
            finally: service.close()

    def test_old_ready_is_not_reused_by_a_new_request(self):
        write_response(self.folder, self.bridge, '0'*16, 'ready', 'old match', 27015)
        with patch.object(QueueService, 'run_match'):
            service = QueueService(self.folder, self.bridge, self.folder/'server', self.folder, self.folder/'client', {})
            try:
                self.write(self.request)
                service.poll()
                response = parse((self.folder/'response.cfg').read_text())['OfflineCasualResponse']
                self.assertEqual(response['id'], self.request['id'])
                self.assertEqual(response['state'], 'waiting')
            finally: service.close()

    def test_new_match_keeps_old_server_until_actual_connection(self):
        def hold(match):
            match.cancel.wait(5)

        with patch.object(QueueService, 'run_match', side_effect=hold):
            service = QueueService(self.folder, self.bridge, self.folder/'server', self.folder, self.folder/'client', {})
            try:
                self.write(self.request)
                service.poll()
                first = service.candidate
                first.joined.set()
                service.poll()
                self.assertIs(service.current, first)
                second_request = {**self.request, 'id': 'a'*16}
                self.write(second_request)
                service.poll()
                second = service.candidate
                self.assertNotEqual(first.server, second.server)
                service.respond(second_request, 'ready', 'ready', 27016)
                service.poll()
                self.assertFalse(first.cancel.is_set())
                second.joined.set()
                service.poll()
                self.assertIs(service.current, second)
                self.assertTrue(first.cancel.is_set())
                self.assertFalse(second.cancel.is_set())
            finally:
                service.close()

    def test_cancel_new_search_keeps_current_match(self):
        with patch.object(QueueService, 'run_match', side_effect=lambda match: match.cancel.wait(5)):
            service = QueueService(self.folder, self.bridge, self.folder/'server', self.folder, self.folder/'client', {})
            try:
                self.write(self.request)
                service.poll()
                first = service.candidate
                first.joined.set()
                service.poll()
                second_request = {**self.request, 'id': 'a'*16}
                self.write(second_request)
                service.poll()
                second = service.candidate
                self.write({**second_request, 'action': 'cancel'})
                service.poll()
                self.assertTrue(second.cancel.is_set())
                self.assertFalse(first.cancel.is_set())
            finally:
                service.close()

    def test_casual_defaults_to_nearly_full_and_honors_explicit_population(self):
        self.assertEqual(casual_population({}), ('high', 22, 23))
        self.assertEqual(casual_population({'performance': 'balanced', 'minimum': 6, 'maximum': 18}), ('high', 22, 23))
        self.assertEqual(casual_population({'performance': 'balanced', 'minimum': 8, 'maximum': 18}), ('balanced', 8, 18))
        self.assertEqual(casual_population({'performance': 'low'}), ('low', 10, 11))
        self.assertEqual(casual_population({'minimum': 2, 'maximum': 4}), ('high', 2, 4))


if __name__ == '__main__': unittest.main()
