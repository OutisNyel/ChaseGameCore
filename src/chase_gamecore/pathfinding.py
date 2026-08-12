"""Deterministic grid path finding shared by movement and monster rules."""

from __future__ import annotations

from collections import deque
from typing import Iterable

from .maps import GridMap, Position


# x grows east/right; z grows south/down. The order is the documented action
# order and therefore also the deterministic tie-break order.
DIRECTIONS: tuple[Position, ...] = (
    (1, 0),
    (1, -1),
    (0, -1),
    (-1, -1),
    (-1, 0),
    (-1, 1),
    (0, 1),
    (1, 1),
)

# The order follows the corresponding public action ids (east, north, west,
# south). It is an original tie-break; observations support the topology but
# do not reveal the vendor's equal-cost choice.
CARDINAL_DIRECTIONS: tuple[Position, ...] = (
    (1, 0),
    (0, -1),
    (-1, 0),
    (0, 1),
)


def can_step(grid: GridMap, source: Position, direction: Position) -> bool:
    dx, dz = direction
    target = source[0] + dx, source[1] + dz
    if not grid.is_passable(target):
        return False
    if dx and dz:
        # A diagonal is allowed when at least one adjacent cardinal edge is
        # open, matching the published movement rule.
        horizontal = source[0] + dx, source[1]
        vertical = source[0], source[1] + dz
        return grid.is_passable(horizontal) or grid.is_passable(vertical)
    return True


def neighbors(
    grid: GridMap,
    source: Position,
    directions: Iterable[Position] = DIRECTIONS,
) -> Iterable[Position]:
    for direction in directions:
        if can_step(grid, source, direction):
            yield source[0] + direction[0], source[1] + direction[1]


def shortest_next_step(grid: GridMap, start: Position, goal: Position) -> Position:
    if start == goal:
        return start

    # Search backwards from the hero. Selecting the first minimal neighbor in
    # action order gives stable behavior without storing full predecessor maps.
    distance: dict[Position, int] = {goal: 0}
    queue: deque[Position] = deque([goal])
    while queue:
        current = queue.popleft()
        if current == start:
            break
        for neighbor in neighbors(grid, current):
            if neighbor not in distance:
                distance[neighbor] = distance[current] + 1
                queue.append(neighbor)

    reachable = [neighbor for neighbor in neighbors(grid, start) if neighbor in distance]
    if reachable:
        return min(reachable, key=lambda position: distance[position])

    # This normally occurs only with custom disconnected maps.
    candidates = list(neighbors(grid, start))
    if not candidates:
        return start
    return min(
        candidates,
        key=lambda position: (
            max(abs(position[0] - goal[0]), abs(position[1] - goal[1])),
            abs(position[0] - goal[0]) + abs(position[1] - goal[1]),
        ),
    )


def distance_field(
    grid: GridMap,
    goal: Position,
    *,
    stop_at: Iterable[Position] = (),
    directions: Iterable[Position] = DIRECTIONS,
) -> list[list[int]]:
    """Return shortest distances to ``goal`` for the selected movement graph."""

    directions = tuple(directions)
    distance = [[-1] * grid.width for _ in range(grid.height)]
    if not grid.is_passable(goal):
        return distance
    distance[goal[1]][goal[0]] = 0
    targets = set(stop_at)
    limited_search = bool(targets)
    remaining = targets - {goal}
    if limited_search and not remaining:
        return distance
    queue: deque[Position] = deque([goal])
    while queue:
        current = queue.popleft()
        next_distance = distance[current[1]][current[0]] + 1
        for neighbor in neighbors(grid, current, directions):
            if distance[neighbor[1]][neighbor[0]] == -1:
                distance[neighbor[1]][neighbor[0]] = next_distance
                remaining.discard(neighbor)
                if limited_search and not remaining:
                    return distance
                queue.append(neighbor)
    return distance


def next_step_from_field(
    grid: GridMap,
    start: Position,
    goal: Position,
    distance: list[list[int]],
    *,
    directions: Iterable[Position] = DIRECTIONS,
    prefer_goal_proximity: bool = False,
) -> Position:
    directions = tuple(directions)
    candidates = list(neighbors(grid, start, directions))
    reachable = [position for position in candidates if distance[position[1]][position[0]] >= 0]
    if reachable:
        return min(
            reachable,
            key=lambda position: (
                distance[position[1]][position[0]],
                (
                    (position[0] - goal[0]) ** 2 + (position[1] - goal[1]) ** 2
                    if prefer_goal_proximity
                    else 0
                ),
            ),
        )
    if not candidates:
        return start
    return min(
        candidates,
        key=lambda position: (
            max(abs(position[0] - goal[0]), abs(position[1] - goal[1])),
            abs(position[0] - goal[0]) + abs(position[1] - goal[1]),
        ),
    )
