# 学术成果分享平台数据库

## 初始化

默认使用 PostgreSQL 16。第一次安装时用迁移账号连接空白数据库，从本目录按顺序执行下列命令。脚本在当前数据库中创建独立的 scholar 模式。已有数据库需要按当前结构编写迁移，直接重放第一份脚本会因模式已存在而停止。

```sh
psql -X -v ON_ERROR_STOP=1 -f sql/01_schema.sql
psql -X -v ON_ERROR_STOP=1 -f sql/02_rules.sql
psql -X -v ON_ERROR_STOP=1 -f sql/03_query.sql
psql -X -v ON_ERROR_STOP=1 -f sql/04_contract.sql
```

连接参数通过本地 PostgreSQL 客户端配置提供。云上使用 RDS 实例的内网连接信息与 SSL 证书，后台和在线应用分别授权。数据库账号由部署环境创建。业务连接使用带模式名的对象名，或在事务中设置 `SET LOCAL search_path=scholar,pg_catalog`。

DBML 模型可用来查看表、列、唯一键和外键。部分唯一索引、检查约束、生成列和触发器的执行语义以 SQL 为准。数据字典按表名列出 PostgreSQL 实际建立的结构。

第四份脚本是完整结构的一部分，负责会话、上传文件、任务版本、办理记录和统计依据。新建环境须运行全部四份脚本。已有数据的环境请先阅读[结构变更说明](结构变更说明.md)。[数据库设计](数据库设计.md)列出服务、视图和事务的分工。

## 写入约定

1. 每次写入成果都需要在同一事务中提供请求编号、操作原因和一种操作身份。服务端从可信会话取得人员编号。自动导入时使用任务身份，并在涉及批次时提供批次编号。连接池中的这些设置随事务结束而失效。
2. 新建正式成果时，先写入来源版本，再保存成果、类型详情和原件关联。提交时数据库会检查主要原件与唯一详情。正文、参与记录、机构和领域变更应当在同一事务内更新成果版本。正式记录撤回公开时更新公开状态并递增版本，保留原始证据。
3. 审核或撤回调用 `scholar.decide_claim`，同时传入申请编号、预期版本、操作者、决定、理由和请求编号。已进入人工审核的申请可以批准或驳回。撤回由申请人操作。证明校验阶段的失败由校验服务保存驳回依据、操作记录及通知。所有写操作仍需要应用层核实登录会话和对象权限。
4. 批次提交时调用 `scholar.confirm_batch`，在本批写入的事务中检查执行编号和上次位置。调用失败须撤销本批。领取任务、延长执行期限、调用外部数据源和重试调度由后台负责。
5. 公开查询调用 `scholar.verify_work_page` 前，服务端在同一 REPEATABLE READ 事务中按当前条件核实候选，传入仍满足条件的编号数组。快照保留原始候选顺序和首次可见编号。该函数按同一可见全集计算类型、年份、机构、领域分面，返回包含 key、label 和 count 的数组。学者与机构使用各自对象的权限和查询逻辑。

写入上下文示例使用数据库参数绑定，避免把业务输入拼接到 SQL 中。下例针对后台自动导入。人工修改时将系统身份换为 `sf.actor_id` 并传入已登录账号的 UUID。

```sql
BEGIN;
SET LOCAL search_path=scholar,pg_catalog;
SELECT set_config('sf.request_id',gen_random_uuid()::text,true),
       set_config('sf.system_actor','collector',true),
       set_config('sf.reason','导入本批已核实资料',true);
-- 保存批次后使用 set_config('sf.batch_id', 批次编号::text, true)。
-- 在同一事务中完成本批正式变更和进度确认。
COMMIT;
```

## 检索与缓存

css 目录中的 achievement、scholar、institution 三份 JSON 是创建索引的请求体。对应查询示例分别为 search-example、scholar-query、institution-query。创建索引时指定实际物理索引名，按 CSS 集群配置选择分片和副本。录入和检索采用不同的授权身份。

检索服务只读取已审核、允许公开的资料。示例查询用于检验候选和分面。正式排序由服务结合标识、BM25 得分、质量和日期完成，公开数量以正式数据为准。等待同步的版本和操作类型由 update_record 与 index_task 共同确定。

缓存键带有 cache_epoch 的当前版本。线上应用先读取正式版本，再使用同一版本下的结果。清除某条资料的公开许可后，旧版本的统计缓存自然失效。DCS 是多台在线主机需要共享结果时的可选服务。

## 测试环境

在只包含初始结构的临时数据库中进行验证。先执行常规样例和查询计划检查，最后运行会提交测试数据的并发脚本。

```sh
psql -X -v ON_ERROR_STOP=1 -f tests/test.sql
psql -X -v ON_ERROR_STOP=1 -f tests/contract.sql
psql -X -v ON_ERROR_STOP=1 -f tests/index_check.sql
```

三份 SQL 测试都会回滚样例。查询计划脚本构造 9,000 篇论文和 1,000 个项目，具体执行计划取决于样本分布与服务器统计信息。

并发脚本使用 Python 和 psycopg2。将 SF_TEST_DSN 指向空白测试库，设置 SF_EMPTY_LAB=yes，再运行 `python tests/concurrency.py`。脚本会提交两名测试账号、一份认领申请和相关记录，仅用于可废弃的独立数据库。

检索测试使用 Python 和 requests。通过 `python tests/search.py` 访问仅监听本机 127.0.0.1:59246 的独立 Elasticsearch 测试节点，集群名必须为 scholar-db-local。测试会新建随机命名的测试索引并保留样例，方便检查分词和过滤结果。华为云实际集群使用 HTTPS 与集群证书。
