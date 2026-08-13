# Monster pursuit approximation

## Finding

The default profile is `official-astar-v1`, an independent approximation of
the monster behavior shipped in the locally installed Gorge Chase GameCore
14.0.1 and 15.0.1 images. Their pursuit script and Rust map-runtime files are
byte-identical. The official implementation is not BFS.

The observed call chain is:

1. the Python environment wrapper creates the Gorge Chase runtime;
2. the gameplay layer replans after every player action;
3. the gameplay layer asks the map runtime for a path to the player's current
   grid cell;
4. the map runtime performs four-neighbor A* search.

Three independent checks support that conclusion:

- the gameplay state machine identifies its path request and failure fallback
  as A* pursuit;
- a read-only runtime probe reports `allow_diagonal=false` and
  `max_nodes=10000` for the pathfinder;
- static inspection of the Rust pathfinder shows a Manhattan heuristic and a
  binary min-heap ordered by `f = g + h`, rather than a FIFO BFS frontier.

The old host-side archive remains useful for topology validation: 363 of 400
adjacent visible monster samples changed by exactly one cardinal grid unit.
That observation agrees with the four-neighbor runtime configuration, but by
itself could not distinguish BFS from A*.

## Pursuit state machine

`official-astar-v1` reproduces the following externally relevant behavior
with original Python code:

- replan toward the player's current cell after every player action;
- use cardinal, non-diagonal shortest paths with a 10,000-node search cap;
- move one primitive cell for each unit of the monster's current speed;
- for each primitive move, compare all unoccupied cardinal neighbors by
  remaining shortest-path cost;
- add a small penalty for immediately returning to the previous cell and a
  smaller penalty for repeating the previous movement axis;
- randomly choose among candidates whose final scores are equal;
- prevent two monsters from entering the same grid cell;
- if A* cannot produce a path, make one greedy eight-direction step using
  Chebyshev distance, while respecting the diagonal corner rule;
- move existing monsters before spawning the delayed second monster; apply
  the configured speed boost after movement, so the higher speed affects the
  next turn.

The second monster therefore does not move on its spawn turn. Its requested
spawn point is the player's position ten steps earlier, with relocation only
when another monster already occupies the cell.

## Profiles

- `official-astar-v1` (default): the behavior above.
- `observed-cardinal-v1`: the previous deterministic four-neighbor BFS
  approximation, retained for reproducibility and ablation studies.
- `legacy-diagonal-v1`: the original deterministic eight-neighbor BFS
  research baseline.

## Confidence boundary

High confidence for the locally installed 14.0.1 and 15.0.1 images: A* rather
than BFS, four-neighbor topology, per-action replanning, per-speed primitive
movement, candidate penalties, randomized
equal-score selection, occupancy handling, fallback shape, spawn/movement
order, and speed-boost timing.

Approximate rather than identical: Python and Lua/Rust random-number streams,
the exact heap tie order, weighted cells not represented by `GridMap`, entity
iteration order, and engine-level floating-point/collision details. This
repository contains no vendor source or binary and does not promise
frame-for-frame identity.
