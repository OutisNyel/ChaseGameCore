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

## Independent choices

All simulator code, generated maps, HTTP framing, replay schema, deterministic
tie-breaking, fallback behavior, packaging, and tests in this repository are
newly written for ChaseGameCore. Optional external `.npy` maps are loaded only
when a user points to them and are never copied into this repository.

No vendor container or binary was inspected beyond identifying its image name
and tag. It was not executed for behavioral probing, mounted, exported,
decompiled, disassembled, traced, or used as a source of implementation code.
