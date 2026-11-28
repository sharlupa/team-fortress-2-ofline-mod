import json
import tempfile
import unittest
from pathlib import Path
from offline_casual.storage import Save
from offline_casual.native_economy import LocalEconomy, read_cfg


class MatchHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.save = Save(self.root/'profile.sqlite3')

    def tearDown(self):
        self.save.close()
        self.temp.cleanup()

    def event(self, sequence, kind, **extra):
        return dict(id=f'{"a"*32}:{sequence}', kind=kind, session='a'*32,
                    map='koth_harvest_final', time=1800000000+sequence,
                    seconds=sequence, **extra)

    def test_rounds_rewards_and_disconnect_survive_restart_and_replay(self):
        events = [self.event(0,'match_start'), self.event(10,'kill'), self.event(11,'assist'),
                  self.event(12,'death'), self.event(20,'capture'), self.event(25,'heal'),
                  self.event(60,'round_end',result='win',red_score=0,blue_score=1),
                  self.event(61,'win'),self.event(62,'participation'),self.event(70,'match_end')]
        journal = self.root/'events.jsonl'
        journal.write_text(''.join(json.dumps(e)+'\n' for e in events))
        self.assertEqual(self.save.ingest(journal), len(events))
        first = self.save.matches()[0]
        self.assertEqual((first['kills'],first['deaths'],first['assists']), (1,1,1))
        self.assertEqual((first['rounds'],first['wins'],first['result']), (1,1,'win'))
        self.assertEqual((first['seconds'],first['status']), (70,'left'))
        self.assertEqual(first['xp'], self.save.summary()['xp'])
        self.assertEqual(first['coins'], self.save.summary()['coins']-500)
        self.save.close(); self.save = Save(self.root/'profile.sqlite3')
        self.assertEqual(self.save.matches()[0], first)
        self.assertEqual(self.save.ingest(journal), 0)
        self.assertFalse(self.save.reward(events[6]))
        self.assertEqual(self.save.matches()[0], first)

    def test_old_rewards_still_work_without_inventing_past_matches(self):
        self.save.reward(dict(id='old:1',kind='kill'))
        self.assertEqual(self.save.summary()['xp'],8)
        self.assertEqual(self.save.matches(),[])

    def test_completion_bonus_is_paid_once_and_survives_disconnect(self):
        self.save.reward(self.event(1, 'match_start'))
        self.save.reward(self.event(60, 'match_end'))
        self.assertEqual(self.save.summary()['coins'], 500)

        self.save.reward(self.event(70, 'match_start'))
        completion = self.event(120, 'match_complete')
        completion['id'] = f"{completion['session']}:match_complete"
        self.assertTrue(self.save.reward(completion))
        self.assertFalse(self.save.reward(dict(completion, seconds=121)))
        self.save.reward(self.event(125, 'match_end'))

        self.assertEqual(self.save.summary()['coins'], 515)
        match = self.save.matches()[0]
        self.assertEqual((match['status'], match['coins'], match['seconds']),
                         ('left', 15, 125))

    def test_bad_context_or_map_collision_rolls_back_rewards_and_event(self):
        self.save.reward(self.event(1,'match_start'))
        before = self.save.summary()
        for changed in (dict(session='other'),dict(map='cp_badlands'),dict(seconds=-1),
                        dict(seconds=True),dict(time='123'),dict(map='x"\nexec config')):
            event = self.event(2,'kill');event.update(changed)
            with self.assertRaises(ValueError):self.save.reward(event)
            self.assertEqual(self.save.summary(),before)
            self.assertEqual(self.save.db.execute('SELECT COUNT(*) FROM events').fetchone()[0],1)
        self.assertTrue(self.save.reward(self.event(2,'kill')))

    def test_reconnection_does_not_reset_elapsed_or_previous_rounds(self):
        self.save.reward(self.event(1,'match_start'))
        self.save.reward(self.event(60,'match_end'))
        self.save.reward(self.event(70,'match_start'))
        self.save.reward(self.event(80,'round_end',result='loss',red_score=2,blue_score=1))
        result=self.save.matches()[0]
        self.assertEqual((result['seconds'],result['status'],result['result']),(80,'playing','loss'))
        self.assertEqual(result['started'],1800000000)

    def test_export_and_gui_bridge_include_history_with_no_extra_rewards(self):
        self.save.reward(self.event(0,'match_start'))
        self.save.reward(self.event(15,'match_tick'))
        bridge=self.root/'bridge';inventory=self.root/'inventory'
        bridge.mkdir();inventory.mkdir()
        economy=LocalEconomy(bridge,inventory,'b'*32,self.save)
        economy.publish()
        published=read_cfg(bridge/'match_history.cfg','OfflineMatchHistory',128*1024)
        self.assertEqual(published['bridge'],'b'*32)
        self.assertEqual(published['matches']['0']['seconds'],'15')
        self.assertEqual(published['matches']['0']['xp'],'0')
        old_time=(bridge/'match_history.cfg').stat().st_mtime_ns
        economy.publish()
        self.assertEqual((bridge/'match_history.cfg').stat().st_mtime_ns,old_time)
        self.save.export(self.root/'export.json')
        self.assertEqual(len(json.loads((self.root/'export.json').read_text())['matches']),1)
        self.assertEqual(self.save.summary()['coins'],500)

    def test_malformed_round_is_not_partially_written(self):
        event=self.event(1,'round_end',result='anything',red_score=0,blue_score=0)
        with self.assertRaises(ValueError):self.save.reward(event)
        self.assertEqual(self.save.matches(),[])
        self.assertEqual(self.save.db.execute('SELECT COUNT(*) FROM events').fetchone()[0],0)
