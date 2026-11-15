# 专业知识库 · 法律与税务（2026-11-14）

回答"这家企业在肯尼亚/安哥拉/刚果（金）设厂，法律和税务上要注意什么"这类问题。数据分两层，都是结构化入库的。

## 两层结构

| 层 | 表 | 存什么 | 谁写入 |
|---|---|---|---|
| 文档层 | `knowledge_documents` | 一份原文一行：国别、标题、机构、类型、版本、发布日、URL、sha256、本地副本路径、页数、段数 | `knowledge-ingest` 自动 |
| 段落层 | `knowledge_sections` | 从原文切出的可检索片段：页码区间、章节标题、正文、主题（law / tax / labor / customs / general） | `knowledge-ingest` 自动 |
| 人工卡片层 | `knowledge_clauses` | 人工整理并复核的条目：标题、机构、条文号、URL、摘要、生效起止、来源类型 | 管理台「专业知识库」或 `seed-knowledge` |

`general` 是国情类（历史、地理、人口、政治、经济），入库但不计入覆盖率，也不作为法律依据被检索。

## 命令

```sh
# 单篇（本地文件或 http 地址）
QS_DATABASE_URL="sqlite:///$PWD/data/guard-next-local.db" \
  ../.venv/bin/python -m qianshao.cli knowledge-ingest 文件.pdf \
  --country KEN --kind tax_guide --title '…' --authority '…' --url '…' --version '…' --published 2025-06-30

# 批量（清单格式见 qianshao/data/knowledge_manifest.json）
QS_DATABASE_URL="sqlite:///$PWD/data/guard-next-local.db" \
  ../.venv/bin/python -m qianshao.cli knowledge-ingest --manifest qianshao/data/knowledge_manifest.json

# 覆盖率（12 个重点国 × 4 个主题）
../.venv/bin/python -m qianshao.cli knowledge-coverage
```

同一份文件按 sha256 去重，重复导入会跳过，不会重复计费或重复占页。`--dry-run` 只解析、看切了多少段。

## 现状（2026-11-14）

- **文档 25 份**：12 份中文指南（商务部 / 税务总局 / 贸促会）+ 13 份 LawCodex 法规原文（英/法文）。
- **段落 10003 段、约 754 万字**；12 个重点国全覆盖，48/48 个格子有资料。
- 管理台「策略与模型 → 专业知识库」可以直接看覆盖率矩阵和文档清单。
- 税务格子最厚（约 1065 段），因为主体是税务总局《中国居民赴××投资税收指南》（每份 80–166 页）。
- 法律格子主要来自商务部《对外投资合作国别（地区）指南》和贸促会《营商环境指南》。
- 用工、海关格子偏薄：这两块在指南里只有一两节，后续要么补当地劳动法/海关法原文，要么用人工卡片补。

## 覆盖质量（不是"有就行"）

| 主题 | 段数 | 来源与判断 |
|---|---|---|
| 海关 | 6285 | 主要是 LawCodex 原文：南非海关三法合计约 4600 段、赞比亚《海关与消费税法》1364 段；中文部分是各国指南的"贸易法规 / 海关管理"一节 |
| 税务 | 1083 | 厚，来自税务总局税收指南；各份资料截止时间不同（2023-06 到 2025-06），用税率前先看版本 |
| 用工 | 1315 | 增量为 LawCodex 劳动法原文（赞比亚 460、加纳 229、坦桑尼亚 130、南非 105）；中文部分仍只有零散条款 |
| 法律 | 295 | 商务部国别指南与贸促会营商环境指南：外资准入、公司设立、土地、环保、知识产权、争议解决 |

**跨语言检索（2026-11-14 已做第一版）**：海关和用工的增量是英文/法文原文，所以加了中 ⇄ 英/法/葡 的术语映射：

- `qianshao/data/legal_terms.json`：约 60 组法律/税务/用工/海关术语，例如 解雇 → dismissal / termination / licenciement / despedimento；
- 提问时扩展检索词（中文问题补外文，英文问题补中文），并做**概念过滤**：问"加班工资"要求段落同时覆盖 overtime 和 wage 两个概念，避免只命中 wage 的泛段落；
- 英文法条按 `### Section N` 切段，命中后只返回最相关的那几行（用词的稀有度加权），不再是整段几千字；
- 单段命中少于 2 个词不算依据。

