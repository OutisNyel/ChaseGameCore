"""Validated environment configuration.

The public fields mirror the documented training ``env_conf`` names. Extra
research-only values live on this class instead of being hidden constants so
experiments can record the complete ruleset.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from numbers import Integral, Real
from typing import Any, Mapping


class ConfigError(ValueError):
    """Raised when an environment configuration is invalid."""


@dataclass(frozen=True, slots=True)
class EnvConfig:
    maps: tuple[int, ...] = tuple(range(1, 11))
    map_random: bool = False
    treasure_count: int = 10
    buff_count: int = 2
    buff_cooldown: int = 200
    talent_cooldown: int = 100
    monster_interval: int = 300
    monster_speedup: int = 500
    max_step: int = 1000

    # Explicit research-profile rules. These defaults follow the published
    # 15.0.1 behavior description, not any private implementation.
    seed: int = 0
    map_size: int = 128
    vision_radius: int = 10
    buff_duration: int = 50
    buff_extra_speed: int = 1
    flash_cardinal_distance: int = 10
    flash_diagonal_distance: int = 8
    catch_radius: int = 1
    step_score: float = 1.5
    treasure_score: float = 100.0
    monster_pursuit: str = "official-astar-v1"

    @classmethod
    def from_user_config(
        cls,
        value: Mapping[str, Any] | None,
        *,
        base: "EnvConfig | None" = None,
    ) -> "EnvConfig":
        """Parse either ``{"env_conf": ...}`` or a flat mapping.

        The documented key is named ``map`` while the Python attribute is
        ``maps`` to avoid shadowing the built-in function.
        """

        current = base or cls()
        if value is None:
            return current.validate()
        if not isinstance(value, Mapping):
            raise ConfigError("usr_conf must be a mapping or None")

        raw = value.get("env_conf", value)
        if not isinstance(raw, Mapping):
            raise ConfigError("usr_conf.env_conf must be a mapping")

        valid_names = {item.name for item in fields(cls)}
        updates: dict[str, Any] = {}
        for key, item in raw.items():
            name = "maps" if key == "map" else str(key)
            if name not in valid_names:
                # The official wrapper may add unrelated keys. Ignoring them
                # keeps this adapter forwards compatible.
                continue
            updates[name] = item

        if "maps" in updates:
            maps = updates["maps"]
            if isinstance(maps, bool):
                raise ConfigError("env_conf.map must contain integer map ids")
            if isinstance(maps, Integral):
                maps = (maps,)
            if not isinstance(maps, (list, tuple)):
                raise ConfigError("env_conf.map must be an int array")
            if any(isinstance(map_id, bool) or not isinstance(map_id, Integral) for map_id in maps):
                raise ConfigError("env_conf.map must contain integer map ids")
            updates["maps"] = tuple(int(map_id) for map_id in maps)

        for name in (
            "treasure_count",
            "buff_count",
            "buff_cooldown",
            "talent_cooldown",
            "monster_interval",
            "monster_speedup",
            "max_step",
            "seed",
            "map_size",
            "vision_radius",
            "buff_duration",
            "buff_extra_speed",
            "flash_cardinal_distance",
            "flash_diagonal_distance",
            "catch_radius",
        ):
            if name in updates:
                if isinstance(updates[name], bool) or not isinstance(updates[name], Integral):
                    raise ConfigError(f"{name} must be an integer")
                updates[name] = int(updates[name])
        for name in ("step_score", "treasure_score"):
            if name in updates:
                if isinstance(updates[name], bool) or not isinstance(updates[name], Real):
                    raise ConfigError(f"{name} must be numeric")
                updates[name] = float(updates[name])
        if "map_random" in updates:
            if not isinstance(updates["map_random"], bool):
                raise ConfigError("map_random must be a boolean")
        if "monster_pursuit" in updates:
            if not isinstance(updates["monster_pursuit"], str):
                raise ConfigError("monster_pursuit must be a string")

        return replace(current, **updates).validate()

    def validate(self) -> "EnvConfig":
        if not self.maps:
            raise ConfigError("env_conf.map must contain at least one map id")
        if any(map_id < 1 for map_id in self.maps):
            raise ConfigError("map ids must be positive integers")
        self._range("treasure_count", self.treasure_count, 0, 10)
        self._range("buff_count", self.buff_count, 0, 2)
        self._range("buff_cooldown", self.buff_cooldown, 1, 500)
        self._range("talent_cooldown", self.talent_cooldown, 50, 2000)
        if self.monster_interval != -1:
            self._range("monster_interval", self.monster_interval, 11, 2000)
        if self.monster_speedup != -1:
            self._range("monster_speedup", self.monster_speedup, 1, 2000)
        self._range("max_step", self.max_step, 1, 2000)
        if self.map_size != 128:
            raise ConfigError("the compatibility profile requires map_size=128")
        if self.vision_radius < 1:
            raise ConfigError("vision_radius must be positive")
        if self.buff_duration < 1 or self.buff_extra_speed < 0:
            raise ConfigError("buff duration/speed values are invalid")
        if self.flash_cardinal_distance < 1 or self.flash_diagonal_distance < 1:
            raise ConfigError("flash distances must be positive")
        if self.catch_radius < 0:
            raise ConfigError("catch_radius cannot be negative")
        if self.step_score < 0 or self.treasure_score < 0:
            raise ConfigError("score coefficients cannot be negative")
        if self.monster_pursuit not in (
            "official-astar-v1",
            "observed-cardinal-v1",
            "legacy-diagonal-v1",
        ):
            raise ConfigError(
                "monster_pursuit must be 'official-astar-v1', "
                "'observed-cardinal-v1', or 'legacy-diagonal-v1'"
            )
        return self

    @staticmethod
    def _range(name: str, value: int, minimum: int, maximum: int) -> None:
        if not minimum <= value <= maximum:
            raise ConfigError(f"{name} must be in [{minimum}, {maximum}], got {value}")

    def as_env_conf(self) -> dict[str, Any]:
        return {
            "map": list(self.maps),
            "map_random": self.map_random,
            "treasure_count": self.treasure_count,
            "buff_count": self.buff_count,
            "buff_cooldown": self.buff_cooldown,
            "talent_cooldown": self.talent_cooldown,
            "monster_interval": self.monster_interval,
            "monster_speedup": self.monster_speedup,
            "monster_pursuit": self.monster_pursuit,
            "max_step": self.max_step,
        }

    def as_rule_profile(self) -> dict[str, Any]:
        """Serialize every value that can influence an episode."""

        profile = {item.name: getattr(self, item.name) for item in fields(self)}
        profile["maps"] = list(self.maps)
        return profile
