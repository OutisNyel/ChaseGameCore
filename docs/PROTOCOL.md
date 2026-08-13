# ChaseGameCore JSON/HTTP protocol v1

The HTTP adapter is an original, intentionally small protocol. All request and
response bodies use UTF-8 JSON and `Content-Type: application/json`.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/healthz` | Readiness check |
| `POST` | `/v1/sessions` | Create and reset an isolated environment |
| `POST` | `/v1/sessions/{id}/reset` | Reset an existing session |
| `POST` | `/v1/sessions/{id}/step` | Apply one integer action |
| `GET` | `/v1/sessions/{id}` | Get compact render state |
| `GET` | `/v1/sessions/{id}/replay` | Get replay document |
| `DELETE` | `/v1/sessions/{id}` | Close the session |

Create/reset body:

```json
{
  "seed": 7,
  "config": {
    "env_conf": {
      "map": [1, 2],
      "map_random": false,
      "treasure_count": 10,
      "buff_count": 2,
      "buff_cooldown": 200,
      "talent_cooldown": 100,
      "monster_interval": 300,
      "monster_speedup": 500,
      "monster_pursuit": "official-astar-v1",
      "max_step": 1000
    }
  }
}
```

Step body:

```json
{"action": 0}
```

Create returns `{ "session_id": "...", "observation": {...} }`. Step returns
`{ "reward": {...}, "observation": {...} }`. The observation exposes both
`legal_act` (booleans) and `legal_action` (0/1 integers) for host compatibility.

HTTP error responses are JSON objects with `error` and `message`. Invalid
requests use 400, unknown sessions use 404, and stepping a completed episode
uses 409.

The v1 server has no authentication or TLS. Bind it to loopback for local
research, or place it behind an authenticated private-network proxy before
using it across machines. Requests for one session are serialized; different
sessions may progress concurrently.

## Replay schema

`chase-gamecore-replay/v1` contains:

- `metadata`: environment id, map provenance, seed, and complete rule profile;
- `map`: width, height, and a 0/1 cell matrix;
- `frames`: hero, monster, organ, action, score, terminal state, and events.

The complete rule profile includes `monster_pursuit`, so official A*, cardinal
BFS, and legacy diagonal BFS experiments cannot be confused in replay analysis.

The schema is intentionally self-contained so a later HTML viewer does not
need access to an external map file.
