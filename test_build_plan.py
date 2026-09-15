import unittest

from build_plan import BuildPlan, choose_action


def plan() -> BuildPlan:
    return BuildPlan(
        character="ranger",
        style="ranged kiter",
        weights={"stat_ranged_damage": 3.0, "stat_max_hp": 1.5},
        families=("weapon_smg",),
        preferred_range=250,
        explanation="test plan",
        signature="ranger:ranged kiter",
    )


class BuildPlanTests(unittest.TestCase):
    def test_busy_shop_waits_instead_of_readying(self) -> None:
        state = {
            "phase": "shop",
            "busy": True,
            "offers": [{"token": "x", "affordable": True, "legal": False}],
        }
        self.assertIsNone(choose_action(state, plan()))

    def test_buys_useful_affordable_offer(self) -> None:
        state = {
            "phase": "shop",
            "offers": [
                {
                    "token": "damage",
                    "price": 10,
                    "affordable": True,
                    "legal": True,
                    "effects": [
                        {
                            "key": "stat_ranged_damage",
                            "value": 2,
                            "custom_key": "",
                            "storage_method": 0,
                        }
                    ],
                }
            ],
        }
        self.assertEqual(choose_action(state, plan())["action"], "buy")

    def test_rejects_off_build_weapon_and_readies(self) -> None:
        state = {
            "phase": "shop",
            "offers": [
                {
                    "token": "wrong",
                    "price": 1,
                    "affordable": True,
                    "legal": True,
                    "weapon_id": "weapon_sword",
                    "scaling": [["stat_melee_damage", 1]],
                }
            ],
        }
        self.assertEqual(choose_action(state, plan())["action"], "ready")


if __name__ == "__main__":
    unittest.main()
