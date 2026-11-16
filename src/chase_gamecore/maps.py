"""Map loading and deterministic fallback-map generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from random import Random
from threading import Lock
from typing import Iterable, Mapping


Position = tuple[int, int]  # (x, z)


@dataclass(frozen=True, slots=True)
class GridMap:
    map_id: int
    cells: tuple[tuple[int, ...], ...]
    source: str = "generated"
    # Derived, lazily filled lookup tables (for example per-direction-set
    # adjacency lists). They never affect equality, hashing, or repr.
    _derived: dict = field(default_factory=dict, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self.cells or any(len(row) != len(self.cells[0]) for row in self.cells):
            raise ValueError("map cells must form a non-empty rectangle")
        if len(self.cells) != 128 or len(self.cells[0]) != 128:
            raise ValueError("the compatibility profile requires a 128x128 map")
        if any(cell not in (0, 1) for row in self.cells for cell in row):
            raise ValueError("map cells must contain only 0 (wall) or 1 (road)")
        if not any(cell == 1 for row in self.cells for cell in row):
            raise ValueError("map must contain at least one passable cell")

    @property
    def width(self) -> int:
        return len(self.cells[0])

    @property
    def height(self) -> int:
        return len(self.cells)

    def is_passable(self, position: Position) -> bool:
        x, z = position
        return 0 <= x < self.width and 0 <= z < self.height and self.cells[z][x] == 1

    def passable_positions(self) -> tuple[Position, ...]:
        positions = self._derived.get("passable_positions")
        if positions is None:
            positions = tuple(
                (x, z)
                for z, row in enumerate(self.cells)
                for x, value in enumerate(row)
                if value == 1
            )
            self._derived["passable_positions"] = positions
        return positions

    def local_view(self, center: Position, radius: int) -> list[list[int]]:
        cx, cz = center
        size = radius * 2 + 1
        width, height = self.width, self.height
        left = cx - radius
        right = left + size
        # Columns outside the map are padded with walls, like missing rows.
        pad_left = [0] * min(size, max(0, -left))
        pad_right = [0] * min(size, max(0, right - width))
        low, high = max(0, left), max(0, min(width, right))
        view: list[list[int]] = []
        for z in range(cz - radius, cz - radius + size):
            if 0 <= z < height:
                view.append([*pad_left, *self.cells[z][low:high], *pad_right])
            else:
                view.append([0] * size)
        return view

    @classmethod
    def from_ascii(cls, map_id: int, text: str, *, source: str = "ascii") -> "GridMap":
        rows = [line.strip() for line in text.splitlines() if line.strip()]
        cells = tuple(tuple(1 if char in ".1 " else 0 for char in row) for row in rows)
        return cls(map_id=map_id, cells=cells, source=source)


class MapCatalog:
    """Resolve maps from explicit files or generate an original fallback map.

    Supported user files are ``map_XX_coarse.npy`` and full-resolution
    ``map_XX.txt`` ASCII grids. NumPy is imported only when an ``.npy`` map is
    actually requested. Preview files are deliberately ignored because they
    may be downsampled and are not simulation maps.
    """

    def __init__(
        self,
        map_dir: str | Path | None = None,
        *,
        maps: Mapping[int, GridMap] | None = None,
    ) -> None:
        self.map_dir = Path(map_dir).expanduser().resolve() if map_dir else None
        self._cache: dict[int, GridMap] = dict(maps or {})
        self._lock = Lock()

    def get(self, map_id: int) -> GridMap:
        with self._lock:
            if map_id not in self._cache:
                self._cache[map_id] = self._load(map_id)
            return self._cache[map_id]

    def _load(self, map_id: int) -> GridMap:
        if self.map_dir is not None:
            npy_path = self.map_dir / f"map_{map_id:02d}_coarse.npy"
            if npy_path.is_file():
                return self._load_npy(map_id, npy_path)
            ascii_path = self.map_dir / f"map_{map_id:02d}.txt"
            if ascii_path.is_file():
                return GridMap.from_ascii(
                    map_id,
                    ascii_path.read_text(encoding="utf-8"),
                    source=f"external:{ascii_path.name}",
                )
        return self._generate(map_id)

    @staticmethod
    def _load_npy(map_id: int, path: Path) -> GridMap:
        try:
            import numpy as np
        except ImportError as error:  # pragma: no cover - depends on optional package
            raise RuntimeError("loading .npy maps requires NumPy") from error
        array = np.load(path, allow_pickle=False)
        if array.shape != (128, 128):
            raise ValueError(f"expected a 128x128 map in {path}, got {array.shape}")
        cells = tuple(tuple(1 if int(value) else 0 for value in row) for row in array)
        return GridMap(map_id=map_id, cells=cells, source=f"external:{path.name}")

    @staticmethod
    def _generate(map_id: int) -> GridMap:
        """Create a connected maze-like road network without third-party data."""

        size = 128
        cells = [[0] * size for _ in range(size)]

        # A lattice of five-cell-wide roads is connected by construction.
        for z in range(8, size - 8):
            for x in range(8, size - 8):
                if x % 16 in range(0, 5) or z % 16 in range(0, 5):
                    cells[z][x] = 1

        # Add deterministic rooms and shortcuts so map IDs differ while every
        # generated map remains suitable for path-finding research.
        rng = Random(0xC0FFEE + map_id * 104_729)
        for _ in range(20):
            width = rng.randint(4, 11)
            height = rng.randint(4, 11)
            left = rng.randint(9, size - width - 10)
            top = rng.randint(9, size - height - 10)
            for z in range(top, top + height):
                for x in range(left, left + width):
                    cells[z][x] = 1
            # Join the room to the closest vertical lattice road so generated
            # spawn cells cannot end up in isolated components.
            connector_z = top + height // 2
            connector_x = min(
                range(8, size - 8),
                key=lambda x: (0 if x % 16 in range(0, 5) else 1, abs(x - left)),
            )
            start, end = sorted((connector_x, left))
            for x in range(start, end + 1):
                cells[connector_z][x] = 1

        return GridMap(
            map_id=map_id,
            cells=tuple(tuple(row) for row in cells),
            source=f"generated:{map_id}",
        )


def nearest_passable(
    grid: GridMap,
    target: Position,
    *,
    excluded: Iterable[Position] = (),
) -> Position:
    excluded_set = set(excluded)
    candidates = (position for position in grid.passable_positions() if position not in excluded_set)
    try:
        return min(
            candidates,
            key=lambda position: (
                max(abs(position[0] - target[0]), abs(position[1] - target[1])),
                abs(position[0] - target[0]) + abs(position[1] - target[1]),
                position[1],
                position[0],
            ),
        )
    except ValueError as error:
        raise RuntimeError("map has no available passable position") from error
