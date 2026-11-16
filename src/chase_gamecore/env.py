"""Independent, deterministic chase-game simulation.

This module implements documented game concepts through original code. It is
not a byte-for-byte recreation and intentionally contains no vendor IPC,
assets, binaries, model code, or private framework components.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import json
import math
from numbers import Integral
from pathlib import Path
from random import Random
from typing import Any, Iterable

from .config import EnvConfig
from .entities import Hero, Monster, Organ
from .maps import GridMap, MapCatalog, Position, nearest_passable
from .pathfinding import (
    CARDINAL_DIRECTIONS,
    DIRECTIONS,
    OFFICIAL_CARDINAL_DIRECTIONS,
    OFFICIAL_FALLBACK_DIRECTIONS,
    astar_path,
    can_step,
    distance_field,
    next_step_from_field,
)


class EpisodeDoneError(RuntimeError):
    """Raised when ``step`` is called after an episode has ended."""


@dataclass(frozen=True, slots=True)
class Scenario:
    """Optional deterministic placements for tests and controlled studies.

    ``None`` selects normal procedural placement; an empty tuple explicitly
    disables that entity type. At most two monster positions are accepted.
    """

    hero_position: Position | None = None
    monster_positions: tuple[Position, ...] | None = None
    treasure_positions: tuple[Position, ...] | None = None
    buff_positions: tuple[Position, ...] | None = None


class ChaseGameCore:
    """Single-environment, cross-platform research simulator.

    The call shape matches the host-side contract used by Root-Chase:

    * ``reset(usr_conf) -> env_obs``
    * ``step(action) -> (env_reward, env_obs)``

    A simulator instance is deterministic for the same configuration, reset
    sequence, scenario, and action sequence. It is intentionally not
    thread-safe; network sessions each own a separate instance.
    """

    ACTION_COUNT = 16

    def __init__(
        self,
        config: EnvConfig | None = None,
        *,
        map_catalog: MapCatalog | None = None,
        map_dir: str | Path | None = None,
        scenario: Scenario | None = None,
        record_replay: bool = True,
    ) -> None:
        # Recording keeps one full state snapshot per step. Throughput-bound
        # callers that never read ``replay_document()`` can turn it off; the
        # simulation itself is unaffected.
        self.record_replay = bool(record_replay)
        self.base_config = (config or EnvConfig()).validate()
        self.map_catalog = map_catalog or MapCatalog(map_dir)
        self.scenario = scenario
        self.episode_index = -1
        self.config = self.base_config
        self.grid: GridMap | None = None
        self.hero: Hero | None = None
        self.monsters: list[Monster] = []
        self.organs: list[Organ] = []
        self.hero_history: list[Position] = []
        self.step_no = 0
        self.monster_interval = self.config.monster_interval
        self.monster_speedup = self.config.monster_speedup
        self.env_id = ""
        self.terminated = False
        self.truncated = False
        self._pending_monster_position: Position | None = None
        self._second_monster_enabled = True
        self._events: list[str] = []
        self._replay_frames: list[dict[str, Any]] = []
        self._last_action: int | None = None
        self._rng: Random | None = None
        self._monster_speed_boosted = False

    def reset(
        self,
        usr_conf: dict[str, Any] | None = None,
        *,
        seed: int | None = None,
    ) -> dict[str, Any]:
        config = EnvConfig.from_user_config(usr_conf, base=self.base_config)
        if seed is not None:
            config = replace(config, seed=int(seed)).validate()
        self.config = config
        self.episode_index += 1
        rng = Random(config.seed + self.episode_index * 1_000_003)
        self._rng = rng

        map_id = rng.choice(config.maps) if config.map_random else config.maps[self.episode_index % len(config.maps)]
        self.grid = self.map_catalog.get(map_id)
        self.env_id = f"chase-{map_id:02d}-{config.seed}-{self.episode_index:06d}"
        self.step_no = 0
        self.terminated = False
        self.truncated = False
        self.monsters = []
        self.organs = []
        self.hero_history = []
        self._events = ["reset"]
        self._replay_frames = []
        self._last_action = None
        self._monster_speed_boosted = False

        self.monster_interval = (
            rng.randint(11, 2000) if config.monster_interval == -1 else config.monster_interval
        )
        self.monster_speedup = (
            rng.randint(1, 2000) if config.monster_speedup == -1 else config.monster_speedup
        )

        self._place_episode(rng)
        observation = self._build_env_obs()
        self._record_frame(action=None, score_delta=0.0)
        return observation

    def step(self, action: int) -> tuple[dict[str, Any], dict[str, Any]]:
        self._require_reset()
        if self.terminated or self.truncated:
            raise EpisodeDoneError("episode is complete; call reset() before step()")
        if isinstance(action, bool) or not isinstance(action, Integral):
            raise ValueError("action must be an integer in [0, 15]")
        action_id = int(action)
        if not 0 <= action_id < self.ACTION_COUNT:
            raise ValueError(f"action must be an integer in [0, 15], got {action!r}")

        assert self.hero is not None
        assert self.grid is not None
        self._events = []
        self._last_action = action_id
        previous_score = self._total_score()
        self.step_no += 1

        self._refresh_buffs()
        flash_remaining_before_action = self.hero.flash_remaining
        buff_was_active = self.hero.buff_remaining > 0
        collected_buff = self._move_hero(action_id)
        if flash_remaining_before_action > 0:
            self.hero.flash_remaining = flash_remaining_before_action - 1
        self.hero_history.append(self.hero.position)

        if self.config.monster_pursuit == "official-astar-v1":
            # The installed 14.0.1/15.0.1 runtime moves existing monsters,
            # spawns monster two, applies the boost, and checks capture last.
            self._move_monsters()
            self._spawn_second_monster_if_due()
            self._boost_monsters_if_due()
            if self._is_caught():
                self.terminated = True
                self._events.append("caught")
        elif self._is_caught():
            # Preserve the original research profiles' ordering so old BFS
            # experiments remain reproducible.
            self.terminated = True
            self._events.append("caught")
        else:
            self._boost_monsters_if_due()
            self._spawn_second_monster_if_due()
            if self._is_caught():
                self.terminated = True
                self._events.append("caught")
            else:
                self._move_monsters()
                if self._is_caught():
                    self.terminated = True
                    self._events.append("caught")

        if buff_was_active and not collected_buff:
            self.hero.buff_remaining = max(0, self.hero.buff_remaining - 1)

        if not self.terminated and self.step_no >= self.config.max_step:
            self.truncated = True
            self._events.append("max_step")

        total_score = self._total_score()
        score_delta = total_score - previous_score
        env_reward = {
            "frame_no": self.step_no,
            "env_id": self.env_id,
            "reward": total_score,
        }
        env_obs = self._build_env_obs()
        self._record_frame(action=action_id, score_delta=score_delta)
        return env_reward, env_obs

    def close(self) -> None:
        """Compatibility no-op for environment managers."""

    def render_state(self) -> dict[str, Any]:
        self._require_reset()
        assert self.hero is not None
        assert self.grid is not None
        return {
            "env_id": self.env_id,
            "map_id": self.grid.map_id,
            "step_no": self.step_no,
            "hero": {
                "x": self.hero.position[0],
                "z": self.hero.position[1],
                "flash_remaining": self.hero.flash_remaining,
                "buff_remaining": self.hero.buff_remaining,
            },
            "monsters": [
                {
                    "id": monster.monster_id,
                    "x": monster.position[0],
                    "z": monster.position[1],
                    "speed": monster.speed,
                }
                for monster in self.monsters
            ],
            "organs": [
                {
                    "id": organ.config_id,
                    "type": "treasure" if organ.sub_type == 1 else "buff",
                    "x": organ.position[0],
                    "z": organ.position[1],
                    "active": organ.active,
                    "respawn_step": organ.respawn_step,
                }
                for organ in self.organs
            ],
            "score": self._total_score(),
            "terminated": self.terminated,
            "truncated": self.truncated,
            "events": list(self._events),
        }

    def replay_document(self) -> dict[str, Any]:
        self._require_reset()
        assert self.grid is not None
        return {
            "schema": "chase-gamecore-replay/v1",
            "metadata": {
                "env_id": self.env_id,
                "map_id": self.grid.map_id,
                "map_source": self.grid.source,
                "seed": self.config.seed,
                "episode_index": self.episode_index,
                "rules": {
                    **self.config.as_rule_profile(),
                    "resolved_monster_interval": self.monster_interval,
                    "resolved_monster_speedup": self.monster_speedup,
                    "profile": "independent-research-v1",
                },
            },
            "map": {
                "width": self.grid.width,
                "height": self.grid.height,
                "cells": [list(row) for row in self.grid.cells],
            },
            "frames": list(self._replay_frames),
        }

    def export_replay(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.replay_document(), ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        return target

    def _place_episode(self, rng: Random) -> None:
        assert self.grid is not None
        scenario = self.scenario or Scenario()
        roads = list(self.grid.passable_positions())
        if len(roads) < 4:
            raise RuntimeError("map does not contain enough passable cells")

        used: set[Position] = set()
        treasure_positions = self._resolve_positions(
            scenario.treasure_positions,
            self.config.treasure_count,
            roads,
            used,
            rng,
            "treasure",
        )
        used.update(treasure_positions)
        buff_positions = self._resolve_positions(
            scenario.buff_positions,
            self.config.buff_count,
            roads,
            used,
            rng,
            "buff",
        )
        used.update(buff_positions)

        if scenario.hero_position is None:
            hero_position = rng.choice([position for position in roads if position not in used])
        else:
            hero_position = self._validate_position(scenario.hero_position, "hero")
            if hero_position in used:
                raise ValueError("hero cannot start on a treasure or buff")
        used.add(hero_position)
        self.hero = Hero(position=hero_position)
        self.hero_history = [hero_position]

        self.organs = [
            Organ(config_id=index + 1, sub_type=1, position=position)
            for index, position in enumerate(treasure_positions)
        ] + [
            Organ(config_id=101 + index, sub_type=2, position=position)
            for index, position in enumerate(buff_positions)
        ]

        if scenario.monster_positions is not None:
            if len(scenario.monster_positions) > 2:
                raise ValueError("a scenario may contain at most two monsters")
            monster_positions = tuple(
                self._validate_position(position, f"monster {index + 1}")
                for index, position in enumerate(scenario.monster_positions)
            )
            if len(set(monster_positions)) != len(monster_positions):
                raise ValueError("monster positions must be unique")
            if any(position in used for position in monster_positions):
                raise ValueError("a monster cannot start on the hero or an organ")
            if monster_positions:
                self.monsters.append(
                    Monster(14, monster_positions[0], monster_positions[0], spawned_step=0)
                )
            self._pending_monster_position = (
                monster_positions[1] if len(monster_positions) > 1 else None
            )
            self._second_monster_enabled = len(monster_positions) > 1
        else:
            first = self._first_monster_position(hero_position, used, roads, rng)
            self.monsters.append(Monster(14, first, first, spawned_step=0))
            self._pending_monster_position = None
            self._second_monster_enabled = True

    def _resolve_positions(
        self,
        explicit: tuple[Position, ...] | None,
        count: int,
        roads: list[Position],
        used: set[Position],
        rng: Random,
        label: str,
    ) -> tuple[Position, ...]:
        if explicit is not None:
            positions = tuple(self._validate_position(position, label) for position in explicit)
            if len(set(positions)) != len(positions) or any(position in used for position in positions):
                raise ValueError(f"{label} positions must be unique and non-overlapping")
            return positions
        available = [position for position in roads if position not in used]
        if count > len(available):
            raise RuntimeError(f"not enough road cells to place {count} {label}s")
        return tuple(rng.sample(available, count))

    def _validate_position(self, position: Position, label: str) -> Position:
        assert self.grid is not None
        try:
            raw_x, raw_z = position
        except (TypeError, ValueError) as error:
            raise ValueError(f"{label} position must be an (x, z) pair") from error
        if (
            isinstance(raw_x, bool)
            or isinstance(raw_z, bool)
            or not isinstance(raw_x, Integral)
            or not isinstance(raw_z, Integral)
        ):
            raise ValueError(f"{label} position must contain integer coordinates")
        value = int(raw_x), int(raw_z)
        if not self.grid.is_passable(value):
            raise ValueError(f"{label} position {value} is not passable")
        return value

    def _first_monster_position(
        self,
        hero: Position,
        used: set[Position],
        roads: Iterable[Position],
        rng: Random,
    ) -> Position:
        radius = self.config.vision_radius
        # Walk only the square ring at Chebyshev distance ``radius``, in the
        # same row-major order as ``roads`` so the seeded choice is unchanged.
        assert self.grid is not None
        is_passable = self.grid.is_passable
        hero_x, hero_z = hero
        candidates = []
        for z in range(hero_z - radius, hero_z + radius + 1):
            if abs(z - hero_z) == radius:
                columns: Iterable[int] = range(hero_x - radius, hero_x + radius + 1)
            else:
                columns = (hero_x - radius, hero_x + radius) if radius else (hero_x,)
            for x in columns:
                position = (x, z)
                if is_passable(position) and position not in used:
                    candidates.append(position)
        if candidates:
            return rng.choice(candidates)
        target = hero[0] + radius, hero[1]
        return nearest_passable(self.grid, target, excluded=used)

    def _move_hero(self, action: int) -> bool:
        assert self.hero is not None
        assert self.grid is not None
        direction = DIRECTIONS[action % 8]
        path: list[Position] = [self.hero.position]
        collected_buff = False

        if action < 8:
            speed = 1 + (self.config.buff_extra_speed if self.hero.buff_remaining > 0 else 0)
            current = self.hero.position
            for _ in range(speed):
                if not can_step(self.grid, current, direction):
                    self._events.append("move_blocked")
                    break
                current = current[0] + direction[0], current[1] + direction[1]
                path.append(current)
            self.hero.position = current
        elif self.hero.flash_remaining > 0:
            self._events.append("flash_on_cooldown")
        else:
            distance = (
                self.config.flash_diagonal_distance
                if direction[0] and direction[1]
                else self.config.flash_cardinal_distance
            )
            origin = self.hero.position
            ray = [
                (origin[0] + direction[0] * offset, origin[1] + direction[1] * offset)
                for offset in range(1, distance + 1)
            ]
            landing = origin
            for candidate in reversed(ray):
                if self.grid.is_passable(candidate):
                    landing = candidate
                    break
            path.extend(ray[: max(abs(landing[0] - origin[0]), abs(landing[1] - origin[1]))])
            self.hero.position = landing
            self.hero.flash_remaining = self.config.talent_cooldown
            self.hero.flash_count += 1
            self._events.append("flash")

        for position in path:
            if self._collect_at(position):
                collected_buff = True
        return collected_buff

    def _collect_at(self, position: Position) -> bool:
        assert self.hero is not None
        collected_buff = False
        for organ in self.organs:
            if not organ.active or organ.position != position:
                continue
            organ.active = False
            if organ.sub_type == 1:
                self.hero.treasures_collected += 1
                self._events.append(f"treasure:{organ.config_id}")
            else:
                self.hero.buffs_collected += 1
                self.hero.buff_remaining = self.config.buff_duration
                organ.respawn_step = self.step_no + self.config.buff_cooldown
                collected_buff = True
                self._events.append(f"buff:{organ.config_id}")
        return collected_buff

    def _refresh_buffs(self) -> None:
        for organ in self.organs:
            if (
                organ.sub_type == 2
                and not organ.active
                and organ.respawn_step is not None
                and self.step_no >= organ.respawn_step
            ):
                organ.active = True
                organ.respawn_step = None
                self._events.append(f"buff_respawn:{organ.config_id}")

    def _spawn_second_monster_if_due(self) -> None:
        if not self._second_monster_enabled or len(self.monsters) >= 2:
            return
        if self.step_no < self.monster_interval:
            return
        assert self.grid is not None
        assert self.hero is not None
        if self._pending_monster_position is not None:
            position = self._pending_monster_position
        else:
            position = self.hero_history[-11] if len(self.hero_history) >= 11 else self.hero_history[0]
            occupied = [monster.position for monster in self.monsters]
            if position in occupied:
                position = nearest_passable(self.grid, position, excluded=occupied)
        self.monsters.append(
            Monster(
                15,
                position,
                position,
                spawned_step=self.step_no,
                speed=2 if self._monster_speed_boosted else 1,
            )
        )
        self._events.append("monster_spawn:15")

    def _move_monsters(self) -> None:
        assert self.hero is not None
        assert self.grid is not None
        if self.config.monster_pursuit == "official-astar-v1":
            self._move_monsters_official()
            return

        monster_directions = (
            CARDINAL_DIRECTIONS
            if self.config.monster_pursuit == "observed-cardinal-v1"
            else DIRECTIONS
        )
        distance = distance_field(
            self.grid,
            self.hero.position,
            stop_at=(monster.position for monster in self.monsters),
            directions=monster_directions,
        )
        for monster in self.monsters:
            for _ in range(monster.speed):
                monster.position = next_step_from_field(
                    self.grid,
                    monster.position,
                    self.hero.position,
                    distance,
                    directions=monster_directions,
                    prefer_goal_proximity=(
                        self.config.monster_pursuit == "observed-cardinal-v1"
                    ),
                )

    def _move_monsters_official(self) -> None:
        """Approximate the 14.0.1/15.0.1 per-action A* pursuit state machine."""

        assert self.hero is not None
        assert self.grid is not None
        assert self._rng is not None

        if not self.monsters:
            return
        target = self.hero.position
        occupied = {monster.position: monster.monster_id for monster in self.monsters}

        # A monster only ever reads the cost of passable cells within ``speed``
        # cardinal steps of where it starts the turn, so the search from the
        # hero can stop once those cells are resolved. Cells that turn out to
        # be disconnected still force the full search and keep cost -1.
        is_passable = self.grid.is_passable
        needed: set[Position] = set()
        for monster in self.monsters:
            reach = monster.speed
            monster_x, monster_z = monster.position
            for dx in range(-reach, reach + 1):
                span = reach - abs(dx)
                for dz in range(-span, span + 1):
                    cell = (monster_x + dx, monster_z + dz)
                    if is_passable(cell):
                        needed.add(cell)

        # Remaining cardinal shortest-path costs are equivalent to the
        # official per-candidate path cost on this uniform GridMap. The initial
        # route still uses capped A* so disconnected/over-budget searches enter
        # the observed greedy fallback.
        remaining_cost = distance_field(
            self.grid,
            target,
            stop_at=needed,
            directions=OFFICIAL_CARDINAL_DIRECTIONS,
        )

        for monster in self.monsters:
            current = monster.position
            if current == target:
                continue

            path = astar_path(
                self.grid,
                current,
                target,
                directions=OFFICIAL_CARDINAL_DIRECTIONS,
                max_nodes=10_000,
            )
            if path is None or len(path) < 2:
                self._move_monster_greedy(monster, occupied, target)
                continue

            path_index = 1
            steps_moved = 0
            for _ in range(monster.speed):
                choice = self._choose_official_shortest_step(
                    monster,
                    occupied,
                    target,
                    remaining_cost,
                )
                if choice is None:
                    if path_index >= len(path):
                        break
                    choice = path[path_index]

                occupied_by = occupied.get(choice)
                if occupied_by is not None and occupied_by != monster.monster_id:
                    self._events.append(
                        f"monster_blocked:{monster.monster_id}:{occupied_by}"
                    )
                    break

                previous = monster.position
                monster.previous_position = previous
                monster.last_move_axis = self._movement_axis(previous, choice)
                monster.position = choice
                occupied.pop(previous, None)
                occupied[choice] = monster.monster_id
                path_index += 1
                steps_moved += 1

            if steps_moved:
                self._events.append(f"monster_move:{monster.monster_id}:{steps_moved}")

    def _choose_official_shortest_step(
        self,
        monster: Monster,
        occupied: dict[Position, int],
        target: Position,
        remaining_cost: list[list[int]],
    ) -> Position | None:
        assert self.grid is not None
        assert self._rng is not None

        best_score: float | None = None
        best: list[Position] = []
        for candidate in (
            (monster.position[0] + dx, monster.position[1] + dz)
            for dx, dz in OFFICIAL_CARDINAL_DIRECTIONS
        ):
            occupied_by = occupied.get(candidate)
            if not self.grid.is_passable(candidate) or (
                occupied_by is not None and occupied_by != monster.monster_id
            ):
                continue
            cost = remaining_cost[candidate[1]][candidate[0]]
            if cost < 0:
                continue

            score = float(cost)
            if candidate == monster.previous_position:
                score += 0.25
            axis = self._movement_axis(monster.position, candidate)
            if monster.last_move_axis == axis:
                score += 0.05

            if best_score is None or score < best_score:
                best_score = score
                best = [candidate]
            elif abs(score - best_score) < 1e-6:
                best.append(candidate)

        return self._rng.choice(best) if best else None

    def _move_monster_greedy(
        self,
        monster: Monster,
        occupied: dict[Position, int],
        target: Position,
    ) -> None:
        assert self.grid is not None
        assert self._rng is not None

        best_score: float | None = None
        best: list[Position] = []
        for direction in OFFICIAL_FALLBACK_DIRECTIONS:
            candidate = (
                monster.position[0] + direction[0],
                monster.position[1] + direction[1],
            )
            occupied_by = occupied.get(candidate)
            if occupied_by is not None and occupied_by != monster.monster_id:
                continue
            if not can_step(self.grid, monster.position, direction):
                continue

            score = float(
                max(abs(target[0] - candidate[0]), abs(target[1] - candidate[1]))
            )
            if candidate == monster.previous_position:
                score += 0.25
            if best_score is None or score < best_score:
                best_score = score
                best = [candidate]
            elif abs(score - best_score) < 1e-6:
                best.append(candidate)

        if not best:
            return
        choice = self._rng.choice(best)
        previous = monster.position
        monster.previous_position = previous
        monster.position = choice
        occupied.pop(previous, None)
        occupied[choice] = monster.monster_id
        self._events.append(f"monster_fallback:{monster.monster_id}")

    @staticmethod
    def _movement_axis(source: Position, target: Position) -> str:
        if source[0] != target[0]:
            return "x"
        if source[1] != target[1]:
            return "z"
        return "none"

    def _boost_monsters_if_due(self) -> None:
        if self._monster_speed_boosted or self.step_no < self.monster_speedup:
            return
        for monster in self.monsters:
            monster.speed += 1
        self._monster_speed_boosted = True
        self._events.append("monster_speed_boost")

    def _monster_speed(self) -> int:
        return max((monster.speed for monster in self.monsters), default=1)

    def _is_caught(self) -> bool:
        assert self.hero is not None
        return any(
            self._positions_touch(monster.position, self.hero.position)
            for monster in self.monsters
        )

    def _positions_touch(self, left: Position, right: Position) -> bool:
        return max(abs(left[0] - right[0]), abs(left[1] - right[1])) <= self.config.catch_radius

    def _total_score(self) -> float:
        treasures = self.hero.treasures_collected if self.hero else 0
        return self.step_no * self.config.step_score + treasures * self.config.treasure_score

    def _build_env_obs(self) -> dict[str, Any]:
        assert self.hero is not None
        assert self.grid is not None
        local_frame = self._frame_state(global_view=False)
        global_frame = self._frame_state(global_view=True)
        step_score = self.step_no * self.config.step_score
        treasure_score = self.hero.treasures_collected * self.config.treasure_score
        legal = [True] * 8 + [self.hero.flash_remaining == 0] * 8
        env_info = {
            "total_score": step_score + treasure_score,
            "step_no": self.step_no,
            "step_score": step_score,
            "pos": self._position(self.hero.position),
            "treasure_score": treasure_score,
            "treasure_id": [
                organ.config_id for organ in self.organs if organ.sub_type == 1 and organ.active
            ],
            "monster_interval": self.monster_interval,
            "total_map": len(self.config.maps),
            "map_random": int(self.config.map_random),
            "max_step": self.config.max_step,
            "finished_steps": self.step_no,
            "flash_count": self.hero.flash_count,
            "flash_cooldown": self.config.talent_cooldown,
            "total_buff": sum(organ.sub_type == 2 for organ in self.organs),
            "collected_buff": self.hero.buffs_collected,
            "buff_refresh_time": self.config.buff_cooldown,
            "total_treasure": sum(organ.sub_type == 1 for organ in self.organs),
            "treasures_collected": self.hero.treasures_collected,
            "monster_speed": self._monster_speed(),
        }
        return {
            "env_id": self.env_id,
            "frame_no": self.step_no,
            "observation": {
                "step_no": self.step_no,
                "frame_state": local_frame,
                "env_info": env_info,
                "map_info": self.grid.local_view(self.hero.position, self.config.vision_radius),
                "legal_act": legal,
                "legal_action": [int(value) for value in legal],
            },
            "extra_info": {
                "frame_state": global_frame,
                "map_id": self.grid.map_id,
                "result_code": 0,
                "result_message": "ok",
                "implementation": "independent-research-v1",
                "events": list(self._events),
            },
            "terminated": self.terminated,
            "truncated": self.truncated,
        }

    def _frame_state(self, *, global_view: bool) -> dict[str, Any]:
        assert self.hero is not None
        hero_state = {
            "hero_id": 1,
            "pos": self._position(self.hero.position),
            "treasure_score": self.hero.treasures_collected * self.config.treasure_score,
            "step_score": self.step_no * self.config.step_score,
            "treasure_collected_count": self.hero.treasures_collected,
            "flash_cooldown": self.hero.flash_remaining,
            "buff_remaining_time": self.hero.buff_remaining,
        }
        monsters = [self._monster_state(monster, global_view=global_view) for monster in self.monsters]
        organs = [
            self._organ_state(organ)
            for organ in self.organs
            if global_view or self._is_visible(organ.position)
        ]
        return {
            "frame_no": self.step_no,
            "heroes": hero_state,
            "monsters": monsters,
            "organs": organs,
        }

    def _monster_state(self, monster: Monster, *, global_view: bool) -> dict[str, Any]:
        visible = self._is_visible(monster.position)
        exposed = global_view or visible
        return {
            "monster_id": monster.monster_id,
            "pos": self._position(monster.position if exposed else (-1, -1)),
            "start_pos": self._position(monster.start_position),
            "hero_l2_distance": self._distance_bucket(monster.position),
            "hero_relative_direction": self._relative_direction(monster.position),
            "speed": monster.speed if exposed else -1,
            "monster_interval": self.monster_interval,
            "is_in_view": int(visible),
        }

    def _organ_state(self, organ: Organ) -> dict[str, Any]:
        return {
            "sub_type": organ.sub_type,
            "config_id": organ.config_id,
            "status": int(organ.active),
            "pos": self._position(organ.position),
            "hero_l2_distance": self._distance_bucket(organ.position),
            "hero_relative_direction": self._relative_direction(organ.position),
        }

    def _is_visible(self, position: Position) -> bool:
        assert self.hero is not None
        return max(
            abs(position[0] - self.hero.position[0]),
            abs(position[1] - self.hero.position[1]),
        ) <= self.config.vision_radius

    def _distance_bucket(self, position: Position) -> int:
        assert self.hero is not None
        distance = math.hypot(
            position[0] - self.hero.position[0],
            position[1] - self.hero.position[1],
        )
        return min(5, int(distance // 30.0))

    def _relative_direction(self, position: Position) -> int:
        assert self.hero is not None
        dx = (position[0] > self.hero.position[0]) - (position[0] < self.hero.position[0])
        dz = (position[1] > self.hero.position[1]) - (position[1] < self.hero.position[1])
        return {
            (0, 0): 0,
            (1, 0): 1,
            (1, -1): 2,
            (0, -1): 3,
            (-1, -1): 4,
            (-1, 0): 5,
            (-1, 1): 6,
            (0, 1): 7,
            (1, 1): 8,
        }[(dx, dz)]

    @staticmethod
    def _position(position: Position) -> dict[str, int]:
        return {"x": int(position[0]), "z": int(position[1])}

    def _record_frame(self, *, action: int | None, score_delta: float) -> None:
        if not self.record_replay:
            return
        state = self.render_state()
        state["action"] = action
        state["score_delta"] = score_delta
        state["legal_action"] = (
            [1] * 8 + [int(self.hero.flash_remaining == 0)] * 8 if self.hero else []
        )
        self._replay_frames.append(state)

    def _require_reset(self) -> None:
        if self.grid is None or self.hero is None:
            raise RuntimeError("environment is not initialized; call reset() first")
