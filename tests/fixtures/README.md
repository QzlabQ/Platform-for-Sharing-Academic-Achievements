# ScholarFlow 模拟资料

[DATA-02 / #29](https://github.com/QzlabQ/Platform-for-Sharing-Academic-Achievements/issues/29) 提供[最小集](minimal/data.json)和日常开发集。[DATA-03 / #30](https://github.com/QzlabQ/Platform-for-Sharing-Academic-Achievements/issues/30) 增加性能集和校验脚本。开发集与性能集的 `data.json` 在本机生成，清单、场景及异常样本随 Git 保存。

[DATA-04 / #31](https://github.com/QzlabQ/ScholorFlow/issues/31) 的[双人标注说明](annotations/README.md)介绍独立模拟样本、分歧复议和按对象划分数据集的操作。成果与学者各 200 对，独立于下表中的数据集。

[DATA-05 / #32](https://github.com/QzlabQ/ScholorFlow/issues/32) 的[导入目录](imports/README.md)单独保存获准 DBLP 筛选方法和模拟项目、专利、奖励文件，不把这些目录文件混入开发数据集。

| 数据集 | 论文 | 专利 | 项目 | 奖励 | 公开成果 | 来源原件 | 署名位置 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [minimal](minimal/manifest.json) | 18 | 4 | 4 | 4 | 30 | 31 | 90 |
| [development](development/manifest.json) | 300 | 80 | 80 | 40 | 500 | 501 | 1,500 |
| [performance](performance/manifest.json) | 7,000 | 1,200 | 1,200 | 600 | 10,000 | 10,001 | 30,000 |

首篇论文同时收录在两份模拟目录中，正式成果只计一次。开发集另有 150 位学者及对应门户、20 家机构、25 个分类节点、30 份认领申请、10 个采集任务、20 项纠错和 50 条站内通知。

性能集使用 1,500 位学者及对应门户、100 家机构和 25 个分类节点。原件按任务轮流分到 102 个批次，单批最多 100 条。按正式编号去重后，再核对论文 DOI、专利的地区和申请号、项目的资助机构和批准号、奖励的颁奖机构和年度及编号。运行 k6 前还要在目标环境确认[实际可检索数量](../../docs/测试与验证指南.md#查询性能与资料质量)。

## 生成与检查

在仓库根目录的独立 Python 环境执行。使用 Python 3.10 或更高版本。

```powershell
python -m pip install -r scripts/data/requirements.txt
python scripts/data/generate.py performance
python scripts/data/validate.py performance
python scripts/data/generate.py performance --check
python -m unittest discover -s scripts/data -v
```

把 `performance` 换成 `minimal`、`development` 或 `all` 可选择其他数据集。生成命令会覆盖目标目录下同名的样本、场景和清单。试改时可指定 `--output-dir .local/my-fixtures`。检查该目录时也传入同一路径和数据集名称。

固定随机种子为 `20261231`，业务参考时间为 `2026-12-31T00:00:00Z`。姓名用 Faker 37.4.0 的 `zh_CN` 语言环境生成。输出采用 UTF-8 和 LF 换行。清单的 `sha256` 以样本根目录为起点，摘要覆盖对应文件的全部字节。

- `validate.py` 只读检查已生成的样本、场景预期和清单。发现错误时返回 1。例如在副本中将 `achievements[7].contributions[1].scholar_id` 改成机构编号，脚本会报告第 8 项成果和第 2 处署名的编号，以及找不到的学者编号。数组下标从 0 开始。
- `generate.py --check` 在内存中按相同参数重算并比对文件。开发集或性能集大文件尚未生成时，仍会重算摘要并与清单比对。

## 独立异常样本

[performance/anomalies.json](performance/anomalies.json) 单独保存一次模拟重读的 5 行输入及预期。每行按批次号和行号定位，原件摘要与正式集使用相同算法。

| 行号 | 输入与预期 |
| --- | --- |
| 1、2 | T-03 空题名和无出处分别拒绝，均记录 `SCHEMA_INVALID`。 |
| 3 | T-01 从同一来源重读首篇论文，沿用原件编号，更新最近读取时间，成果版本不变。 |
| 4、5 | 两份完整输入可以接收。第 4 行对应待复核成果，第 5 行对应已撤回公开许可的成果，两项都保持私有。公开总数仍为 10,000。 |

## 场景复现

每个目录下的文件用数据集名称命名。例如 [claim/minimal.json](scenarios/claim/minimal.json) 只引用最小集的对象。以下各组均从未修改的初始数据开始，操作结果为[验收预期](../../docs/specs/验收场景.md)。

| 目录 | 输入与预期 |
| --- | --- |
| [cleaning](scenarios/cleaning/minimal.json) | T-02、T-03 核对两种 DOI 写法。以首份原件为基础，逐次替换一项输入，观察无效 DOI 提醒、空标题和无出处的拒绝结果。 |
| [matching](scenarios/matching/minimal.json) | T-28 中两位“王宁”分属不同机构，第三位作者兼任两家机构。应用 `before_review` 时，将首位署名改为待核实，同时按 `remove_portal_item` 中的门户编号和成果编号移除该展示项。另一位“王宁”的门户仍展示这篇论文。 |
| [statistics](scenarios/statistics/minimal.json) | T-27 只选首篇论文。两个来源、两名作者、两家机构各计一篇并列第一，合作次数为 1。 |
| [claim](scenarios/claim/minimal.json) | `researcher03` 的申请在审核中，`researcher02` 申请同一门户时预期返回 409。T-15 和 T-22 的三次独立试验均从第 4 版申请开始，按指定顺序提交，只有首个请求成功。 |
| [search](scenarios/search/minimal.json) | T-21、T-23 中 `researcher01` 和 `researcher05` 分别拥有自己的门户。前者隐藏合著论文后，全站总数保持不变。管理员随后撤回，两个主页均不可见，三套资料的总数分别变为 29、499、9,999。 |
| [collection](scenarios/collection/minimal.json) | T-01 在新批次重读相同原件，新增一条重复明细，成果数量和版本保持不变。 |

## 导入约定

- `data.json` 中的 `achievements` 仅收录已审核且允许公开的正式成果。子项 `detail` 保存类型详情，`sources` 保存原件，`primary_source_id` 指向其中一个原件。每个采集任务对应一个批次，按 `batch_id` 和 `row_no` 找到批次内的原件。原件摘要按 `catalog.raw_bytes` 对 `raw` 排序后生成。
- `contributions` 按署名位置保存学者与单位，成果的 `institution_ids` 汇总去重后的机构。`portals[].items` 只表示个人展示设置。预置账号以登录名确定稳定编号，其他对象的编号区分数据集。三套数据分别在空白测试环境使用。
- `claims` 保存申请及当次证明信息，`notifications` 通过 `audit_id` 引用引发通知的办理事件。导入时按[数据库规则](../../docs/构件设计/数据库设计/README.md)从草稿、待执行任务和已提交纠错恢复相应状态。审核决定已生成的通知只核对一次，避免重复插入。
- 模拟地址使用 `.invalid` 域名。生成脚本只写本地文件，不连接数据库或调用外部服务。账号凭据及回执私密凭据由后续导入步骤独立生成。
