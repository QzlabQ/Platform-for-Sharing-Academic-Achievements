# ScholarFlow 接口开发指南

[接口清单](接口清单.md)按业务列出 63 个操作，覆盖 9 个用例。[接口设计说明](接口设计说明.md)解释业务顺序、权限与异常处理。[openapi.yaml](openapi.yaml)采用 OpenAPI 3.1.1，根地址为同源 `/api/v1`。将这一个 YAML 文件导入支持该版本的 Swagger 工具即可阅读，模型引用均在文件内。项目中保留的是接口设计，尚未提供运行中的服务。

## 页面与操作

表中的英文名称对应 `operationId`。公开查看与本人维护使用不同的操作。页面地址中的 `#` 只用于原型导航，不进入 HTTP 路径。

| 页面 | 读取操作 | 用户动作与反馈 |
| --- | --- | --- |
| `#search` | `getDomains`、`suggest`、`search` | 修改筛选时移除旧凭据。翻页保留原条件与凭据，每次读取新的总数和分面 |
| `#detail` | `getWorkDetail`、`getScholarDetail`、`getInstitutionDetail` | 从详情发起 `reportIssue`。凭回执号和单独的私密凭据调用 `receipt` |
| `#scholar` | `getPortal`、`getPortalWorks`、`session` | 有本人管理权时读取 `getSettings`、`listItems`，通过 `editSettings`、`saveItem` 调整展示 |
| `#claim` | `listClaims`、`getClaim`、`getSubmission` | `newClaim` 取得草稿编号，`uploadProof` 取得附件引用，再用 `saveDraft` 或 `submitClaim`。撤回使用 `withdraw` |
| `#admin-claims` | `listClaims` 传 `applicant_only=false` 和 `state=reviewing`，读取 `getClaim` 和 `downloadProof` | `decideClaim` 使用实际阅读版本。409 时重新读取，禁止自动把原决定套用到新版本 |
| `#admin-tasks` | `sources`、`listTasks`、`taskStats`、`getTask`、`listBatches`、`listEntries` | `startTask` 先受理，`expediteTask`、`stopTask`、`retryTask` 按预期版本控制。后续一律读取原任务地址 |
| 公开统计 | `statistics`、`ranking`、`network` | 分清未知年度与零成果。结果中保留数据版本、方法、样本量和计算时间 |
| 个人消息与资料治理 | `notices`、`corrections`、`workReview`、`candidates`、`logs` | 纠错、认领、正式署名和门户展示分别管理。敏感操作按当前会话及对象归属授权 |

## 可复查的调用

- [成功调用](examples/success.json)包含独立的请求与响应。`query` 中的数组按同名参数多次传递。示例里使用模拟编号，受保护调用要另外加入当前会话的 `Authorization: Bearer <token>`。示例没有保存真实令牌。
- [错误正文](examples/errors.json)按 HTTP 状态码列出统一错误结构。参数问题可附 `details`，版本冲突可附 `current_version`。同一 HTTP 状态可能有不同业务错误码。
- [状态变化](examples/transitions.json)依次展示撤回先提交、批准发生冲突、第二批已入库但同步失败、重新同步成功、本页为空且后面有结果。前两项为一组，中间两项为另一组，最后一项使用独立的搜索快照。

### 对接时的约定

