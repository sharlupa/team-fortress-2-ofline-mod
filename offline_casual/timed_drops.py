"""Local weapon drops earned from persisted server play time, never Steam items."""
import random
import time


def create_table(db):
    db.execute('CREATE TABLE IF NOT EXISTS native_timed_drops '
               '(ordinal INTEGER PRIMARY KEY, item_id INTEGER NOT NULL, '
               'definition INTEGER NOT NULL, day TEXT NOT NULL, created REAL NOT NULL)')


def settings(save):
    config = save.config.get('native_timed_drops', {'minutes': 30, 'daily_cap': 10})
    if not isinstance(config, dict):
        raise ValueError('Invalid local timed drop settings')
    minutes, cap = config.get('minutes', 30), config.get('daily_cap', 10)
    if type(minutes) is not int or not 0 <= minutes <= 1440 or type(cap) is not int or not 1 <= cap <= 100:
        raise ValueError('Timed drops need 0..1440 minutes and a 1..100 daily cap')
    return minutes*60, cap


def status(save):
    interval, cap = settings(save)
    seconds = save.db.execute('SELECT COALESCE(SUM(seconds),0) FROM matches').fetchone()[0]
    claimed = save.db.execute('SELECT COUNT(*) FROM native_timed_drops').fetchone()[0]
    day = time.strftime('%Y-%m-%d', time.gmtime(time.time()))
    today = save.db.execute('SELECT COUNT(*) FROM native_timed_drops WHERE day=?', (day,)).fetchone()[0]
    return dict(enabled=int(interval > 0), seconds=seconds, claimed=claimed, interval=interval,
                pending=max(0, seconds//interval-claimed) if interval else 0,
                next_in=max(0, (claimed+1)*interval-seconds) if interval else 0,
                daily_remaining=max(0, cap-today), day=day)


def grant(save, armory, rng=None):
    """A unique ordinal and a write lock make concurrent launchers/replays safe."""
    if not armory or settings(save)[0] == 0:
        return []
    choices = sorted(armory)
    if any(type(index) is not int or not 0 < index < 65535 for index in choices):
        raise ValueError('Invalid timed drop weapon definition')
    rng = rng or random.SystemRandom()
    try:
        save.db.execute('BEGIN IMMEDIATE')
        progress = status(save)
        granted = []
        for offset in range(min(progress['pending'], progress['daily_remaining'])):
            definition = rng.choice(choices)
            created = time.time()
            item = save.db.execute('INSERT INTO inventory(item,quality,created) VALUES(?,?,?)',
                                   ('tf2:'+str(definition), 'Unique', created)).lastrowid
            ordinal = progress['claimed']+offset+1
            save.db.execute('INSERT INTO native_timed_drops VALUES(?,?,?,?,?)',
                            (ordinal, item, definition, progress['day'], created))
            save._history('timed_drop', dict(ordinal=ordinal, definition=definition, item_id=item))
            granted.append(item)
        save.db.commit()
        return granted
    except BaseException:
        save.db.rollback()
        raise
