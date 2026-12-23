# ScholarFlow 接口开发指南

[接口清单](接口清单.md)按业务列出 74 个操作，覆盖 9 个用例。[接口设计说明](接口设计说明.md)解释业务顺序、权限与异常处理。[openapi.yaml](openapi.yaml)采用 OpenAPI 3.1.1，根地址为同源 `/api/v1`。将这一个 YAML 文件导入支持该版本的 Swagger 工具即可阅读，模型引用均在文件内。项目中保留的是接口设计，尚未提供运行中的服务。

React 前端使用 `openapi-typescript` 从上述定义生成请求与响应类型。生成方式与请求模块职责见[前端开发约定](../../开发约定/技术栈与开发环境.md#react-前端)。

## 页面与操作

表中的英文名称对应 `operationId`。公开查看与本人维护使用不同的操作。页面地址中的 `#` 只用于原型导航，不进入 HTTP 路径。

| 页面 | 读取操作 | 用户动作与反馈 |
| --- | --- | --- |
| 注册、登录和账号管理 | `csrfToken`、`register`、`login`、`session`、`updateProfile`、`updateAccess` | 登录状态变化后刷新防伪值和个人缓存，账号权限变化后重新登录 |
| `#search` | `getDomains`、`suggest`、`search` | 修改筛选时移除旧凭据。翻页保留原条件与凭据，每次读取新的总数和分面 |
| `#detail` | `getWorkDetail`、`getScholarDetail`、`getInstitutionDetail` | 从详情发起 `reportIssue`。凭回执号和单独的私密凭据调用 `receipt` |
| `#scholar` | `getPortal`、`getPortalWorks`、`session` | 有本人管理权时读取 `getSettings`、`listItems`，通过 `editSettings`、`saveItem` 调整展示 |
| `#claim` | `listClaims`、`getClaim`、`getSubmission` | `newClaim` 取得草稿编号，`uploadProof` 取得附件引用，再用 `saveDraft` 或 `submitClaim`。撤回使用 `withdraw` |
| `#admin-claims` | `listClaims` 传 `applicant_only=false` 和 `state=reviewing`，读取 `getClaim` 和 `downloadProof` | `decideClaim` 使用实际阅读版本。409 时重新读取，禁止自动把原决定套用到新版本 |
| `#admin-tasks` | `sources`、`listTasks`、`taskStats`、`getTask`、`listBatches`、`listEntries` | `startTask` 先受理，`expediteTask`、`stopTask`、`retryTask` 按预期版本控制。后续一律读取原任务地址 |
| 公开统计 | `statistics`、`ranking`、`network` | 分清未知年度与零成果。结果中保留数据版本、方法、样本量和计算时间 |
| 个人消息与资料治理 | `notices`、`corrections`、`workReview`、`candidates`、`logs` | 纠错、认领、正式署名和门户展示分别管理。敏感操作按当前会话及对象归属授权 |

## 可复查的调用

- [成功调用](examples/success.json)包含独立的请求与响应。`query` 中的数组按同名参数多次传递。示例中的编号、密码和防伪值都是占位内容。实际调用由浏览器携带同源 Cookie，写入前按[注册示例](调用示例.md#注册和恢复登录)取得防伪值。
- [错误正文](examples/errors.json)按 HTTP 状态码列出统一错误结构。参数问题可附 `details`，版本冲突可附 `current_version`。同一 HTTP 状态可能有不同业务错误码。
- [状态变化](examples/transitions.json)依次展示撤回先提交、批准发生冲突、第二批已入库但同步失败、重新同步成功、本页为空且后面有结果。前两项为一组，中间两项为另一组，最后一项使用独立的搜索快照。

## 实现与验证

联调时先用[调用示例](调用示例.md)核对请求顺序，再按[接口设计说明](接口设计说明.md)区分 HTTP 状态和实际业务状态。需要追查写入结果时，查看[服务与存储的对应关系](../数据库设计/数据库设计.md#接口写入与数据保存)。

[本地检查](../../测试与验证指南.md#本地检查)列出了依赖和校验命令。在业务服务中还要使用不同账号核对访问权限，并模拟网络中断后的重复提交。
