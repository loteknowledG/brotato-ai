import json
import tempfile
import unittest
from pathlib import Path
from learning import Learner, PROFILES


class LearningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/'learning.json'

    def episode(self, learner, wave=1, damage=False):
        for tick in range(9):
            learner.observe(wave,100-tick*5 if damage else 100,100,tick,tick*.5)

    def test_persists_and_explores(self):
        learner=Learner(self.path)
        self.episode(learner)
        learner.finish(completed=True)
        other=Learner(self.path)
        other.observe(1,100,100,0,0)
        self.assertEqual(other.profile,'cautious')
        self.assertEqual(other.state['contexts']['0']['balanced']['count'],1)

    def test_damage_and_death_reduce_reward(self):
        good=Learner(self.path)
        self.episode(good)
        good.finish(completed=True)
        good_reward=good.state['last_episode']['reward']
        bad=Learner(Path(self.temp.name)/'bad.json')
        self.episode(bad,damage=True)
        bad.finish(died=True)
        self.assertLess(bad.state['last_episode']['reward'],good_reward)

    def test_pause_does_not_add_survival(self):
        learner=Learner(self.path)
        learner.observe(1,100,100,0,0)
        learner.suspend()
        learner.observe(1,100,100,0,100)
        self.assertEqual(learner.seconds,0)

    def test_abort_not_trained(self):
        learner=Learner(self.path)
        self.episode(learner)
        learner.finish()
        self.assertFalse(self.path.exists())

    def test_wave_change_records_once(self):
        learner=Learner(self.path)
        self.episode(learner)
        learner.observe(2,100,100,0,5)
        learner.observe(2,100,100,0,5.5)
        self.assertEqual(learner.state['contexts']['0']['balanced']['count'],1)

    def test_corrupt_history_preserved(self):
        self.path.write_text('broken')
        learner=Learner(self.path)
        self.episode(learner)
        learner.finish(completed=True)
        self.assertEqual(self.path.read_text(),'broken')

    def test_safety_floor(self):
        learner=Learner(self.path)
        for name in PROFILES:
            learner.profile=name
            self.assertGreaterEqual(learner.config({'danger_r':55})['danger_r'],110)
            self.assertEqual(learner.config({'danger_r':200})['danger_r'],200)

    def test_prefers_successful_profile_after_exploration(self):
        learner=Learner(self.path)
        learner.context='0'
        records=learner._records()
        for name in records:
            records[name]={'count':10,'mean':1 if name=='cautious' else -1}
        self.assertEqual(learner._choose(),'cautious')


if __name__=='__main__': unittest.main()
