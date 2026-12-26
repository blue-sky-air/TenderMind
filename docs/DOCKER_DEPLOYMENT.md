# Docker 部署与运行时说明

本文说明 TenderMind 四个容器的职责、环境变量注入方式、本地 ML 模型（本地增强档）的挂载方式，以及 GPU 直通的宿主配置。日常启动/排障的速查命令也在本页；产品使用见仓库根 [README.md](../README.md)，模块化档位设计见 [architecture/MODULAR_PROFILES_AND_SYNTHETIC_E2E.md](architecture/MODULAR_PROFILES_AND_SYNTHETIC_E2E.md)。

## 1. 容器一览

| 服务 | 镜像/构建 | 端口 | 职责 |
|---|---|---|---|
| `postgres` | `postgres:16-alpine` | `${POSTGRES_PORT:-5432}:5432` | 项目、文档、任务、结果与诊断数据（命名卷 `postgres_data`） |
| `backend` | `./backend`（`tendermind-backend:phase1`） | `8000:8000` | FastAPI API；启动时自动 `alembic upgrade head` |
| `worker` | 同 backend 镜像 | 仅容器网络 `8000/tcp`（不发布） | 单 Worker 轮询任务：解析→提取→检索→匹配→规则；本地 ML 子进程也跑在此容器 |
| `frontend` | `./frontend`（`tendermind-frontend:phase1`） | `3000:3000`（构建时写入 `NEXT_PUBLIC_API_BASE_URL`） | Next.js 界面 |

数据卷与目录：

| 路径 | 用途 |
|---|---|
| `postgres_data`（命名卷） | PostgreSQL 数据；`docker compose down -v` 会清空（慎用） |
| `./data/uploads` → `/app/data/uploads` | 上传文件（backend/worker 共享） |
| `./data/tmp` → `/app/data/tmp`（仅 worker） | 临时解析/MinerU 原始输出等 |
| `${HF_CACHE_DIR:-./data/tmp/hf-cache}` → `/root/.cache/huggingface`（只读） | Hugging Face 模型缓存（本地档模型快照） |
| `${LOCAL_ML_ENV_DIR:-./data/tmp}` → `/opt/ml-env`（只读） | 宿主 ML Python 环境挂载点（见 §3） |

## 2. 启动方式

```bash
# 默认（CPU）：本地隐私档可直接用；本地增强档见 §3；远程质量档见 §4
docker compose up -d --build

# GPU 机器（worker 直通 NVIDIA GPU，见 §5；每次都要带这个 override 文件）
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build

docker compose ps                       # 看状态（应全部 healthy/Up）
docker compose logs -f backend worker frontend
curl http://127.0.0.1:8000/api/v1/health
```

修改根 `.env` 后让 backend/worker 重新读配置（前端 `NEXT_PUBLIC_*` 需重建镜像）：

```bash
docker compose up -d --force-recreate backend worker   # 仅后端配置变更
docker compose build frontend && docker compose up -d frontend
```

停止与清理：`docker compose stop` 停服务保留数据；`docker compose down` 删容器保留卷与上传文件；`docker compose down -v` 清空数据库（不可恢复）。

## 3. 本地增强档在 Docker 里的模型从哪来

本地 Embedding（`Qwen/Qwen3-Embedding-0.6B`）与本地 Reranker（`Qwen/Qwen3-Reranker-0.6B`）通过 Worker 内的本地 ML 子进程加载，子进程需要：

1. 一个装有 `torch`/`transformers` 的 Python 解释器；
2. 模型快照已存在于 Hugging Face 缓存（代码固定 `local_files_only=True`，不会运行时下载）。

backend 镜像本身是轻量 `python:3.12-slim`（无 torch），宿主缓存默认也看不到——这正是早期“本地模型快照不可用”拦截的原因。启用方式（以 conda 环境 `doc-hermes` 为例写进根 `.env`）：

```dotenv
LOCAL_ML_ENV_DIR=/home/blue/anaconda3/envs/doc-hermes
LOCAL_ML_PYTHON=/opt/ml-env/bin/python
HF_CACHE_DIR=/home/blue/.cache/huggingface
```

