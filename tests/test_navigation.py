import unittest
from offline_casual.navigation import navigation_message
from offline_casual.cli import ready


class NavigationStatusTests(unittest.TestCase):
    def test_disabled_generation_tells_user_how_to_restart(self):
        message = navigation_message({'nav_loaded': '0', 'auto_generate': '0'})
        self.assertIn('выключено', message)
        self.assertIn('Остановить', message)
        self.assertIn('галочку', message)

    def test_generation_request_is_waiting_and_not_ready(self):
        status = {'session': 'one', 'nav_loaded': '0', 'auto_generate': '1',
                  'nav_generation_requested': '1', 'nav_generation_seconds': '90',
                  'target': '6', 'bots': '5'}
        message = navigation_message(status)
        self.assertIn('Запрошено', message)
        self.assertIn('90 сек.', message)
        self.assertNotIn('выключено', message)
        self.assertFalse(ready(status, 'one'))
        status['nav_loaded'] = '1'
        self.assertTrue(ready(status, 'one'))

    def test_old_manager_does_not_falsely_claim_generation_started(self):
        message = navigation_message({'nav_loaded': '0'}, auto_generate=True)
        self.assertIn('Ожидаю подтверждения', message)
        self.assertNotIn('Запрошено создание', message)

    def test_server_generation_setting_takes_precedence_over_ui(self):
        message = navigation_message({'nav_loaded': '0', 'auto_generate': '0'}, auto_generate=True)
        self.assertIn('выключено', message)

    def test_malformed_elapsed_time_does_not_break_polling(self):
        self.assertIn('0 сек.', navigation_message({'nav_generation_requested': '1', 'nav_generation_seconds': 'bad'}))

    def test_loaded_mesh_takes_precedence_over_old_request_flag(self):
        message = navigation_message({'nav_loaded': '1', 'nav_generation_requested': '1'})
        self.assertIn('загружена', message)
        self.assertNotIn('Запрошено', message)


if __name__ == '__main__': unittest.main()