效果示例（赞比亚，"解雇补偿是多少？"）：命中 `The Employment Code Act, 2019` 第 55 条，正文给出"severance pay 不低于 25% 工资"。

局限：不同法条的可读性差异很大。赞比亚的效果好；加纳《劳动法》和坦桑尼亚《非公民就业法》能命中正确的法，但返回的段落常常不是最贴题的那一条——原文没有小节标题，切分只能按长度。下一步用向量检索会更稳。

## 补齐用法

```sh
# 从 LawCodex 取劳动法 / 海关法原文（优先主体法，跳过修订案和税率表）
QS_DATABASE_URL="sqlite:///$PWD/data/guard-next-local.db"   ../.venv/bin/python -m qianshao.cli knowledge-lawcodex --countries GHA,ZAF,NGA,TZA,ZMB --topics labor,customs --limit 3

# 改了分类规则后重算已有段落的主题（不重新下载）
../.venv/bin/python -m qianshao.cli knowledge-reclassify
```

没有 LawCodex 原文的国家（安哥拉、刚果布、刚果金、科特迪瓦、肯尼亚、摩洛哥、莫桑比克）目前只有中文指南里的用工/海关章节，要补得走 ILO NATLEX 或当地官方法源。

补录方式：把 PDF 放进任意目录，按上面的单篇命令导入，或写进 manifest 后批量导入。已经填过的国别如果拿到更新版本，直接导入即可（按 sha256 去重，不会重复）。

## 检索与排序（2026-11-14 改版）

`services/retrieval.py` + `services/knowledge.py`，两级检索：

1. **SQL 预筛**：按国家、主题（和 `as_of`）过滤后，用 `LIKE` 找"至少命中一个查询词"的段落。词表由问题经过术语表扩展得到，**短词保召回、长词保精度**（只挑长词会筛不出任何候选，评测里踩过）。
2. **BM25 打分**：k1=1.2、b=0.75，tf 直接数出现次数，dl 用已存的字符数，df 用 SQL 统计。标题命中额外加 3 次词频。

召回之后还有两步：

- **概念过滤**（只对外文段落生效）：问"加班工资"要求同时覆盖 overtime 和 wage；中文指南本来不会出现 tax rate 这类英文词，一律过滤会把正确答案筛掉（评测里尼日利亚那题就是这么丢的）。
- **摘录**：段落不超过 2000 字整段返回，超过才按命中词最密的位置截取，避免把事实裁掉。

### 评测

```sh
../.venv/bin/python -m qianshao.cli knowledge-eval
```

一组 15 个中文问题（12 国 × 4 主题抽样），同时跑旧版词面打分做基线。2026-11-14 结果：

| 指标 | 新 BM25 | 旧版 |
|---|---|---|
| 文档命中 top1 / top3 | 100% / 100% | 100% / 100% |
| 事实命中（答案里有没有那条事实） | 83% | 83% |
| 单题耗时 | 18 ms | 21 ms |

**结论要诚实**：在这 15 题上 BM25 与旧版打平，没有可宣称的提升；它的价值在于排序更稳（IDF 压低高频词）、耗时略低、以及为后续向量检索留了接口。唯一未命中的是"刚果（金）企业所得税税率"——同主题下有多节税率（居民/非居民），排序选到了非居民那一节。这类问题要靠语义检索，光靠词频区分不了。

`qianshao/data/knowledge_eval.json` 是可改的：加题目、加 `fact`（可写多种写法），改完跑一遍就知道有没有退化。

## 向量检索（双方案，2026-11-14）

两种实现，同一个接口 `services/embeddings.py`：

| 方式 | 模型 | 数据边界 | 代价 |
|---|---|---|---|
| `local` | fastembed + `paraphrase-multilingual-MiniLM-L12-v2`（384 维，约 220MB） | **只在机器内**，适合私有化 | 首次下载模型；CPU 编码 |
| `api` | 任意 OpenAI 兼容 `/v1/embeddings` | 问题与资料片段会发给服务商 | 按调用计费；客户数据出境 |

配置在管理台「专业知识库 → 向量检索」里改（provider / model / 接口地址 / 密钥），保存即时生效。

