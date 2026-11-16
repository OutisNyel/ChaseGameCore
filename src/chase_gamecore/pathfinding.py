"""Deterministic grid path finding shared by movement and monster rules."""

from __future__ import annotations

from collections import deque
from heapq import heappop, heappush
from itertools import count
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

# The official pursuit layer enumerates equal-cost cardinal candidates in this
# order. Its RNG stream is not reproduced, but retaining the order makes seeded
# experiments within this implementation stable.
OFFICIAL_CARDINAL_DIRECTIONS: tuple[Position, ...] = (
    (1, 0),
    (-1, 0),
    (0, 1),
    (0, -1),
)

OFFICIAL_FALLBACK_DIRECTIONS: tuple[Position, ...] = (
    *OFFICIAL_CARDINAL_DIRECTIONS,
    (1, 1),
    (1, -1),
    (-1, 1),
    (-1, -1),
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


def adjacency(
    grid: GridMap,
    directions: Iterable[Position] = DIRECTIONS,
) -> tuple[tuple[int, ...], ...]:
    """Return cached flat-index neighbor lists for ``directions``.

    Cell ``(x, z)`` has index ``z * grid.width + x``. Each list preserves the
    order of ``directions`` and applies the same rule as :func:`can_step`, so
    searches built on it visit cells in exactly the order :func:`neighbors`
    would. Maps are immutable, so the table is computed once per map.
    """

    directions = tuple(directions)
    cache = grid._derived
    key = ("adjacency", directions)
    table = cache.get(key)
    if table is None:
        width, height = grid.width, grid.height
        table = tuple(
            tuple(
                (z + dz) * width + x + dx
                for dx, dz in directions
                if can_step(grid, (x, z), (dx, dz))
            )
            if row[x] == 1
            else ()
            for z, row in enumerate(grid.cells)
            for x in range(width)
        )
        # A concurrent duplicate computation is harmless: both are identical.
        cache[key] = table
    return table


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

    width, height = grid.width, grid.height
    flat = [-1] * (width * height)

    def rows() -> list[list[int]]:
        return [flat[offset : offset + width] for offset in range(0, width * height, width)]

    if not grid.is_passable(goal):
        return rows()
    table = adjacency(grid, directions)
    start = goal[1] * width + goal[0]
    flat[start] = 0
    queue = [start]
    append = queue.append

    targets = set(stop_at)
    if not targets:
        # Hot path: full-map field, one list lookup per edge.
        for current in queue:
            next_distance = flat[current] + 1
            for neighbor in table[current]:
                if flat[neighbor] < 0:
                    flat[neighbor] = next_distance
                    append(neighbor)
        return rows()

    remaining = targets - {goal}
    if not remaining:
        return rows()
    # Targets outside the map can never be reached; they force a full search.
    pending = {
        z * width + x if 0 <= x < width and 0 <= z < height else -1
        for x, z in remaining
    }
    for current in queue:
        next_distance = flat[current] + 1
        for neighbor in table[current]:
            if flat[neighbor] < 0:
                flat[neighbor] = next_distance
                pending.discard(neighbor)
                if not pending:
                    return rows()
                append(neighbor)
    return rows()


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


def astar_path(
    grid: GridMap,
    start: Position,
    goal: Position,
    *,
    directions: Iterable[Position] = OFFICIAL_CARDINAL_DIRECTIONS,
    max_nodes: int = 10_000,
) -> list[Position] | None:
    """Return a shortest grid path using an independently written A* search.

    The installed official 14.0.1/15.0.1 runtimes report a four-neighbor,
    10,000-node A* configuration. ``GridMap`` has uniform movement costs, so
    Manhattan distance is an admissible and consistent heuristic here.
    """

    directions = tuple(directions)
    if max_nodes < 1:
        raise ValueError("max_nodes must be positive")
    if not grid.is_passable(start) or not grid.is_passable(goal):
        return None
    if start == goal:
        return [start]

    width = grid.width
    table = adjacency(grid, directions)
    goal_x, goal_z = goal
    start_index = start[1] * width + start[0]
    goal_index = goal_z * width + goal_x
    unreached = max_nodes + width * grid.height

    sequence = count()
    start_h = abs(start[0] - goal_x) + abs(start[1] - goal_z)
    # Entries are ordered by (f, h, g, insertion order); the unique insertion
    # counter means the cell index itself never takes part in comparisons.
    frontier: list[tuple[int, int, int, int, int]] = [
        (start_h, start_h, 0, next(sequence), start_index)
    ]
    best_cost: dict[int, int] = {start_index: 0}
    predecessor: dict[int, int] = {}
    expanded = 0

    while frontier and expanded < max_nodes:
        _, _, cost, _, current = heappop(frontier)
        if cost != best_cost.get(current):
            continue
        expanded += 1
        if current == goal_index:
            indices = [current]
            while current != start_index:
                current = predecessor[current]
                indices.append(current)
            indices.reverse()
            return [(index % width, index // width) for index in indices]

        next_cost = cost + 1
        for neighbor in table[current]:
            if next_cost >= best_cost.get(neighbor, unreached):
                continue
            best_cost[neighbor] = next_cost
            predecessor[neighbor] = current
            remaining = abs(neighbor % width - goal_x) + abs(neighbor // width - goal_z)
            heappush(
                frontier,
                (next_cost + remaining, remaining, next_cost, next(sequence), neighbor),
            )

    return None
