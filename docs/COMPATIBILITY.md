# Compatibility profile

The `independent-research-v1` profile targets the documented, host-visible
research contract:

| Surface | Implemented behavior |
|---|---|
| Map | 128×128, 0 wall / 1 road |
| Observation | 21×21 local map, hero, monsters, visible organs, env info |
| Actions | 0–7 move; 8–15 directional flash |
| Movement | 8-neighbor, diagonal corner rule, obstacle stopping |
| Flash | cardinal 10, diagonal 8, farthest passable landing, path collection |
| Score | 1.5 per completed step + 100 per treasure |
| Buff | +1 movement speed for 50 steps, configurable respawn |
| Monsters | up to two, delayed second spawn, configurable speed-up, cardinal shortest-path pursuit by default |
| Terminal | Chebyshev hero/monster distance ≤1 |
| Truncation | configured maximum step reached |

The simulator adds optional `flash_cooldown`, `buff_remaining_time`,
`is_in_view`, `legal_action`, and replay/event fields already tolerated by the
observed host-side consumer.

Not implemented as compatibility promises:

- vendor container entrypoints, allocation services, monitoring, shared
  memory, ZMQ message framing, or other private framework behavior;
- official map and spawn-point identity;
- hidden update-order, pursuit tie-break, collision, or randomness details;
- the vendor's internal path-finding algorithm (this project uses BFS);
- visual assets, character identity, evaluation services, or platform scoring.

Those omissions are deliberate. Experiments should record the replay rule
profile and treat cross-environment numeric results as separate domains.
