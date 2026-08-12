from __future__ import annotations

import threading
import unittest

from chase_gamecore import EnvConfig
from chase_gamecore.remote import RemoteEnv, make_server


class RemoteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = make_server(
            "127.0.0.1",
            0,
            config=EnvConfig(
                maps=(1,),
                treasure_count=0,
                buff_count=0,
                max_step=3,
                monster_interval=300,
                monster_speedup=500,
            ),
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.client = RemoteEnv(f"http://127.0.0.1:{self.server.server_port}")

    def tearDown(self) -> None:
        self.client.close()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def test_round_trip_and_replay(self) -> None:
        observation = self.client.reset(seed=11)
        self.assertEqual(0, observation["frame_no"])
        reward, observation = self.client.step(0)
        self.assertEqual(1, reward["frame_no"])
        replay = self.client.replay_document()
        self.assertEqual("chase-gamecore-replay/v1", replay["schema"])
        self.assertEqual(2, len(replay["frames"]))
        self.assertEqual(1.5, replay["frames"][1]["score_delta"])
        self.assertEqual(8, replay["metadata"]["rules"]["flash_diagonal_distance"])
        self.assertEqual(
            "observed-cardinal-v1",
            replay["metadata"]["rules"]["monster_pursuit"],
        )


if __name__ == "__main__":
    unittest.main()
