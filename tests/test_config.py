from __future__ import annotations

import unittest

from chase_gamecore.config import ConfigError, EnvConfig


class EnvConfigTests(unittest.TestCase):
    def test_parses_documented_nested_keys(self) -> None:
        config = EnvConfig.from_user_config(
            {
                "env_conf": {
                    "map": [2, 4],
                    "map_random": True,
                    "treasure_count": 3,
                    "max_step": 99,
                    "future_wrapper_key": "ignored",
                }
            }
        )
        self.assertEqual((2, 4), config.maps)
        self.assertTrue(config.map_random)
        self.assertEqual(3, config.treasure_count)
        self.assertEqual(99, config.max_step)

    def test_rejects_invalid_public_ranges(self) -> None:
        with self.assertRaises(ConfigError):
            EnvConfig.from_user_config({"env_conf": {"treasure_count": 11}})
        with self.assertRaises(ConfigError):
            EnvConfig.from_user_config({"env_conf": {"talent_cooldown": 49}})
        with self.assertRaises(ConfigError):
            EnvConfig.from_user_config({"env_conf": {"monster_interval": 10}})
        with self.assertRaises(ConfigError):
            EnvConfig.from_user_config({"env_conf": {"map_random": "false"}})
        with self.assertRaises(ConfigError):
            EnvConfig.from_user_config({"env_conf": {"max_step": 1.5}})


if __name__ == "__main__":
    unittest.main()
