from __future__ import annotations

import unittest

from chase_gamecore import ChaseGameCore, EnvConfig, EpisodeDoneError, Scenario


class EnvironmentContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.env = ChaseGameCore(
            EnvConfig(
                maps=(1,),
                seed=7,
                treasure_count=2,
                buff_count=1,
                monster_interval=50,
                monster_speedup=70,
                max_step=80,
            )
        )

    def test_reset_and_step_shapes(self) -> None:
        observation = self.env.reset()
        self.assertEqual(0, observation["frame_no"])
        self.assertFalse(observation["terminated"])
        self.assertFalse(observation["truncated"])
        payload = observation["observation"]
        self.assertEqual(21, len(payload["map_info"]))
        self.assertTrue(all(len(row) == 21 for row in payload["map_info"]))
        self.assertEqual(16, len(payload["legal_act"]))
        self.assertEqual([1] * 16, payload["legal_action"])

        env_reward, observation = self.env.step(0)
        self.assertEqual(1, env_reward["frame_no"])
        self.assertEqual(1.5, env_reward["reward"])
        self.assertEqual(1, observation["observation"]["env_info"]["step_no"])
        self.assertIn("heroes", observation["observation"]["frame_state"])
        self.assertIn("monsters", observation["observation"]["frame_state"])
        self.assertIn("organs", observation["observation"]["frame_state"])

    def test_same_seed_and_actions_produce_same_observations(self) -> None:
        left = ChaseGameCore(self.env.base_config)
        right = ChaseGameCore(self.env.base_config)
        self.assertEqual(left.reset(), right.reset())
        for action in (0, 2, 8, 4, 6):
            left_result = left.step(action)
            right_result = right.step(action)
            self.assertEqual(left_result, right_result)
            if left_result[1]["terminated"] or left_result[1]["truncated"]:
                break

    def test_flash_mask_enters_cooldown(self) -> None:
        observation = self.env.reset()
        _, observation = self.env.step(8)
        self.assertEqual([0] * 8, observation["observation"]["legal_action"][8:])
        self.assertEqual(
            self.env.config.talent_cooldown,
            observation["observation"]["frame_state"]["heroes"]["flash_cooldown"],
        )
        _, observation = self.env.step(0)
        self.assertEqual(
            self.env.config.talent_cooldown - 1,
            observation["observation"]["frame_state"]["heroes"]["flash_cooldown"],
        )

    def test_invalid_action_and_step_after_done_are_rejected(self) -> None:
        env = ChaseGameCore(
            EnvConfig(
                maps=(1,),
                treasure_count=0,
                buff_count=0,
                max_step=1,
                monster_interval=300,
                monster_speedup=500,
            ),
            scenario=Scenario(monster_positions=()),
        )
        env.reset()
        with self.assertRaises(ValueError):
            env.step(16)
        with self.assertRaises(ValueError):
            env.step(1.0)
        env.step(0)
        with self.assertRaises(EpisodeDoneError):
            env.step(0)


if __name__ == "__main__":
    unittest.main()