然后 `docker compose up -d --force-recreate backend worker`。原理：`LOCAL_ML_ENV_DIR` 被挂到容器 `/opt/ml-env`，Worker 用 `LOCAL_ML_PYTHON` 作为子进程解释器；`HF_CACHE_DIR` 被挂到容器内的 `/root/.cache/huggingface`，预检的快照存在性检查与子进程加载用的是同一份缓存。

注意：

- 未设置以上变量时默认挂载 `./data/tmp`（空目录占位），本地增强档会被预检拦截并提示模型快照不可用；点“自动降档运行”会降为 BM25 检索（不影响本地隐私档使用）。
- 模型下载（一次性）：在宿主 ML 环境执行 `python -c "from huggingface_hub import snapshot_download; snapshot_download('Qwen/Qwen3-Reranker-0.6B')"` 等，把快照落到宿主 HF 缓存后再挂载。
- 没配 GPU 时子进程自动走 CPU（吞吐明显更低）；GPU 直通见 §5。

## 4. 远程档的环境注入

`docker-compose.yml` 的 `x-backend-env` 已透传全部远程配置（以根 `.env` 为准）：`LLM_*`、`MINERU_*`，以及 `SILICONFLOW_API_KEY`、`REMOTE_EMBEDDING_*`、`REMOTE_RERANKER_*`。远程质量档在容器内可直接使用，仍受逐文档外发许可闸门约束（四目标独立授权）。本地 LLM 路由同样通过 `LLM_LOCAL_*` 预留（当前未验证，见设计文档 §4.5）。

## 5. GPU 直通（worker）

`docker-compose.gpu.yml` 是只作用于 `worker` 的覆盖文件：为 worker 预留 1 张 NVIDIA GPU 并设置 `NVIDIA_VISIBLE_DEVICES=all`。backend 只做快照存在性检查，不需要 GPU。

宿主一次性配置（`scheduler` 二选一系统包）：

```bash
# Arch Linux
sudo pacman -S nvidia-container-toolkit

# Ubuntu/Debian（官方 apt 源）
distribution=$(. /etc/os-release; echo $ID$VERSION_ID)
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
curl -s -L https://nvidia.github.io/libnvidia-container/$distribution/libnvidia-container.list | \
  sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' | \
  sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
sudo apt-get update && sudo apt-get install -y nvidia-container-toolkit

# 配置 Docker 运行时（生成 CDI 规格）并重启守护进程
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker

# 验证（含 ML 环境挂载）：应输出 cuda True 与 GPU 名称
docker run --rm --gpus all \
  -v /home/blue/anaconda3/envs/<your-ml-env>:/opt/ml-env:ro \
  -v /home/blue/.cache/huggingface:/root/.cache/huggingface:ro \
  tendermind-backend:phase1 \
  /opt/ml-env/bin/python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

已配好 GPU 直通的机器上每次启动都要带 override：`docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d`。只跑普通 `docker compose up -d` 会把 worker 重建为无 GPU 版（自动回落 CPU，不会报错）。反之，在未安装 toolkit 的机器上带 GPU override 启动 worker 会直接失败（`could not select device driver "nvidia"`），此时改用不带 override 的命令即可。

## 6. 排障速查

| 现象 | 先查什么 |
|---|---|
| 启动分析被“配置冲突”拦截，提示本地模型快照不可用 | §3 三个挂载变量是否设置且在当前 shell/compose 文件中生效；`docker compose exec worker ls /root/.cache/huggingface/hub` 看缓存是否挂进来；设置 `HF_CACHE_DIR` 后需 `--force-recreate` |
| worker 用 GPU override 起不来 | 宿主未装/未配置 NVIDIA Container Toolkit（§5）；先用不带 override 的命令恢复 CPU worker |
| 容器内 `torch.cuda.is_available()` 为 False | 是否带了 `-f docker-compose.gpu.yml` 启动；`docker info` 看不到 nvidia runtime 说明 toolkit 未配置或 Docker 未重启 |
| 改了 `.env` 不生效 | backend/worker 需 `--force-recreate`；前端 `NEXT_PUBLIC_*` 需重建镜像 |
| 端口 3000/8000/5432 被占用 | 改 `.env` 中对应端口变量后重建，或先停占用进程 |
| 数据库迁移不一致 | `docker compose exec backend alembic check`；必要时 `alembic upgrade head` |
