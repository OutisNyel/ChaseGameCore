# Implementation sources and provenance

This file records the clean-room inputs used for the v0.1 implementation.

## Public behavioral specification

- Tencent Arena, "峡谷追猎 / 项目简介", version 15.0.1:
  `https://tencentarena.com/docs/p-competition-gorge_chase/15.0.1/guidebook/dev-guide/intro/`
- Tencent Arena, "环境详述", version 15.0.1:
  `https://tencentarena.com/docs/p-competition-gorge_chase/15.0.1/guidebook/dev-guide/env/`
- Tencent Arena, "数据协议", version 15.0.1:
  `https://tencentarena.com/docs/p-competition-gorge_chase/15.0.1/guidebook/dev-guide/protocol/`

The local snapshots reviewed in August 2026 identify those same source URLs.
They describe the map dimensions, public configuration, visible data fields,
actions, score, buff, flash, spawn, and terminal rules.

## User-controlled interoperability input

The user's `Root-Chase` Apache-2.0 repository was used only for its observable
algorithm-side contract was used to check that the independent environment's
`reset` and `step` values can be consumed. Its manifest explicitly labels
`common_python`, `kaiwudrl`, and `tools` as closed-source subprojects; none of
those sources are included or reimplemented here.

## Authorized local interoperability research

The user-provided local Docker images
`kaiwu-pub.tencentcloudcr.com/project/gorge_chase/edu/gamecore_x86:14.0.1`
and `:15.0.1` were inspected read-only in August 2026 to answer the narrow
interoperability question of how monsters pursue the player. The relevant
gameplay script and Rust map-runtime hashes match across both tags. No image
layer, source file, map, asset, or binary is copied into this repository.

The resulting behavioral facts are recorded in `MONSTER_PURSUIT.md`. They were
cross-checked through the gameplay call structure, runtime configuration
queries, controlled pathfinder probes, and static inspection of the local Rust
extension. The repository implements those facts independently in Python.

## Independent choices

All simulator code, generated maps, HTTP framing, replay schema, packaging,
and tests in this repository are newly written for ChaseGameCore. Optional
external `.npy` maps are loaded only when a user points to them and are never
copied into this repository. The pursuit implementation expresses only the
behavioral findings above and does not translate or reproduce vendor code.
