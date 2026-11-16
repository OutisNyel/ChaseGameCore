from __future__ import annotations

import unittest

from chase_gamecore import ChaseGameCore, EnvConfig, GridMap, MapCatalog, Scenario
from chase_gamecore.pathfinding import (
    CARDINAL_DIRECTIONS,
    OFFICIAL_CARDINAL_DIRECTIONS,
    astar_path,
    distance_field,
    next_step_from_field,
)


def open_map() -> GridMap:
    cells = [[1] * 128 for _ in range(128)]
    return GridMap(1, tuple(tuple(row) for row in cells), source="test:open")


def wall_map() -> GridMap:
    cells = [[1] * 128 for _ in range(128)]
    cells[64][70] = 0
    cells[64][69] = 0
    return GridMap(1, tuple(tuple(row) for row in cells), source="test:wall")


def blocked_corner_map() -> GridMap:
    cells = [[1] * 128 for _ in range(128)]
    cells[64][65] = 0
    cells[63][64] = 0
    return GridMap(1, tuple(tuple(row) for row in cells), source="test:corner")


def env_for(
    scenario: Scenario,
    *,
    grid: GridMap | None = None,
    max_step: int = 100,
    buff_cooldown: int = 200,
    monster_pursuit: str = "official-astar-v1",
    monster_speedup: int = 500,
) -> ChaseGameCore:
    config = EnvConfig(
        maps=(1,),
        seed=3,
        treasure_count=0,
        buff_count=0,
        max_step=max_step,
        monster_interval=300,
        monster_speedup=monster_speedup,
        buff_cooldown=buff_cooldown,
        monster_pursuit=monster_pursuit,
    )
    catalog = MapCatalog(maps={1: grid or open_map()})
    return ChaseGameCore(config, map_catalog=catalog, scenario=scenario)


