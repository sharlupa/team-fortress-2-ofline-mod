import random
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from offline_casual.storage import Save
from offline_casual.timed_drops import grant, status


class TimedDropTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'profile.sqlite3'
        self.save=Save(self.path);self.save.config['native_timed_drops']={'minutes':1,'daily_cap':2}

    def tearDown(self):
        self.save.close();self.temp.cleanup()

    def play(self,seconds,seq=1,session='a'*32):
        return self.save.reward(dict(id=f'{session}:{seq}',kind='match_tick',session=session,
            map='koth_harvest_final',time=1800000000+seconds,seconds=seconds))

    def test_only_persisted_play_time_counts_and_replay_cannot_duplicate_drop(self):
        self.assertEqual(grant(self.save,{42:{}}),[])
        self.play(59)
        self.assertEqual(grant(self.save,{42:{}}),[])
        self.play(60,2)
        first=grant(self.save,{42:{}},random.Random(1))
        self.assertEqual(len(first),1)
        self.assertFalse(self.play(60,2))
        self.assertEqual(grant(self.save,{42:{}}),[])
        self.assertEqual(status(self.save)['next_in'],60)
        self.assertEqual(self.save.summary()['coins'],500)
        self.assertEqual(self.save.summary()['inventory'][0]['item'],'tf2:42')
        self.save.close();self.save=Save(self.path)
        self.save.config['native_timed_drops']={'minutes':1,'daily_cap':2}
        self.assertEqual(grant(self.save,{42:{}}),[])

    def test_earned_time_survives_missing_catalog_and_daily_cap(self):
        self.play(180)
        with patch('offline_casual.timed_drops.time.time',return_value=1800000000):
            self.assertEqual(grant(self.save,{}),[])
            self.assertEqual(len(grant(self.save,{42:{}})),2)
            self.assertEqual(grant(self.save,{42:{}}),[])
            self.assertEqual(status(self.save)['pending'],1)
        with patch('offline_casual.timed_drops.time.time',return_value=1800000000+86400):
            self.assertEqual(len(grant(self.save,{42:{}})),1)
            self.assertEqual(grant(self.save,{42:{}}),[])

    def test_concurrent_claims_grant_one_item_for_each_ordinal(self):
        self.play(60)
        def claim(_):
            save=Save(self.path);save.config['native_timed_drops']={'minutes':1,'daily_cap':2}
            try:return len(grant(save,{42:{}}))
            finally:save.close()
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(claim,range(4))),1)
        self.assertEqual(len(self.save.summary()['inventory']),1)

    def test_rng_failure_rolls_back_all_rewards_in_the_claim(self):
        self.play(120)
        class BrokenRng:
            def __init__(self):self.calls=0
            def choice(self,items):
                self.calls+=1
                if self.calls>1:raise RuntimeError('rng failed')
                return items[0]
        with self.assertRaises(RuntimeError):grant(self.save,{42:{}},BrokenRng())
        self.assertEqual(self.save.summary()['inventory'],[])
        self.assertEqual(status(self.save)['claimed'],0)
        self.assertEqual(len(grant(self.save,{42:{}})),2)

    def test_time_across_matches_accumulates_without_counting_reconnect_twice(self):
        self.play(40)
        self.play(40,2)
        self.play(20,session='b'*32)
        self.assertEqual(len(grant(self.save,{42:{}})),1)
        self.assertEqual(status(self.save)['seconds'],60)

    def test_disabled_or_invalid_config_never_grants_items(self):
        self.play(60)
        self.save.config['native_timed_drops']={'minutes':0,'daily_cap':2}
        self.assertEqual(grant(self.save,{42:{}}),[])
        self.assertEqual(status(self.save)['enabled'],0)
        for value in ({'minutes':-1},{'minutes':True},{'daily_cap':0}):
            self.save.config['native_timed_drops']=value
            with self.assertRaises(ValueError):grant(self.save,{42:{}})
        self.assertEqual(self.save.summary()['inventory'],[])
