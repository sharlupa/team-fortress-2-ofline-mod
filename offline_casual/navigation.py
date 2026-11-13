"""Explain navigation readiness without treating a request as success."""


def navigation_message(status, auto_generate=False):
    if status.get('nav_loaded') == '1':
        return 'Навигация загружена. Ожидаю появления ботов.'
    enabled = status.get('auto_generate', str(int(auto_generate))) == '1'
    if status.get('nav_generation_requested') == '1':
        try: seconds = max(0, int(status.get('nav_generation_seconds', '0')))
        except (TypeError, ValueError): seconds = 0
        return (f'Запрошено создание навигации · ожидание {seconds} сек. Первый запуск может занять несколько минут. '
                'TF2 подключится после загрузки навигации и ботов. Подробности: «Показать лог» → server.log.')
    if not enabled:
        return ('Создание навигации выключено. Нажмите «Остановить», включите галочку '
                '«Создавать недостающую навигацию автоматически» и снова нажмите «Играть».')
    return ('Навигация ещё не загружена. Ожидаю подтверждения запроса автоматической генерации от менеджера. '
            'Если состояние не меняется, откройте «Показать лог» → server.log.')