class RuleTests(unittest.TestCase):
    def test_distance_field_without_stop_targets_is_complete(self) -> None:
        distance = distance_field(open_map(), (64, 64), stop_at=iter(()))
        self.assertEqual(64, distance[0][0])

    def test_official_astar_uses_cardinal_shortest_path_around_wall(self) -> None:
        grid = wall_map()
        path = astar_path(
            grid,
            (68, 64),
            (71, 64),
            directions=OFFICIAL_CARDINAL_DIRECTIONS,
        )
        self.assertIsNotNone(path)
        assert path is not None
        self.assertEqual((68, 64), path[0])
        self.assertEqual((71, 64), path[-1])
        self.assertNotIn((69, 64), path)
        self.assertNotIn((70, 64), path)
        self.assertTrue(
            all(
                abs(right[0] - left[0]) + abs(right[1] - left[1]) == 1
                for left, right in zip(path, path[1:])
            )
        )

    def test_official_astar_honors_search_node_cap(self) -> None:
        self.assertIsNone(
            astar_path(
                open_map(),
                (1, 1),
                (126, 126),
                directions=OFFICIAL_CARDINAL_DIRECTIONS,
                max_nodes=1,
            )
        )

    def test_cardinal_and_diagonal_flash_distance(self) -> None:
        cardinal = env_for(Scenario(hero_position=(64, 64), monster_positions=()))
        cardinal.reset()
        cardinal.step(8)
        self.assertEqual((74, 64), cardinal.hero.position)

        diagonal = env_for(Scenario(hero_position=(64, 64), monster_positions=()))
        diagonal.reset()
        diagonal.step(9)
        self.assertEqual((72, 56), diagonal.hero.position)

    def test_flash_chooses_farthest_passable_landing(self) -> None:
        env = env_for(
            Scenario(hero_position=(64, 64), monster_positions=()),
            grid=wall_map(),
        )
        env.reset()
        env.step(8)
        self.assertEqual((74, 64), env.hero.position)

    def test_flash_collects_objects_along_path(self) -> None:
        env = env_for(
            Scenario(
                hero_position=(64, 64),
                monster_positions=(),
                treasure_positions=((68, 64),),
                buff_positions=((72, 64),),
            )
        )
        env.reset()
        reward, observation = env.step(8)
        info = observation["observation"]["env_info"]
        self.assertEqual(1, info["treasures_collected"])
        self.assertEqual(1, info["collected_buff"])
        self.assertEqual(101.5, reward["reward"])
        self.assertEqual(50, env.hero.buff_remaining)

    def test_move_stops_at_wall_and_diagonal_requires_an_open_edge(self) -> None:
        env = env_for(
            Scenario(hero_position=(64, 64), monster_positions=()),
            grid=blocked_corner_map(),
        )
        env.reset()
        env.step(0)
        self.assertEqual((64, 64), env.hero.position)
        env.step(1)
        self.assertEqual((64, 64), env.hero.position)

    def test_buff_duration_counts_action_steps(self) -> None:
        env = env_for(
            Scenario(
                hero_position=(20, 64),
                monster_positions=(),
                buff_positions=((21, 64),),
            ),
            max_step=80,
        )
        env.reset()
        env.step(0)
        self.assertEqual(50, env.hero.buff_remaining)
        for index in range(50):
            env.step(4 if index % 2 == 0 else 0)
        self.assertEqual(0, env.hero.buff_remaining)

    def test_monster_pursuit_and_capture(self) -> None:
        env = env_for(
            Scenario(hero_position=(64, 64), monster_positions=((67, 64),)),
        )
        env.reset()
        _, observation = env.step(0)  # move toward it; monster closes to distance one
        self.assertTrue(observation["terminated"])
        self.assertLessEqual(
            max(
                abs(env.monsters[0].position[0] - env.hero.position[0]),
                abs(env.monsters[0].position[1] - env.hero.position[1]),
            ),
            1,
        )

    def test_observed_monster_profile_uses_one_cardinal_unit_per_speed(self) -> None:
        env = env_for(
            Scenario(hero_position=(64, 64), monster_positions=((67, 67),)),
            monster_pursuit="observed-cardinal-v1",
        )
        env.reset()
        env.step(3)  # hero moves northwest; monster still gets one cardinal unit
        before = (67, 67)
        after = env.monsters[0].position
        self.assertEqual(1, abs(after[0] - before[0]) + abs(after[1] - before[1]))

    def test_observed_profile_balances_axes_on_equal_length_open_paths(self) -> None:
        grid = open_map()
        goal = (64, 64)
        field = distance_field(grid, goal, directions=CARDINAL_DIRECTIONS)
        current = (68, 68)
        steps = []
        for _ in range(4):
            next_position = next_step_from_field(
                grid,
                current,
                goal,
                field,
                directions=CARDINAL_DIRECTIONS,
                prefer_goal_proximity=True,
            )
            steps.append((next_position[0] - current[0], next_position[1] - current[1]))
            current = next_position
        self.assertEqual([(0, -1), (-1, 0), (0, -1), (-1, 0)], steps)

    def test_observed_profile_speed_two_uses_two_cardinal_units(self) -> None:
        env = env_for(
            Scenario(hero_position=(64, 64), monster_positions=((72, 72),)),
            monster_pursuit="observed-cardinal-v1",
            monster_speedup=1,
        )
        env.reset()
        env.step(3)
        distance_moved = abs(env.monsters[0].position[0] - 72) + abs(
            env.monsters[0].position[1] - 72
        )
        self.assertEqual(2, distance_moved)
        self.assertEqual(2, env.monsters[0].speed)

    def test_official_speed_boost_applies_after_threshold_turn(self) -> None:
        env = env_for(
            Scenario(hero_position=(64, 64), monster_positions=((72, 72),)),
            monster_speedup=1,
        )
        env.reset()
        env.step(3)
        first_turn_distance = abs(env.monsters[0].position[0] - 72) + abs(
            env.monsters[0].position[1] - 72
        )
        self.assertEqual(1, first_turn_distance)
        self.assertEqual(2, env.monsters[0].speed)
        before = env.monsters[0].position
        env.step(3)
        second_turn_distance = abs(env.monsters[0].position[0] - before[0]) + abs(
            env.monsters[0].position[1] - before[1]
        )
        self.assertEqual(2, second_turn_distance)

    def test_official_profile_uses_cardinal_astar_and_records_state(self) -> None:
        env = env_for(
            Scenario(hero_position=(64, 64), monster_positions=((68, 68),)),
        )
        env.reset()
        before = env.monsters[0].position
        env.step(3)
        monster = env.monsters[0]
        self.assertEqual(
            1,
            abs(monster.position[0] - before[0])
            + abs(monster.position[1] - before[1]),
        )
        self.assertEqual(before, monster.previous_position)
        self.assertIn(monster.last_move_axis, ("x", "z"))

    def test_official_profile_prevents_monster_grid_overlap(self) -> None:
        env = env_for(
            Scenario(
                hero_position=(60, 64),
                monster_positions=((65, 64), (64, 64)),
            ),
            max_step=50,
        )
        env.reset()
        env.step_no = 11
        env.monster_interval = 11
        env._spawn_second_monster_if_due()
        self.assertEqual(2, len(env.monsters))
        env.step(4)
        positions = [monster.position for monster in env.monsters]
        self.assertEqual(len(positions), len(set(positions)))

    def test_second_monster_may_spawn_on_current_hero_cell(self) -> None:
        config = EnvConfig(
            maps=(1,),
            seed=3,
            treasure_count=0,
            buff_count=0,
            max_step=50,
            monster_interval=11,
            monster_speedup=500,
        )
        env = ChaseGameCore(
            config,
            map_catalog=MapCatalog(maps={1: open_map()}),
            scenario=Scenario(hero_position=(64, 64), monster_positions=((80, 80),)),
        )
        env.reset()
        env._second_monster_enabled = True
        env.hero_history = [env.hero.position] * 11
        env.step_no = 11
        env._spawn_second_monster_if_due()
        self.assertEqual(env.hero.position, env.monsters[1].position)

    def test_legacy_monster_profile_keeps_diagonal_research_baseline(self) -> None:
        env = env_for(
            Scenario(hero_position=(64, 64), monster_positions=((68, 68),)),
            monster_pursuit="legacy-diagonal-v1",
        )
        env.reset()
        env.step(3)
        self.assertEqual((67, 67), env.monsters[0].position)

    def test_max_step_truncates_without_monsters(self) -> None:
        env = env_for(
            Scenario(hero_position=(64, 64), monster_positions=()),
            max_step=1,
        )
        env.reset()
        _, observation = env.step(0)
        self.assertFalse(observation["terminated"])
        self.assertTrue(observation["truncated"])

    def test_second_monster_spawns_at_history_position(self) -> None:
        config = EnvConfig(
            maps=(1,),
            seed=3,
            treasure_count=0,
            buff_count=0,
            max_step=50,
            monster_interval=11,
            monster_speedup=500,
        )
        env = ChaseGameCore(
            config,
            map_catalog=MapCatalog(maps={1: open_map()}),
            scenario=Scenario(hero_position=(64, 64)),
        )
        env.reset()
        first = env.monsters[0].position
        dx = (env.hero.position[0] > first[0]) - (env.hero.position[0] < first[0])
        dz = (env.hero.position[1] > first[1]) - (env.hero.position[1] < first[1])
        away_action = {
            (1, 0): 0,
            (1, -1): 1,
            (0, -1): 2,
            (-1, -1): 3,
            (-1, 0): 4,
            (-1, 1): 5,
            (0, 1): 6,
            (1, 1): 7,
        }[(dx, dz)]
        env.step(away_action + 8)
        expected_spawn = env.hero.position
        for _ in range(10):
            _, observation = env.step(away_action)
            self.assertFalse(observation["terminated"])
        self.assertEqual(2, len(env.monsters))
        self.assertEqual(expected_spawn, env.monsters[1].start_position)
        self.assertEqual(env.monsters[1].start_position, env.monsters[1].position)

    def test_limited_distance_field_matches_full_field_at_targets(self) -> None:
        grid = wall_map()
        goal = (64, 64)
        targets = [(71, 64), (60, 70), (64, 64)]
        full = distance_field(grid, goal, directions=CARDINAL_DIRECTIONS)
        limited = distance_field(
            grid, goal, stop_at=targets, directions=CARDINAL_DIRECTIONS
        )

        for x, z in targets:
            self.assertEqual(limited[z][x], full[z][x])
        # The search stops early instead of flooding the whole map.
        self.assertEqual(limited[0][0], -1)
        # An unreachable target keeps the search complete.
        blocked = distance_field(
            grid, goal, stop_at=[(70, 64), (-1, 5)], directions=CARDINAL_DIRECTIONS
        )
        self.assertEqual(blocked, full)

    def test_replay_recording_can_be_disabled_without_changing_play(self) -> None:
        def play(record_replay: bool) -> tuple[list[object], int]:
            env = ChaseGameCore(
                EnvConfig(maps=(1,), seed=11, max_step=40),
                map_catalog=MapCatalog(maps={1: wall_map()}),
                record_replay=record_replay,
            )
            trace: list[object] = [env.reset()]
            for step in range(40):
                if trace[-1]["terminated"] or trace[-1]["truncated"]:
                    break
                trace.append(env.step(step % 8)[1])
            return trace, len(env.replay_document()["frames"])

        recorded, recorded_frames = play(True)
        silent, silent_frames = play(False)
        self.assertEqual(recorded, silent)
        self.assertEqual(recorded_frames, len(recorded))
        self.assertEqual(silent_frames, 0)


if __name__ == "__main__":
    unittest.main()
