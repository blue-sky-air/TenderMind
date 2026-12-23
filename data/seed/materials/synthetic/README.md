# 合成企业材料生成规则（materials/synthetic/）

本目录只放**合成演示材料**：全部企业、人物、编号、金额虚构，不得混入任何真实证照、扫描件或真实企业信息。
今后新增合成企业材料，必须同时遵守以下规则，缺一不可。

## 1. 目录与命名

- 一家虚拟企业一个子文件夹：`materials/synthetic/<企业slug英文小写连字符>/`，例如 `xinglan-zhisuan-demo/`。
- 文件名以 `synthetic_` 开头并自带类型与变体语义：`synthetic_<两位序号>_<类型>_<变体>.pdf`，
  例如 `synthetic_03_iso27001_certificate_expired.pdf`、`synthetic_06_..._name_conflict.pdf`。
- `manifest.json` 统一放在 `materials/synthetic/manifest.json`（不放进企业子文件夹），条目 `local_path` 指向企业子文件夹。

## 2. 伴随介绍文件（强制）

- 每个企业子文件夹必须伴随一份 `profile.md` 企业介绍，**与材料同批生成、同批提交**，内容至少包含：
  1. 企业概况（虚构名称、信用代码、经营范围、注册资本）；
  2. 能力清单表：每份材料证明什么、关键设定（有效期/日期/金额/人数等）、预期判定；
  3. 材料清单（文件名、类型、页数）；
  4. 适合测试的招标类型与范围，以及明确不适合的类型；
  5. 故意设置的变体（过期/冲突/日期不符/缺失）与预期判定、所依赖的基准日期；
  6. 与真实材料的边界（本企业有哪些要求测不了、需另配真实材料或留 `missing`）。
- 新增/删除材料、改动任何事实设定时，必须同步更新该企业的 `profile.md`，不得出现材料与介绍不一致。
- 本规则由生成器强制执行：`experiments/dataset/generate_synthetic.py` 每次运行都会写出
  `xinglan-zhisuan-demo/profile.md`（文案常量 `PROFILE_MD`）。新增虚拟企业时，须在生成器中
  增加对应的企业规格与 `PROFILE_MD` 对照段（或新建 `generate_<企业>.py` 并实现同样的伴随写出），
  并在本文件第 5 节登记。

## 3. 标记与虚构要求

- 每份 PDF 页面须有可见标记：水印 `合成演示材料 | SYNTHETIC`、顶部红字
  `SYNTHETIC | 合成演示材料 | 非真实文件`、页脚 `synthetic: true`（生成器已内置，禁止关闭）。
- 企业名称须带「（演示）」或等价虚构标记；统一社会信用代码用 `SYNTHETIC-DEMO-xxxx` 形式；
  人名用「演示人员甲/乙」等；证书编号、金额、地址、项目名一律虚构，不得借用真实企业任何编号。
- manifest 条目必须 `synthetic: true`、`origin: "synthetic"`、`committed_to_git: true`、
  `announcement_url`/`download_url` 为 `null`，并写明 `test_purpose`（测哪条要求/哪种判定）。

## 4. 一致性与变体设计

- 同一企业全套材料必须共用同一名称与信用代码（作为跨文档一致性基准），
  唯一例外是故意设置的冲突变体——冲突件须在 manifest `test_purpose` 与 `profile.md` 中双处注明。
- 有效期/合同日期必须写明，并注明在哪个基准日期下触发 `expired`/`mismatch`；
  不得依赖「今天」隐含判断。
- 故意缺失的类型（测 `missing`）要在 `profile.md` 中列明缺失清单，避免被误读为遗漏生成。

## 5. 已登记的合成企业

| 企业文件夹 | 企业 | 材料数 | 生成方式 | 介绍文件 |
|---|---|---|---|---|
| `xinglan-zhisuan-demo/` | 星澜智算科技（演示）有限公司 | 9 | `experiments/dataset/generate_synthetic.py` | `profile.md`（生成器伴随写出） |

## 6. 提交前检查

1. 运行生成器后 manifest 哈希与 PDF 一致（确定性生成，不应出现意外漂移）；
2. 运行 `python3 experiments/dataset/validate.py`，须 `ALL CHECKS PASSED`
   （校验合成标记、哈希、与标注案例的引用一致性）；
3. `profile.md` 与 manifest、`annotations/*/matching_cases.json` 的预期判定互相对得上。
