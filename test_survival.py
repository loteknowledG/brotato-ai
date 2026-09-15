import unittest
from config_reload import DEFAULTS
from tactics import decide_raw
from motion import MotionState


class SurvivalTests(unittest.TestCase):
    def decide(self, x=600, y=780, enemies=None, loot=None):
        return decide_raw(x,y,enemies or [],loot or [],dict(DEFAULTS))

    def test_coin_does_not_override_close_enemy(self):
        dx,dy,action,_,coin=self.decide(enemies=[{'x':630,'y':780}],loot=[{'x':600,'y':780}])
        self.assertEqual(action,'DODGE')
        self.assertLess(dx,0)
        self.assertIsNone(coin)

    def test_wall_escape_does_not_run_outside(self):
        dx,dy,*_=self.decide(x=55,enemies=[{'x':90,'y':780}])
        self.assertGreaterEqual(55+dx*100,DEFAULTS['arena_min_x'])
        self.assertGreater(abs(dy),0.5)

    def test_avoids_second_enemy_on_escape_route(self):
        dx,dy,*_=self.decide(enemies=[{'x':630,'y':780},{'x':530,'y':780}])
        self.assertGreater(abs(dy),0.7)

    def test_safe_loot_still_collected(self):
        dx,dy,action,_,_=self.decide(loot=[{'x':650,'y':780}])
        self.assertGreater(dx,0)
        self.assertNotEqual(action,'DODGE')

    def test_motion_preserves_dodge_when_surrounded(self):
        enemies=[{'x':600+i,'y':780} for i in range(6)]
        result=MotionState().apply(600,780,0,-1,'DODGE',0,dict(DEFAULTS),enemies)
        self.assertEqual(result,(0,-1,'DODGE'))


if __name__=='__main__': unittest.main()
