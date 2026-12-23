# 检索标注小应用（浏览器盲标台）

> **评测工具，非产品功能**：本应用是 P0 检索评测的独立标注工具（自带 Dockerfile/compose/requirements），不属于 TenderMind 产品前端/后端，生产部署无需包含它。先由 `tools/make_blind_worksheet.py` 生成 `materials_blocks.json` 等冻结块后运行。

P0 检索评测的浏览器标注工具：**无 Node 构建、单进程、SQLite 持久化**。打开链接即可边看说明边点选原文块填写，适合发给同学远程协作。

## 它解决什么

- 不再手填 CSV：点选 0–3 档、方向、原文块，直接保存；
- 左侧要求 + 中间材料原文 + 右侧“怎么标”说明可同时显示；
- 标注员 A / B 使用不同链接，互相看不到对方答案，也看不到检索分数/排名/trace；
- 刷新、换电脑、服务重启后进度不丢失（SQLite）；
- 仲裁者链接可查看 A/B 对比、一键采用一致项、逐份仲裁、确认材料池结论、导出结果；
- 页面上直接内嵌大白话说明、档位例子和常见问题，不需要先读规则文档。

## 快速启动（推荐：本机或局域网）

直接用仓库现有的 Python 环境：

```bash
cd /home/blue/code/TenderMind
/home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/retrieval/annotation_app/server.py --host 0.0.0.0 --port 8090
```

终端会打印类似：

```text
本机地址：http://127.0.0.1:8090
局域网/远程地址：http://192.168.x.x:8090
可用链接：
  标注员 A  http://192.168.x.x:8090/?token=xxxx
  标注员 B  http://192.168.x.x:8090/?token=yyyy
  仲裁者    http://192.168.x.x:8090/?token=zzzz
```

- 把 A 链接发给同学 1，把 B 链接发给同学 2；仲裁者链接（可看两边对比与导出）留给你/负责人。
- 同学和你在同一局域网/WiFi 时直接用“局域网地址”即可；想跨网访问，可把端口映射/反代到有公网地址的机器，或用 cloudflared/ngrok 等隧道（注意不要公开泄露链接）。
- 首次启动自动生成 token 并保存到 SQLite；重启后链接不变。也可以用环境变量固定 token（见下）。

如果本机 Python 没装 FastAPI/uvicorn：

```bash
python -m pip install -r evaluation/retrieval/annotation_app/requirements.txt
python evaluation/retrieval/annotation_app/server.py --host 0.0.0.0 --port 8090
```

> 小应用只读取 `queries.jsonl`、`documents.jsonl` 和 `worksheets/.../materials_blocks.json`（或本地 `data/tmp` 解析缓存），不需要安装 pdfplumber，也不会调用任何模型/外网服务。

## Docker 一键启动

在仓库根目录：

```bash
docker compose -f evaluation/retrieval/annotation_app/docker-compose.yml up -d --build
docker logs -f tendermind-annotation
```

日志里查看 A/B/仲裁者链接。数据保存在仓库的 `data/tmp/annotation_app/annotations.db`（已被 `.gitignore` 忽略）。

可选环境变量：

| 变量 | 作用 |
|---|---|
| `ANNOTATION_PUBLIC_URL` | 终端打印链接使用的外部地址，例如 `http://10.0.0.5:8090` 或反代域名 |
| `ANNOTATION_TOKEN_A` / `_B` / `_REVIEWER` | 固定 token，便于提前生成稳定链接；不设置会自动生成并持久化 |
| `ANNOTATION_PORT` | Compose 映射端口，默认 `8090` |

跨网部署时建议：把 `/data` 挂到持久卷；只把 A/B 链接发给同学，不要把 reviewer 链接和数据库发出去。

## 填写流程

### 标注员 A / B（盲标）

