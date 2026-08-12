# Monster pursuit approximation

## Finding

The default profile is `observed-cardinal-v1`: for every unit of monster speed,
the monster takes one cardinal step on a shortest path to the hero. BFS is this
project's implementation choice, not a claim about the vendor binary.

The change is based on an existing host-side observation archive in the user's
`GorgeChase` repository. Of 400 adjacent archive entries where both monster
positions were visible, 363 changed by exactly one cardinal grid unit. The
archive does not mark every episode boundary or guarantee that every adjacent
entry is a consecutive frame. Five apparent diagonal changes occurred inside a
dataset that also contains omitted frames and cross-episode jumps, so they are
insufficient to justify diagonal movement as the default. The remaining 32
large jumps are not treated as movement transitions.

## Profiles

- `observed-cardinal-v1` (default): four-neighbor BFS, east/north/west/south
  final fallback order, one primitive step per speed unit. Equal BFS-distance
  candidates prefer the smaller squared Euclidean distance to the current hero
  position, reproducing the observed horizontal/vertical alternation on open
  diagonal approaches.
- `legacy-diagonal-v1`: former eight-neighbor BFS behavior retained for
  reproducibility and ablation studies.

## Confidence boundary

Moderate confidence: entries consistent with ordinary speed-1 movement are
predominantly cardinal in the available observations.

Not established: BFS versus A*, navigation fields or lookup tables; equal-cost
tie-break; target update timing; rare diagonal-looking samples; collision and
multi-monster interaction details. Replays should record `monster_pursuit` so
results from different profiles are not mixed.
