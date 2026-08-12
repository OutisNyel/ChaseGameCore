"""Command-line entry points for local, Docker, and WSL use."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from random import Random
from typing import Sequence

from .config import EnvConfig
from .env import ChaseGameCore
from .remote import make_server


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chase-gamecore",
        description="Independent cross-platform chase research simulator",
    )
    parser.add_argument("--map-dir", help="optional directory with map_XX_coarse.npy files")
    subparsers = parser.add_subparsers(dest="command", required=True)

    serve = subparsers.add_parser("serve", help="serve the documented JSON/HTTP API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    serve.add_argument("--seed", type=int, default=0)

    smoke = subparsers.add_parser("smoke", help="run a deterministic random-policy episode")
    smoke.add_argument("--steps", type=int, default=32)
    smoke.add_argument("--seed", type=int, default=0)
    smoke.add_argument("--map", type=int, default=1)
    smoke.add_argument("--replay", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = EnvConfig(seed=args.seed)
    if args.command == "serve":
        server = make_server(args.host, args.port, config=config, map_dir=args.map_dir)
        print(f"ChaseGameCore listening on http://{args.host}:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0

    if args.command == "smoke":
        config = EnvConfig(maps=(args.map,), seed=args.seed, max_step=max(1, args.steps))
        env = ChaseGameCore(config, map_dir=args.map_dir)
        observation = env.reset()
        rng = Random(args.seed)
        while not observation["terminated"] and not observation["truncated"]:
            legal = observation["observation"]["legal_action"]
            action = rng.choice([index for index, allowed in enumerate(legal) if allowed])
            _, observation = env.step(action)
        state = env.render_state()
        print(json.dumps(state, ensure_ascii=False, indent=2))
        if args.replay:
            env.export_replay(args.replay)
            print(f"replay: {args.replay}")
        return 0

    raise AssertionError(f"unhandled command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