1. 在左侧选一条要求（Q01…Q15），顶部看要求与招标原文出处。
2. 在中间“材料清单”选一份材料，左边是解析好的原文块。
3. 勾选同一页连续的原文块 → 点“引用所选块”。
4. 在右边选 0–3 档：
   - `0 不相关`：选择不相关原因；
   - `1 仅背景` / `2 辅助证据` / `3 关键证据`：选方向、引原文、写备注；
   - 直接能证明“过期/不满足/冲突”的证据也算 `3 关键证据`，方向选“指向不符合”。
5. 点“保存这份材料”。同一材料有多组独立证据时，保存后再点“＋ 再添加一组判断”。
6. 9 份材料全部有保存记录后，题目底部可以确认：
   - 已发现等级 2/3 证据 → “确认存在有效证据”；
   - 全部都没有等级 2/3 证据 → 勾选“已逐份检查”后“确认材料池中无有效证据”。
7. 左侧圆点显示每份材料当前档位；改答案随时点“编辑/删除”。

### 仲裁者

1. 左侧筛选“有分歧”优先处理不一致的材料，或按“待仲裁/已完成”筛选。
2. 每份材料卡片对比 A/B 的判断：
   - 一致项可用“一致项采用 A”批量复制；
   - 单份可点“采用 A 的结果 / 采用 B 的结果”；
   - 也可点“编辑仲裁”自己写最终判断（编辑区与标注员相同）。
3. 题目全部材料都有仲裁结果后，确认本题材料池结论（无证据结论必须填写仲裁说明）。
4. 顶部“导出仲裁结果”下载 JSON；正式入库用下面的 CLI：

```bash
python evaluation/retrieval/annotation_app/export_annotations.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0 \
  --db data/tmp/annotation_app/annotations.db --write
```

导出脚本会写入 `judgments.jsonl`、更新 `queries.jsonl` 状态和 `manifest.json` counts；随后跑一次校验：

```bash
python evaluation/retrieval/tools/validate_dataset.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0
```

> 注意：仲裁者导出在终态前可能还有未完成题目，脚本会列出 `incomplete_queries`；不加 `--write` 可以先 dry-run 查看统计。

## 数据与保密边界

- 使用当前试标数据集 `retrieval_pilot_v0`：9 份合成材料 + `tender_001` 15 条 query；数据集当前已有 `label_provenance=synthetic_generator` 的自动金标（仅用于自动基线），本应用的独立 SQLite 标注库不受其影响，可用于后续人工抽查/复核；应用不显示检索报告、分数、排名或模型输出。
- 原文块来自 `evaluation/retrieval/worksheets/retrieval_pilot_v0/materials_blocks.json`（由 `make_blind_worksheet.py` 从合成材料生成，可入库）；若换为真实材料，需先确认该材料 `annotation_text_commit_allowed` 后才生成快照，否则用本地 `data/tmp` blocks 缓存挂载运行。
- 数据库默认 `data/tmp/annotation_app/annotations.db`（不入 Git）；不要把数据库或 reviewer 链接发给无关人员。
- token 只存在 URL 与 localStorage 中；锁屏/共享电脑使用后请清理浏览器或换 token。

## 常用命令

```bash
# 生成/刷新盲标工作表 + 前端块快照 materials_blocks.json
python evaluation/retrieval/tools/make_blind_worksheet.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0

# 本地启动
python evaluation/retrieval/annotation_app/server.py --host 0.0.0.0 --port 8090

# 自定义数据库路径与公开地址
ANNOTATION_DB_PATH=data/tmp/annotation_app/custom.db \
ANNOTATION_PUBLIC_URL=http://10.0.0.5:8090 \
python evaluation/retrieval/annotation_app/server.py

# 仲裁结果导出（dry-run / 写入）
python evaluation/retrieval/annotation_app/export_annotations.py --dataset evaluation/retrieval/datasets/retrieval_pilot_v0 --db data/tmp/annotation_app/annotations.db --write
```

## 测试

后端实现了完整的保存校验（原文块连续、引文匹配、等级字段、无证据池闭环、A/B 隔离、仲裁复制与导出），测试位于 `backend/tests/evaluation/test_annotation_app.py`。
