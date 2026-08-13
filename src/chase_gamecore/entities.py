"""Internal mutable episode entities."""

from __future__ import annotations

from dataclasses import dataclass

from .maps import Position


@dataclass(slots=True)
class Hero:
    position: Position
    flash_remaining: int = 0
    buff_remaining: int = 0
    flash_count: int = 0
    treasures_collected: int = 0
    buffs_collected: int = 0


@dataclass(slots=True)
class Monster:
    monster_id: int
    position: Position
    start_position: Position
    spawned_step: int
    speed: int = 1
    previous_position: Position | None = None
    last_move_axis: str | None = None


@dataclass(slots=True)
class Organ:
    config_id: int
    sub_type: int  # 1=treasure, 2=buff
    position: Position
    active: bool = True
    respawn_step: int | None = None
