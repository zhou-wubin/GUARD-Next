# GUARD Next · 项目研判工作台

这是 GUARD 的独立本地试点。用户从事件或项目进入研判，先看系统匹配的依据和缺口，再核验、发布或撤回。工作台、项目页、简报和授权应用读取同一份结论。

## 本机体验

在本目录运行：

```sh
./start-local.sh
```

打开 [http://127.0.0.1:8765/](http://127.0.0.1:8765/)。默认打开已导入的本机库 `data/guard-next-local.db`。本机管理员信息见 `data/local-login.txt`，原有账号也随库保留。导入使用 SQLite 一致性备份，并清理了副本的旧会话。模型配置保存在本目录的 `.env`。网页服务只监听本机，管理台可以手动触发采集。

### Console 后台采集

在本目录的 `.env` 中配置 `QS_NEWSDATA_API_KEY`，然后运行 `./start-console.sh`。Console 会注册三组重点国信源并默认每小时从各组取最多两页，按正常采集流程写入 `data/guard-next-local.db`。每页请求占用一个 API 额度，可用 `QS_NEWSDATA_PAGES_PER_SOURCE` 调整每组页数，采集条数受 `QS_MAX_ITEMS_PER_SOURCE` 限制。只检查一次可用 `./start-console.sh --once`。Console 可以独立于前台网页服务启停。

在「管理工作台 → 信源管理」可以查看状态和调节采集间隔。早间简报和重点国详情的「最新新闻」从数据库读取，页面可见时每分钟刷新。

首次从同目录布局恢复旧版，先运行 `../.venv/bin/python -m qianshao.import_local` 或 `uv run --locked python -m qianshao.import_local`。它读取上一层原始库和模型配置，已有本机副本时会停止。

独立演示可通过 `GUARD_NEXT_PORT=8766 ./start-local.sh --demo` 启动。演示数据在 `data/guard-next-demo.db`，演示账号见 `data/demo-login.txt`。需要 Python 3.11+。启动脚本优先使用当前或上一层的 Python 环境，也可通过 uv 安装依赖。

从私有仓库共享的数据库快照请在仓库的 Releases 下载。按压缩包内的 `RESTORE.txt` 把数据库放入 `data/`，运行 `./start-local.sh --local`，再用 `demo` / `demo` 登录。演示账号仅供本机使用。连接外部网络提供服务前，先禁用该账号或设置新密码。

演示路径：

1. 在「数据 → 风险事件库」打开「东港码头临时暂停装卸（演示）」，点「研判对我的项目影响」。
2. 选「沿海冷链出口项目（演示）」，点「开始评估」。查看命中的运输路线和待补证据。如果进入的是已发布的演示结论，可直接看结果；想从头走一遍，可先在详情撤回，再点「发起新一轮评估」。
3. 选「确认直接影响」。关系证据可填写「该项目通过东港码头发运」、编号 `DEMO-BOL-01`；业务受扰可填写「演示装卸延迟 48 小时」、编号 `DEMO-OPS-01`。填写核验说明后保存，再发布。
4. 在工作台、早间简报和项目详情查看同一条结论。可回到研判详情填写原因并撤回，再用同一研判编号发起下一轮。
5. 在「管理工作台 → 组织与集成 → 应用接入」查看对接入口。虚构项目及虚构结论不向应用凭证开放。

演示事件按首次初始化时的日期生成。超过当前时效窗口后，它会成为历史事件，不能再确认为当前直接影响。

## 导航

| 一级 | 二级 |
|---|---|
| Watch 项目巡检 | 早间简报、项目风险监控、关系核验工作台、消息 |
| Atlas 国别洞察 | 国别概览、在管项目敞口、信源覆盖 |
| Radar 机会雷达 | 机会总览、项目匹配、招标采购、截止日历 |
| Console 管理工作台 | 运行概览、数据运营、策略与模型、质量与审计、组织与集成 |

桌面端从侧栏左下角直接切换一级模块。手机和独立 Ask 页使用顶栏的切换按钮。当前模块的二级菜单显示在侧栏，手机上显示在顶栏下方。右上角的 Ask 进入独立对话页。Watch 的「数据」分组包含风险事件库、我的项目和我的关注。管理工作台向运营及管理员开放。登录前可访问 `/about`，也可从登录页提交注册申请。管理员在「组织与集成 → 用户与权限」审核，批准后开通只读账号。

国别洞察和机会雷达默认查看非洲全部 54 国，湖南 12 个重点国可单独筛选。每个国家的详情页列出法规目录和已收录的公开资料数量，可继续前往 Ask 查询。

Guard Ask 的对话窗口识别问题中的国家、主题、关键词和指定日期，也可继续追问。管理员可在「策略与模型 → 专业知识库」登记条款、原文地址和生效日期。本地检索无需模型密钥。用户在回答设置中勾选模型整理后，DeepSeek 接收问题和来自已配置官方站点的资料摘录。补搜官方站点只发送匹配到的固定公开主题词。目前接入肯尼亚、加纳、南非、乌干达、卢旺达和埃及的官方站点。对话记录暂存在当前页面，刷新即清空。

法规目录缓存 `qianshao/data/legal_catalog.json` 来自 [LawCodex GitHub](https://github.com/LawCodex)，记录 54 国的文件路径、GitHub 提交版本和缓存日期。Ask 可离线匹配目录标题。打开 GitHub 条目或原文需要联网。目录包含历史版本、扫描识别稿和不同语言的版本，只作查找原文的线索。国别代码参照[世界银行国别 API](https://datahelpdesk.worldbank.org/knowledgebase/articles/898590-country-api-queries)，知识产权入口核对自 [WIPO Lex 国别目录](https://www.wipo.int/wipolex/en/members)。

税务、用工和公司注册的官方资料摘要可用以下命令导入现有本机库，重复执行会跳过已导入的条目。

```sh
QS_DATABASE_URL="sqlite:///$PWD/data/guard-next-local.db" ../.venv/bin/python -m qianshao.cli seed-knowledge
```

**整份 PDF 入库**（国别指南、税收指南、法条）：切段后带页码入库，Ask 回答时引用到页。

```sh
QS_DATABASE_URL="sqlite:///$PWD/data/guard-next-local.db" \
  ../.venv/bin/python -m qianshao.cli knowledge-ingest --manifest qianshao/data/knowledge_manifest.json
../.venv/bin/python -m qianshao.cli knowledge-coverage   # 12 国 × 4 主题覆盖率
```

详见 [专业知识库说明](docs/KNOWLEDGE.md)。

在同一对话窗口也能问国别风险、项目研判或招标机会。研判结果引用仍有效的已发布版本，项目匹配线索单独标明。

## 给企业系统调用

管理员在「应用接入」为真实项目创建只读凭证，设置有效期。复制一次性显示的凭证，并把要查询的研判编号交给接入方：

```sh
curl -sS \
  -H "Authorization: Bearer ${GUARD_TOKEN}" \
  "http://127.0.0.1:8765/api/v1/decisions/${GUARD_DECISION_ID}"
```

接入方先读 `status`，再判断核验结论：`published` 表示当前可用；`needs_review` 表示输入或时效已经变化、当前不应继续使用旧结论；`withdrawn` 表示撤回。同一个 `decision_id` 下比较 `revision`，同时检查 `status`，因为原发布版本可能在没有新修订时变成 `needs_review`。确认直接影响还需要 `review.outcome == "confirmed"`。接口返回项目及事件、规则版本、匹配依据、来源和人工核验记录；发布前应检查证据引用和核验说明是否适合授权方阅读。

| 操作 | 接口 | 权限 |
|---|---|---|
| 发起或重新评估 | `POST /api/v1/assessments` | 分析师 |
| 列出或查询研判 | `GET /api/v1/decisions`、`GET /api/v1/decisions/{id}` | 已登录；只读账号仅看发布和撤回版本 |
| 核验、发布、撤回 | `POST /api/v1/decisions/{id}/review`、`/publish`、`/withdraw` | 分析师；提交当前 `revision` |
| 查询版本历史 | `GET /api/v1/decisions/{id}/history` | 分析师 |
| 管理应用凭证 | `GET/POST /api/v1/integration/keys`、`DELETE /api/v1/integration/keys/{id}` | 管理员 |
| 读取单个公开给该应用的结论 | `GET /api/v1/decisions/{id}`，携带 Bearer 凭证 | 仅绑定项目；无草稿、样例和写入权限 |

浏览器的写入接口使用登录会话和 `X-QS: 1` 请求头。凭证在库中只存摘要；创建、撤销会写入管理操作日志。未知、过期或撤销凭证返回 401；其他项目、草稿及样例返回 404。

## 开发与上云边界

本版使用 FastAPI 和 SQLite，按单组织设计。新研判有独立版本历史；旧版关系和提醒仍供原有情报功能使用，未自动转为正式研判。研判发布不会发送 Webhook。已保存评估的结果、依据及输入指纹；复现已经变化的历史输入还需要不可变的输入版本。

云端第一步建议部署到单组织试点环境，使用 HTTPS，完成数据库迁移与备份恢复演练；需要并发写入或多实例时再切换并验证 PostgreSQL。第一批接一个真实企业系统，只授权查询。共享云实例上线前先做组织/项目级授权、调用审计和限额。发布通知在需要时再加，正文仍走授权查询。客户台账必须留本地时，可从云端同步公开情报，在客户内网评估并使用同一接口。产品分层和后续路线见[产品与引擎方案](docs/PRODUCT-ENGINE-PROPOSAL.md)。

自动测试：在本目录运行 `uv run --locked pytest -q`。如果沿用上层环境，可运行 `../.venv/bin/python -m pytest -q`。
