# GUARD 目录迁移 V1

对应 [数据引擎规划](data-engine-v1.md)。本版在现有 SQLite 中增建 22 张表和 2 个视图。应用启动不建目录。旧业务表继续承担原有读写。

## 五层如何查询

| 层 | 对象 | 用途 |
| --- | --- | --- |
| 来源 ODS | de_source_snapshots、de_snapshot_payloads | 每条允许入库的来源记录保留规范化 JSON、来源标识、入库时间、SHA-256。指纹只覆盖留存字段，不证明外部文件真实性 |
| 明细 DWD | de_field_claims、de_notice_versions | 原值、标准值、记录定位、采集时间、适用期、公告版本与原文章号。未知的适用时间留空 |
| 主数据 DIM | de_entities、de_aliases、十二张域表、de_park_industries、de_park_infrastructure | 稳定实体编号与关联。域表中的原始候选信息须结合审核状态使用 |
| 核验 DWS | de_review_log、de_verified_facts | 每个实体字段至多一个采纳值。视图中的 name 供定位，采纳内容以 field_name 和 normalized_value 为准 |
| 应用 ADS | de_domain_summary、/api/admin/catalog | Console 展示实体数、待核验及冲突字段数。仅运营或管理员可访问，空域由接口补零 |

de_migrations 保存跨层迁移版本和 SQL 摘要。发布后冻结 catalog_v1.sql，后续变更采用新版本。

## 十二域和编号

- 国别 de_countries、产业 de_industries 使用 ISO3 或既有分类代码。企业机构 de_organizations 仅录入目录明确记载的运营方名称，未核验工商身份。工业园区 de_industrial_parks 保留历史记录和状态争议。
- 采购 de_procurements 按来源系统、国家、公告引用号识别。仅同步允许公开、已启用、标记相关且符合来源规则的世行记录。保留摘要指纹与结构字段，正文和联系人不复制。
- 投资 de_investment_projects、风险 de_risk_events、培训会展 de_academy_events 只接收已发布且公开的对应编辑内容。客户项目、未发布稿件不进入目录。
- 基础设施 de_infrastructure、法规 de_regulations、服务机构 de_service_providers、经济指标 de_economic_indicators 已有结构，待接入经确认的数据源。
- 其余业务编号使用域前缀与来源命名空间内的 UUIDv5。不同来源的同名机构不自动合并。业务编号和实体主键固定，修订产生新快照。重复导入相同快照不追加记录。

## 审核与运行

常规采集完成后同步。registry-v1 仅自动采纳来源编号、匹配的国家编码和受控分类名称。商业事实交给人工，变化与已采纳值不一致时进入冲突队列。未知运营状态、无法标准化的值和已有结论的字段禁止直接采纳。处理时提交快照指纹和理由，重复或过期提交返回 409。记录审核人与时间，保留原证据。变更已采纳结论需要后续独立修订流程。目录不会自动公开。

1. 以 SQLite 在线备份取得受限副本，核验 integrity_check 与 foreign_key_check，保留原代码及配置。在隔离副本两次执行 `python -m qianshao.catalog_migrate /path/to/copy.db --apply`，核对旧表摘要和第二次零写入，再用备份恢复到独立测试文件并复核。
2. 以数据库所属账号对已存在的目标文件执行同一命令。迁移在单事务内对比旧表定义和内容指纹，检查证据摘要、外键、版本和未授权发布。失败自动回滚。迁移脚本不创建空库。
3. 更新服务后验证健康检查、访客拒绝访问和运营队列。若应用异常，先回退代码并保留新增表。不得用旧副本覆盖已有新写入的正式库。需要数据恢复时先冻结写入并保留现场，在独立文件验证和合并增量。