```sh
# 生成向量（可断点续跑，只补还没有的段落）
../.venv/bin/python -m qianshao.cli knowledge-embed --provider local
# 只算前 200 段试试
../.venv/bin/python -m qianshao.cli knowledge-embed --provider local --limit 200
```

**当前状态（2026-11-14）**：已启用 `local`，模型 `paraphrase-multilingual-MiniLM-L12-v2`（384 维），**10053 / 10053 段已生成向量**（60 段/秒，全量 166 秒）。检索走 BM25 + 向量混合。

模型文件放在 `data/models/paraphrase-multilingual-MiniLM/`（`model_optimized.onnx` 224MB + tokenizer 等 6 个文件）。代码认目录里的 `model_optimized.onnx`，**目录名不必和模型名一致**；有离线副本就不会联网。换机器部署时把这 7 个文件拷过去即可，来源 `Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q`。

如果用 `api` 方式，在「向量检索」里填 OpenAI 兼容的接口地址、模型名和密钥即可，注意资料片段会发给服务商。

### 效果（15 题评测）

| 指标 | BM25 | BM25 + 向量 |
|---|---|---|
| 文档命中 top1 / top3 | 100% / 100% | 100% / 100% |
| **事实命中**（答案里有没有那条事实） | 83% | **100%** |
| 单题耗时 | 19 ms | 62 ms |

提升来自"同主题多节"的排序：刚果（金）企业所得税那题，BM25 选到了非居民税率那一节，向量把"适用税率 30%"那一节顶了上来。代价是每题多 40ms 左右（查询编码 + 向量扫描）。

检索是混合的：BM25 与向量各取一批候选，用 RRF 融合。**向量不可用（没装、没配、没生成）时自动退回 BM25**，问答不会因为向量配置失败而打不开。

向量按 `provider + model` 存在 `knowledge_embeddings` 表里（float32 二进制，单位向量），换模型要重新生成，旧的不删也能共存。

## 复审（2026-11-14）

资料会过期：税率会改、法条会修。每份文档都有一个"下次复核日期"，管理台按状态标出来。

判定规则：

1. 有过复核记录 → 用最近一次的 `next_review_at`；
2. 没复核过 → 发布日 + 间隔天数（默认 365 天，可在「业务规则参数 → 知识库复审间隔」改）；
3. 两者都没有 → `未安排`（法规原文大多没有发布日，需要人工补）。

状态：`有效` / `30 天内到期` / `已过期` / `未安排`。管理台「专业知识库 → 复审」表格里每行有「标记已复核」，填下次日期和说明即可（写入 `knowledge_reviews`，保留历史）。

```sh
# 列出需要处理的资料
../.venv/bin/python -m qianshao.cli knowledge-review
# 记录一次复核
../.venv/bin/python -m qianshao.cli knowledge-review --document 12 --next 2027-06-30 --note "核对过 2026 修订版"
```

当前库里：26 份资料，**过期 10 · 30 天内到期 2 · 未安排 14**（14 份是 LawCodex 法规原文，没有发布日期）。已复核 0 份——这是接下来该补的运营动作。

## 依赖与锁文件

PDF 抽取依赖 `pypdf`（纯 Python，已写进 `pyproject.toml`）。当前共享环境 `../.venv` 里已经装好 7.1.0；`uv.lock` 因网络超时没能刷新，换到能连 pypi 的环境时补一次：

```sh
uv lock            # 刷新 uv.lock
uv sync --locked   # 校验
```

如果 `pypdf` 缺失，导入命令会提示安装命令，不会静默失败。

## 已知限制

1. 检索仍是词面匹配（术语映射只覆盖约 60 组概念），词表外的问法会漏；英文法条的段落命中精度不稳定，下一步建议上 embedding 混合检索。
2. 段落主题靠关键词密度自动判定，长文档里会有少量误分；可以用管理台人工改。
3. 没有过期提醒：文档只有 `published_on`，缺 `next_review_at`，需要按月手动复审。
4. 扫描版 PDF 没有文字层就抽不出内容（当前 12 份都有文字层）。
5. 莫桑比克与科特迪瓦用的是 2023 年版和贸促会版本，比税务总局那批旧，时效上要标注清楚。
6. 部分 LawCodex 文件是修订案或机构法（已按关键词过滤掉一批），仍可能有漏网；导入后再人工看一眼文档清单比较稳。
