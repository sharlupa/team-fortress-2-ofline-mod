"""Local match records, updated in the same transaction as their reward event."""
import re

KINDS = {'match_start', 'match_tick', 'match_end', 'match_complete', 'round_end', 'death'}
STATS = {'kill': 'kills', 'assist': 'assists', 'death': 'deaths',
         'capture': 'captures', 'defend': 'defends', 'heal': 'healing_batches'}


def create_tables(db):
    db.executescript('''
      CREATE TABLE IF NOT EXISTS matches(
        session TEXT PRIMARY KEY, map TEXT NOT NULL, started INTEGER NOT NULL,
        updated INTEGER NOT NULL, seconds INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'playing', result TEXT NOT NULL DEFAULT '',
        rounds INTEGER NOT NULL DEFAULT 0, wins INTEGER NOT NULL DEFAULT 0,
        kills INTEGER NOT NULL DEFAULT 0, deaths INTEGER NOT NULL DEFAULT 0,
        assists INTEGER NOT NULL DEFAULT 0, captures INTEGER NOT NULL DEFAULT 0,
        defends INTEGER NOT NULL DEFAULT 0, healing_batches INTEGER NOT NULL DEFAULT 0,
        xp INTEGER NOT NULL DEFAULT 0, coins INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE IF NOT EXISTS match_rounds(
        event TEXT PRIMARY KEY, session TEXT NOT NULL, created INTEGER NOT NULL,
        result TEXT NOT NULL, red_score INTEGER NOT NULL, blue_score INTEGER NOT NULL);
    ''')


def validate_context(event):
    # Legacy reward journals have no match context and remain replayable.
    if 'session' not in event and event['kind'] not in KINDS:
        return False
    if (not isinstance(event.get('session'), str) or
            not re.fullmatch('[a-f0-9]{32}', event['session']) or
            not isinstance(event.get('map'), str) or
            not re.fullmatch('[a-zA-Z0-9_]{1,96}', event['map'])):
        raise ValueError('Invalid match context')
    for key, maximum in (('time', 0x7fffffff), ('seconds', 31*24*3600)):
        if type(event.get(key)) is not int or not 0 <= event[key] <= maximum:
            raise ValueError('Invalid match time')
    if event['kind'] == 'round_end':
        if event.get('result') not in ('win', 'loss', 'stalemate'):
            raise ValueError('Invalid round result')
        for key in ('red_score', 'blue_score'):
            if type(event.get(key)) is not int or not 0 <= event[key] <= 10000:
                raise ValueError('Invalid round score')
    return True


def record(db, event, xp, coins):
    session, timestamp, seconds = event['session'], event['time'], event['seconds']
    db.execute('INSERT OR IGNORE INTO matches(session,map,started,updated) VALUES(?,?,?,?)',
               (session, event['map'], max(0, timestamp-seconds), timestamp))
    if db.execute('SELECT map FROM matches WHERE session=?', (session,)).fetchone()[0] != event['map']:
        raise ValueError('Match map changed for the same session')
    kind = event['kind']
    db.execute('UPDATE matches SET updated=MAX(updated,?),seconds=MAX(seconds,?),xp=xp+?,coins=coins+? WHERE session=?',
               (timestamp, seconds, xp, coins, session))
    if kind in STATS:
        # Column names come exclusively from this module's fixed mapping.
        db.execute(f'UPDATE matches SET {STATS[kind]}={STATS[kind]}+1 WHERE session=?', (session,))
    if kind in ('match_start', 'match_end'):
        db.execute('UPDATE matches SET status=? WHERE session=?', ('left' if kind == 'match_end' else 'playing', session))
    if kind == 'round_end':
        db.execute('INSERT INTO match_rounds VALUES(?,?,?,?,?,?)',
                   (event['id'], session, timestamp, event['result'], event['red_score'], event['blue_score']))
        db.execute('UPDATE matches SET rounds=rounds+1,wins=wins+?,result=? WHERE session=?',
                   (int(event['result'] == 'win'), event['result'], session))


def recent(db, limit=20):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('History limit must be 1..100')
    return [dict(row) for row in db.execute('SELECT * FROM matches ORDER BY updated DESC,session LIMIT ?', (limit,))]
