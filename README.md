# ChaseGameCore

ChaseGameCore 是一个在洁净室式边界下独立编写、跨平台、可复现的追逐类网格研究环境。它让
`Root-Chase` 一类智能体在不依赖原始 GameCore、私有训练框架或厂商镜像的情况下，
继续进行环境交互、特征工程、训练链路调试和回放研究。

它不是官方 GameCore，也不声称与任何私有二进制逐帧等价。目前已经支持：

- 128×128 栅格地图和以英雄为中心的 21×21 局部观测；
- 16 个动作：8 方向移动，以及直线 10 格/斜向 8 格闪现；
- 闪现冷却、50 步加速 buff、buff 刷新、宝箱和公开计分规则；
- 第一只怪物即时生成、第二只怪物延时生成、怪物加速和可配置最短路追击；
- `reset(usr_conf)` / `step(action)` 兼容形状、确定性种子和回放导出；
- 零必选第三方依赖的 Python API 与 JSON/HTTP 服务；
- Windows、Linux、macOS、WSL 和 Docker。

## 快速开始

要求 Python 3.11 或更高版本。直接从源码运行，不需要先安装：

```powershell
$env:PYTHONPATH = "$PWD/src"
python -m chase_gamecore smoke --steps 32 --seed 7
```

也可以安装为可编辑包：

```powershell
python -m pip install -e .
chase-gamecore smoke --steps 32 --seed 7 --replay replays/smoke.json
```

需要加载 `.npy` 地图时安装可选依赖：

```powershell
python -m pip install -e ".[maps]"
```

Python 环境接口：

```python
from chase_gamecore import ChaseGameCore

env = ChaseGameCore(map_dir="/path/to/your/maps")
obs = env.reset({
    "env_conf": {
        "map": [1],
        "map_random": False,
        "treasure_count": 10,
        "buff_count": 2,
        "buff_cooldown": 200,
        "talent_cooldown": 100,
        "monster_interval": 300,
        "monster_speedup": 500,
        "monster_pursuit": "observed-cardinal-v1",
        "max_step": 1000,
    }
})

while not (obs["terminated"] or obs["truncated"]):
    env_reward, obs = env.step(0)

env.export_replay("replays/episode.json")
```

`observed-cardinal-v1` 是默认的官方行为近似：怪物每个速度单位只走一个
四邻接基元格。旧的八邻接研究基线可通过
`monster_pursuit = "legacy-diagonal-v1"` 保留用于消融对照。实机样本支持移动
拓扑，但不能证明原实现内部使用 BFS；本项目用 BFS 实现同类最短路能力。
研究依据、统计口径与已知不确定项见
[`docs/MONSTER_PURSUIT.md`](docs/MONSTER_PURSUIT.md)。

`map_dir` 是可选项。缺省时使用本项目原创的程序化地图；指定目录后，会只读加载
`map_01_coarse.npy` 形式的 128×128、0/1 地图。加载 `.npy` 时才需要 NumPy。
项目不复制或分发外部地图。

## HTTP 与 Docker

启动跨进程服务：

```powershell
$env:PYTHONPATH = "$PWD/src"
python -m chase_gamecore serve --host 127.0.0.1 --port 8080
```

客户端保持相同的 `reset/step` 调用方式：

```python
from chase_gamecore.remote import RemoteEnv

env = RemoteEnv("http://127.0.0.1:8080")
obs = env.reset({"env_conf": {"map": [1], "max_step": 1000}})
reward, obs = env.step(0)
env.close()
```

Docker：

```powershell
docker compose up --build
```

若所在网络不能访问 Docker Hub，可以覆盖公开的 Python 3.13 基础镜像：

```powershell
docker build --build-arg PYTHON_IMAGE=ghcr.io/astral-sh/uv:python3.13-bookworm-slim -t chase-gamecore:local .
```

Compose 也支持同一参数：先设置环境变量 `PYTHON_IMAGE`，再执行
`docker compose up --build`。

服务协议见 [docs/PROTOCOL.md](docs/PROTOCOL.md)，实现和合规边界见
[docs/CLEAN_ROOM.md](docs/CLEAN_ROOM.md)。

## 与 Root-Chase 对接

`ChaseGameCore` 本身已经实现现有 `EpisodeRunner` 使用的两项接口：

```text
reset(usr_conf) -> env_obs
step(action: int) -> (env_reward, env_obs)
```

因此在单进程研究 runner 中把原来的环境对象替换为 `ChaseGameCore(...)` 即可。
当前版本不实现 `kaiwudrl/common_python/tools`，也不冒充官方 ZMQ IPC。若旧训练入口
强依赖那些闭源模块，应在 runner 外侧使用项目自己的兼容层，而不是把私有框架复制
进本仓库。

## 验证

测试只依赖 Python 标准库：

```powershell
$env:PYTHONPATH = "$PWD/src"
python -m unittest discover -s tests -v
```

## 许可

本项目采用 MIT License。外部地图、算法仓库和其他输入仍受其各自条款约束。