1. `X-Request-Id` 只标识这一次传输，未传时由服务端生成。`Idempotency-Key` 标识同一次业务意图。重发请求沿用原键和原正文，服务器核对当前权限和已保存的结果后再决定是否执行。匿名纠错的请求键也应保密，重放须绑定最初的匿名会话，不能只凭公开编号找回私密凭据。
2. 检索使用五分钟快照，其他业务列表按请求时的当前数据分页。翻阅审核队列时可能遇到新提交或刚办结的记录，作出决定前始终重新核实对象和版本。
3. `expected_version` 取自正在处理的对象。`saveItem` 使用展示项版本，审核使用申请版本，采集控制使用任务版本，修订署名使用所属成果版本。材料版本只用于识别一份证明。
4. 认领附件单份最多 10 MiB，每次正式提交最多关联五份。来源导入文件单份最多 50 MiB。文件上限、媒体类型、会话方式及批量审批上限均为本版设计选择。材料保留期限、会话有效时长及清理周期由实际运行配置确定。
5. 请求中不接受客户端自报的操作者。`reviewer` 和 `collector` 是受限岗位，`admin` 仍须具备对应的对象权限。批处理只在内网由后台进程执行。浏览器得到的地址和编号均指向业务服务，浏览器无需获得 RDS、CSS 或 OBS 的凭据。

## 服务与存储的对应关系

| 操作 | 数据库记录 | 业务服务检查 |
| --- | --- | --- |
| 登录和重发请求 | `access_session`、`valid_session`、`request_receipt` | 先核实当前身份。登记键由提交主体、操作名和请求键组成，摘要包含实际路径、请求正文和适用的文件内容。已有业务表里的 request_key 存放绑定主体与操作后的值 |
| 申请和补交 | `claim_application`、`claim_draft`、`claim_submission`、`claim_attachment`、`submission_attachment` | 申请版本和草稿版本分别核对。补交时保留驳回决定，提交后递增材料版本。撤回和批准理由允许省略，服务或函数记录实际操作依据。驳回理由去除两端空白后为 10 至 2000 个字符 |
| 采集 | `source_config`、`source_import`、`collection_task`、`task_attempt`、`task_progress` | 版本来自任务表。`expediteTask` 只提前下次领取时间，来源允许且执行权有效时才可开始。`scope.import_id` 存入任务的 import_id 列，返回时放回 scope。失败阶段和错误码组合为 last_error，批次起点只输出脱敏说明 |
| 纠错 | `correction_request`、`correction_revision` | 按当前办理状态和目标版本做条件更新。正式资料已经变化时拒绝旧决定，重新读取差异并以新版本发起相应的修订。回执凭据仅存摘要 |
| 通知 | `notification_event`、`delivery_attempt` | 首次和自动重试最多共四次。`resendNotice` 仅限管理员在最近一次失败后操作，核对最新序号并保留重发理由。任何投递都沿用原事件和渠道，已成功渠道不得重发 |
| 门户、检索与统计 | `portal_item`、`profile_source`、`search_snapshot`、`annual_coverage` | 按当次可见范围补充详情。分组均为 key、label、count 数组。列表、总数与分组使用同一份一致读取。统计缺少覆盖证据时对应年份为 null |

### 版本与错误

一次认领可以有多次暂存和多次正式提交。未暂存的草稿版本为 0，创建或保存草稿后读取回执的 `draft_version`。保存时先锁定申请，确认申请人、状态和 `expected_version`，再按 `expected_draft_version` 检查本人草稿。首次保存创建第 1 版，后续暂存只更新草稿。首次提交后，材料为第 1 版，正式申请从第 1 版变为第 2 版。补交时使用下一材料版本，并在事务中清除已保存的草稿。申请处于验证中或审核中时，由服务拒绝修改材料。

`date-time` 数据含时区。对外的版本和计数均为整数。会话凭据由请求头传送。无权读取证明时返回 403，未公开对象和不存在的公开详情均返回 404。数据库更新未命中预期版本或相同请求键对应不同内容时返回 409，避免把同一约束异常一概显示成服务故障。客户端提交的可选说明先去除首尾空白，批准未填写理由时省略该项。

## 本地校验

在本目录的独立 Python 环境运行以下命令。

```sh
python -m pip install -r requirements.txt
python check.py
```

脚本只读取本地定义与模拟样例，检查结构、路径、请求参数、成功和错误响应、条件限制与典型状态变化。它不连接业务服务器。网络超时后的重复写入、权限、数据库事务和并发先后顺序仍需在实际服务上验证。
