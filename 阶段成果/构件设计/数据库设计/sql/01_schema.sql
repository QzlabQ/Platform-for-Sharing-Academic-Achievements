-- ScholarFlow • PostgreSQL 16，使用空白数据库，在建模账号下执行一次。
-- 时间统一传入带时区的值。生成 UUID 使用 PostgreSQL 内置函数。
BEGIN;
CREATE SCHEMA scholar;
SET LOCAL search_path = scholar, pg_catalog;
SET LOCAL TIME ZONE 'UTC';

CREATE TABLE user_account ( -- 平台账号
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 账号编号
 login_name text NOT NULL CHECK (btrim(login_name)<>''), -- 登录名
 credential_ref text NOT NULL, -- 认证凭据的受限引用
 roles text[] NOT NULL DEFAULT '{researcher}' CHECK (cardinality(roles)>0 AND roles <@ ARRAY['researcher','admin','reviewer','collector']), -- 业务角色
 enabled boolean NOT NULL DEFAULT true, -- 账号是否生效
 created_at timestamptz NOT NULL DEFAULT now() -- 注册时间
);
CREATE UNIQUE INDEX account_login ON user_account(lower(btrim(login_name)));

CREATE TABLE institution ( -- 机构
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 平台机构编号
 name text NOT NULL CHECK (btrim(name)<>''), -- 经核对的名称
 country_code text, -- 国家或地区
 parent_id uuid REFERENCES institution CHECK (id<>parent_id), -- 上级机构
 authority_key text UNIQUE, -- 来源名称与官方编号组成的标识
 version bigint NOT NULL DEFAULT 1 CHECK (version>0), -- 公开资料版本
 is_public boolean NOT NULL DEFAULT false -- 已审核且允许公开
);
CREATE INDEX institution_lookup ON institution(lower(name),country_code);
CREATE INDEX institution_tree ON institution(parent_id);
CREATE TABLE institution_alias ( -- 机构别名
 institution_id uuid NOT NULL REFERENCES institution, -- 归属机构
 alias text NOT NULL, -- 原名或历史名称
 source_url text NOT NULL, -- 核验依据
 approved_by uuid REFERENCES user_account, -- 核实人员，未核实留空
 PRIMARY KEY (institution_id,alias)
);
CREATE INDEX alias_lookup ON institution_alias(lower(alias)) WHERE approved_by IS NOT NULL;
CREATE TABLE scholar ( -- 学者
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 学者编号
 name text NOT NULL CHECK (btrim(name)<>''), -- 公开姓名，同名允许
 orcid text UNIQUE CHECK (orcid ~ '^[0-9]{4}(-[0-9]{4}){2}-[0-9]{3}[0-9X]$'), -- 已核实的规范 ORCID
 research_area text, -- 研究方向
 version bigint NOT NULL DEFAULT 1 CHECK (version>0), -- 资料版本
 is_public boolean NOT NULL DEFAULT false -- 已审核且允许公开
);
CREATE INDEX scholar_name ON scholar(lower(name),id);
CREATE TABLE affiliation ( -- 任职经历
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 任职经历编号
 scholar_id uuid NOT NULL REFERENCES scholar, -- 学者
 institution_id uuid NOT NULL REFERENCES institution, -- 任职单位
 start_on date, -- 起始日期
 end_on date, -- 结束日期
 evidence_ref text NOT NULL, -- 任职依据
 CHECK(start_on<=end_on)
);
CREATE INDEX affiliation_person ON affiliation(scholar_id,start_on);
CREATE INDEX affiliation_org ON affiliation(institution_id,scholar_id);

CREATE TABLE domain ( -- 学科领域
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 领域编号
 code text NOT NULL UNIQUE, -- 稳定分类代码
 name text NOT NULL, -- 展示名称
 parent_id uuid REFERENCES domain CHECK(parent_id<>id), -- 上一级领域
 enabled boolean NOT NULL DEFAULT true -- 停用后保留历史记录
);
CREATE INDEX domain_parent ON domain(parent_id,code) WHERE enabled;
CREATE TABLE data_source ( -- 数据来源
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 来源编号
 source_name text NOT NULL UNIQUE, -- 来源名称
 endpoint text NOT NULL, -- 接口或导入说明
 license_note text NOT NULL CHECK (btrim(license_note)<>''), -- 当前使用条件
 verified_at timestamptz, -- 许可核验时间
 enabled boolean NOT NULL DEFAULT false, -- 是否允许采集
 min_interval_ms integer NOT NULL DEFAULT 1000 CHECK (min_interval_ms>=1000), -- 请求最短间隔，毫秒
 CHECK (NOT enabled OR verified_at IS NOT NULL)
);
CREATE TABLE collection_task ( -- 采集任务
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 任务编号
 source_id uuid NOT NULL REFERENCES data_source, -- 登记来源
 created_by uuid REFERENCES user_account, -- 管理员，调度任务留空
 scope jsonb NOT NULL DEFAULT '{}', -- 本次范围、频率与许可快照
 config_version text NOT NULL, -- 配置版本
 request_key text NOT NULL UNIQUE, -- 防止重复创建的请求标识
 state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','running','success','failed','retry','stopped')), -- 当前任务状态
 retry_count smallint NOT NULL DEFAULT 0 CHECK (retry_count BETWEEN 0 AND 3), -- 已重试次数
 checkpoint text, -- 上一次成功保存的读取位置
 lease_id uuid, -- 当前执行权编号
 lease_until timestamptz, -- 执行权到期时间
 next_run_at timestamptz NOT NULL DEFAULT now(), -- 下次可领取时间
 stop_requested boolean NOT NULL DEFAULT false, -- 是否请求停止
 last_error text, -- 最近的失败原因
 created_at timestamptz NOT NULL DEFAULT now(), -- 创建时间
 started_at timestamptz, -- 首次开始时间
 finished_at timestamptz, -- 结束时间
 CHECK ((state='running' AND lease_id IS NOT NULL AND lease_until IS NOT NULL) OR
        (state<>'running' AND lease_id IS NULL AND lease_until IS NULL)),
 CHECK ((state IN ('success','stopped'))=(finished_at IS NOT NULL)),
 UNIQUE(id,source_id)
);
CREATE INDEX task_queue ON collection_task(next_run_at,id) WHERE state IN ('queued','retry');
CREATE UNIQUE INDEX task_source_active ON collection_task(source_id) WHERE state='running';
CREATE INDEX task_source_history ON collection_task(source_id,created_at DESC);
CREATE TABLE processing_batch ( -- 处理批次
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 批次编号
 task_id uuid NOT NULL, -- 所属采集任务
 source_id uuid NOT NULL, -- 由任务限定的来源
 batch_no integer NOT NULL CHECK (batch_no>0), -- 同一任务的顺序号
 start_position text, -- 本批起始位置
 next_position text, -- 保存成功后的读取位置
 committed_at timestamptz NOT NULL DEFAULT now(), -- 本批保存时间
 FOREIGN KEY(task_id,source_id) REFERENCES collection_task(id,source_id),
 UNIQUE(task_id,batch_no), UNIQUE(id,source_id)
);
CREATE TABLE source_record ( -- 来源原件版本
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 一份原件版本的编号
 source_id uuid NOT NULL REFERENCES data_source, -- 登记来源
 source_record_id text CHECK(btrim(source_record_id)<>''), -- 来源侧的稳定编号
 source_url text NOT NULL CHECK(source_url ~ '^https?://[^/[:space:]]+'), -- 原始出处
 collected_at timestamptz NOT NULL, -- 首次读取时间
 last_seen_at timestamptz NOT NULL, -- 最近读取时间
 license_note text NOT NULL CHECK (btrim(license_note)<>''), -- 当时的许可依据
 raw_ref text NOT NULL, -- OBS 原件桶中的版本对象名
 digest text NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'), -- 规范化载荷的 SHA-256
 CHECK(last_seen_at>=collected_at),
 UNIQUE NULLS NOT DISTINCT(source_id,source_record_id,digest),
 UNIQUE(id,source_id)
);
CREATE TABLE processing_entry ( -- 批次处理明细
 batch_id uuid NOT NULL, -- 处理批次
 row_no integer NOT NULL CHECK(row_no>0), -- 批内顺序
 source_id uuid NOT NULL, -- 任务登记来源
 record_id uuid, -- 可识别的原件版本
 raw_ref text NOT NULL, -- 即使拒绝也保留原始输入位置
 result text NOT NULL CHECK(result IN ('accepted','rejected','duplicate','held')), -- 接收、拒绝、重复或暂存
 rule_version text NOT NULL, -- 清洗规则版本
 warnings text[] NOT NULL DEFAULT '{}', -- 质量提醒
 errors text[] NOT NULL DEFAULT '{}', -- 错误原因
 PRIMARY KEY(batch_id,row_no),
 FOREIGN KEY(batch_id,source_id) REFERENCES processing_batch(id,source_id),
 FOREIGN KEY(record_id,source_id) REFERENCES source_record(id,source_id),
 CHECK (result='rejected' OR record_id IS NOT NULL),
 CHECK (result<>'rejected' OR cardinality(errors)>0)
);
CREATE INDEX entry_record ON processing_entry(record_id,batch_id);

CREATE TABLE achievement ( -- 正式成果
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 统一成果编号
 type text NOT NULL CHECK(type IN ('paper','patent','project','award')), -- 论文、专利、项目或获奖
 title varchar(500) NOT NULL CHECK(btrim(title)<>''), -- 展示题名
 title_normalized text NOT NULL CHECK(btrim(title_normalized)<>''), -- 供比较的题名
 year smallint CHECK(year>=1800), -- 成果年份，缺失时留空
 primary_source_id uuid NOT NULL REFERENCES source_record, -- 采用的主要原件
 review_status text NOT NULL DEFAULT 'pending' CHECK(review_status IN ('pending','reviewed','rejected')), -- 审核结论
 visibility text NOT NULL DEFAULT 'private' CHECK(visibility IN ('private','public')), -- 公开范围
 record_version bigint NOT NULL DEFAULT 1 CHECK(record_version>0), -- 正式资料版本
 quality_flags text[] NOT NULL DEFAULT '{}', -- 质量提醒
 classified boolean NOT NULL DEFAULT false, -- 是否已完成领域分类
 updated_at timestamptz NOT NULL DEFAULT now(), -- 最近变更时间
 CHECK (visibility<>'public' OR review_status='reviewed'),
 UNIQUE(id,type)
);
CREATE INDEX achievement_list ON achievement(type,year DESC NULLS LAST,id) WHERE review_status='reviewed' AND visibility='public';
CREATE INDEX achievement_review ON achievement(review_status,updated_at,id);
CREATE INDEX achievement_title ON achievement(substr(title_normalized,1,150),year);
CREATE TABLE achievement_source ( -- 成果与原件的对应
 record_id uuid PRIMARY KEY REFERENCES source_record, -- 原件只能归入一项正式成果
 achievement_id uuid NOT NULL REFERENCES achievement, -- 所属正式成果
 UNIQUE(achievement_id,record_id)
);
ALTER TABLE achievement ADD CONSTRAINT primary_source_link
 FOREIGN KEY(id,primary_source_id) REFERENCES achievement_source(achievement_id,record_id) DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE paper ( -- 论文详情
 achievement_id uuid PRIMARY KEY, -- 继承的成果编号
 type text NOT NULL DEFAULT 'paper' CHECK(type='paper'), -- 固定为论文
 doi text UNIQUE CHECK (doi=lower(doi) AND doi ~ '^10[.][0-9]{4,9}/[^[:space:]]+$'), -- 规范 DOI
 venue text, -- 会议或期刊
 FOREIGN KEY(achievement_id,type) REFERENCES achievement(id,type)
);
CREATE TABLE patent ( -- 专利申请
 achievement_id uuid PRIMARY KEY, -- 继承的成果编号
 type text NOT NULL DEFAULT 'patent' CHECK(type='patent'), -- 固定为专利
 country_code text NOT NULL, -- 国家或地区
 application_no text, -- 申请号
 UNIQUE(country_code,application_no),
 FOREIGN KEY(achievement_id,type) REFERENCES achievement(id,type)
);
CREATE TABLE patent_document ( -- 专利文献
 patent_id uuid NOT NULL REFERENCES patent, -- 所属专利
 kind_code text NOT NULL, -- 文献种类代码
 publication_no text NOT NULL, -- 公布或公告号
 published_on date, -- 公布或公告日
 record_id uuid NOT NULL REFERENCES source_record, -- 原始公开文献
 FOREIGN KEY(patent_id,record_id) REFERENCES achievement_source(achievement_id,record_id) DEFERRABLE INITIALLY DEFERRED,
 PRIMARY KEY(patent_id,kind_code,publication_no)
);
CREATE TABLE research_project ( -- 科研项目详情
 achievement_id uuid PRIMARY KEY, -- 继承的成果编号
 type text NOT NULL DEFAULT 'project' CHECK(type='project'), -- 固定为科研项目
 funder text NOT NULL, -- 资助机构规范名称
 approval_no text, -- 项目批准号
 start_on date, -- 立项日期
 end_on date, -- 结题日期
 CHECK(start_on<=end_on), UNIQUE(funder,approval_no),
 FOREIGN KEY(achievement_id,type) REFERENCES achievement(id,type)
);
CREATE TABLE award ( -- 奖励详情
 achievement_id uuid PRIMARY KEY, -- 继承的成果编号
 type text NOT NULL DEFAULT 'award' CHECK(type='award'), -- 固定为获奖
 issuer text NOT NULL, -- 颁奖机构
 award_year smallint CHECK(award_year>=1800), -- 颁奖年度
 award_no text, -- 奖项编号
 grade text, -- 等级
 UNIQUE(issuer,award_year,award_no),
 FOREIGN KEY(achievement_id,type) REFERENCES achievement(id,type)
);
CREATE TABLE contribution ( -- 成果与学者的参与记录
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 一处署名的稳定编号
 achievement_id uuid NOT NULL REFERENCES achievement, -- 所属成果
 raw_name text NOT NULL CHECK (btrim(raw_name)<>''), -- 原始署名
 position_no integer CHECK(position_no>0), -- 原始次序，未知可空
 roles text[] NOT NULL DEFAULT '{}', -- 该署名承担的职责
 scholar_id uuid REFERENCES scholar, -- 已核实的学者
 confirmed boolean NOT NULL DEFAULT false, -- 是否已确认身份
 CHECK(confirmed=(scholar_id IS NOT NULL)),
 UNIQUE(achievement_id,position_no)
);
CREATE INDEX contribution_scholar ON contribution(scholar_id,achievement_id) WHERE confirmed;
CREATE TABLE contribution_institution ( -- 署名单位
 contribution_id uuid NOT NULL REFERENCES contribution, -- 署名记录
 institution_id uuid NOT NULL REFERENCES institution, -- 原件记载的单位
 PRIMARY KEY(contribution_id,institution_id)
);
CREATE TABLE achievement_institution ( -- 正式成果所属单位
 achievement_id uuid NOT NULL REFERENCES achievement, -- 正式成果
 institution_id uuid NOT NULL REFERENCES institution, -- 已确认的所属单位
 PRIMARY KEY(achievement_id,institution_id)
);
CREATE INDEX institution_works ON achievement_institution(institution_id,achievement_id);
CREATE TABLE domain_assignment ( -- 成果的领域归属
 achievement_id uuid NOT NULL REFERENCES achievement, -- 正式成果
 domain_id uuid NOT NULL REFERENCES domain, -- 领域
 is_primary boolean NOT NULL DEFAULT false, -- 是否作为主领域统计
 confidence numeric(5,4) CHECK(confidence BETWEEN 0 AND 1), -- 推荐结果的可信程度
 reviewer_id uuid REFERENCES user_account, -- 复核人
 evidence text NOT NULL, -- 分类依据
 PRIMARY KEY(achievement_id,domain_id),
 CHECK(NOT is_primary OR reviewer_id IS NOT NULL)
);
CREATE UNIQUE INDEX one_primary_domain ON domain_assignment(achievement_id) WHERE is_primary;
CREATE INDEX domain_works ON domain_assignment(domain_id,achievement_id);

CREATE TABLE scholar_portal ( -- 学者门户
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 门户编号
 scholar_id uuid NOT NULL UNIQUE REFERENCES scholar, -- 一名学者最多一个门户
 owner_id uuid UNIQUE REFERENCES user_account, -- 经批准的管理账号
 field_policy jsonb NOT NULL DEFAULT '{}', -- 个人信息展示设置，默认隐藏
 version bigint NOT NULL DEFAULT 1 CHECK(version>0) -- 门户版本
);
CREATE TABLE portal_item ( -- 门户展示项
 portal_id uuid NOT NULL REFERENCES scholar_portal, -- 门户
 achievement_id uuid NOT NULL REFERENCES achievement, -- 正式成果
 visibility text NOT NULL DEFAULT 'private' CHECK(visibility IN ('private','public')), -- 仅限当前门户
 display_fields jsonb NOT NULL DEFAULT '{}', -- 用户选择的展示内容
 version bigint NOT NULL DEFAULT 1 CHECK(version>0), -- 展示设置版本
 PRIMARY KEY(portal_id,achievement_id)
);
CREATE INDEX item_achievement ON portal_item(achievement_id);
CREATE TABLE claim_application ( -- 认领申请
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 申请编号
 portal_id uuid NOT NULL REFERENCES scholar_portal, -- 申请管理的门户
 applicant_id uuid NOT NULL REFERENCES user_account, -- 提交申请的账号
 state text NOT NULL DEFAULT 'draft' CHECK(state IN ('draft','submitted','verifying','reviewing','approved','rejected','withdrawn')), -- 申请状态
 version bigint NOT NULL DEFAULT 1 CHECK(version>0), -- 并发控制版本
 material_version integer NOT NULL DEFAULT 1 CHECK(material_version>0), -- 当前证明版本
 statement text NOT NULL DEFAULT '', -- 申请说明
 reviewer_id uuid REFERENCES user_account, -- 审核人
 decision_reason text, -- 处理理由
 created_at timestamptz NOT NULL DEFAULT now(), -- 创建时间
 updated_at timestamptz NOT NULL DEFAULT now(), -- 最近变更
 CHECK(state<>'approved' OR reviewer_id IS NOT NULL),
 CHECK(reviewer_id IS DISTINCT FROM applicant_id),
 CHECK(state<>'rejected' OR nullif(btrim(decision_reason),'') IS NOT NULL),
 CHECK(state IN ('draft','withdrawn') OR btrim(statement)<>''),
 UNIQUE(id,applicant_id)
);
CREATE UNIQUE INDEX claim_in_progress ON claim_application(portal_id)
 WHERE state IN ('submitted','verifying','reviewing');
CREATE INDEX claim_by_user ON claim_application(applicant_id,updated_at DESC);
CREATE INDEX claim_review_queue ON claim_application(updated_at,id) WHERE state='reviewing';
CREATE TABLE claim_submission ( -- 申请与补充材料的提交历史
 application_id uuid NOT NULL, -- 申请编号
 applicant_id uuid NOT NULL, -- 申请人
 material_version integer NOT NULL CHECK(material_version>0), -- 证明版本
 request_key text NOT NULL, -- 本次提交的去重标识
 statement text NOT NULL CHECK(btrim(statement)<>''), -- 当时的申请说明
 evidence_refs text[] NOT NULL CHECK(cardinality(evidence_refs)>0 AND array_position(evidence_refs,NULL) IS NULL AND NOT (''=ANY(evidence_refs))), -- 受限证明引用
 submitted_at timestamptz NOT NULL DEFAULT now(), -- 提交时间
 PRIMARY KEY(application_id,material_version),
 UNIQUE(applicant_id,request_key),
 FOREIGN KEY(application_id,applicant_id) REFERENCES claim_application(id,applicant_id)
);
CREATE TABLE correction_request ( -- 纠错与申诉
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 请求编号
 receipt_no uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(), -- 对外回执编号
 request_key text NOT NULL UNIQUE, -- 绑定提交主体的去重标识
 target_type text NOT NULL CHECK(target_type IN ('achievement','scholar','institution','portal','contribution')), -- 目标类型
 target_id uuid NOT NULL, -- 目标编号
 expected_version bigint NOT NULL CHECK(expected_version>0), -- 提交时看到的版本
 reporter_id uuid REFERENCES user_account, -- 匿名举报时留空
 issue_type text NOT NULL, -- 问题类别
 reason text NOT NULL, -- 问题描述
 evidence_ref text NOT NULL, -- 依据
 state text NOT NULL DEFAULT 'submitted' CHECK(state IN ('submitted','processing','accepted','rejected')), -- 办理状态
 handler_id uuid REFERENCES user_account, -- 处理人
 decision_reason text, -- 采纳或驳回依据
 created_at timestamptz NOT NULL DEFAULT now(), -- 受理时间
 CHECK(state NOT IN ('accepted','rejected') OR (handler_id IS NOT NULL AND nullif(btrim(decision_reason),'') IS NOT NULL))
);
CREATE INDEX correction_queue ON correction_request(state,created_at);
CREATE INDEX correction_object ON correction_request(target_type,target_id);
CREATE TABLE match_candidate ( -- 匹配候选
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 候选编号
 entity_type text NOT NULL CHECK(entity_type IN ('achievement','scholar','institution','contribution_scholar')), -- 成果、人员、机构或待核实署名
 left_id uuid NOT NULL, -- 署名匹配时为参与记录
 right_id uuid NOT NULL, -- 署名匹配时为候选学者
 feature_scores jsonb NOT NULL DEFAULT '{}', -- 逐项得分
 score numeric(6,5) CHECK(score BETWEEN 0 AND 1), -- 总分
 evidence_level text NOT NULL, -- 证据强度
 evidence_ref text NOT NULL, -- 证据位置
 algorithm_version text NOT NULL, -- 算法版本
 decision text NOT NULL DEFAULT 'pending' CHECK(decision IN ('pending','accepted','rejected')), -- 人工判断
 reviewer_id uuid REFERENCES user_account, -- 复核人
 batch_id uuid REFERENCES processing_batch, -- 所属批次
 CHECK(left_id<>right_id),
 CHECK(decision='pending' OR reviewer_id IS NOT NULL)
);
CREATE UNIQUE INDEX pending_pair ON match_candidate(entity_type,least(left_id,right_id),greatest(left_id,right_id)) WHERE decision='pending';
CREATE TABLE audit_log ( -- 审计日志与业务操作记录
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 独立事件编号
 request_id uuid NOT NULL, -- 请求编号
 batch_id uuid REFERENCES processing_batch, -- 涉及的批次
 object_type text NOT NULL, -- 业务对象类型
 object_id uuid NOT NULL, -- 对象编号
 operator_id uuid REFERENCES user_account, -- 人工操作者
 system_actor text, -- 后台任务或自动处理身份
 action text NOT NULL, -- 本次操作
 before_ref jsonb, -- 变更前版本或受限引用
 after_ref jsonb, -- 变更后版本或受限引用
 reason text NOT NULL CHECK(btrim(reason)<>''), -- 处理依据
 algorithm_version text, -- 采用的算法版本
 created_at timestamptz NOT NULL DEFAULT now(), -- 记录时间
 CHECK(num_nonnulls(operator_id,system_actor)=1)
);
REVOKE ALL ON audit_log FROM PUBLIC;
CREATE INDEX audit_object ON audit_log(object_type,object_id,created_at DESC);
CREATE INDEX audit_request ON audit_log(request_id);
CREATE INDEX audit_batch ON audit_log(batch_id) WHERE batch_id IS NOT NULL;
CREATE TABLE update_record ( -- 业务对象更新记录
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 更新编号
 entity_type text NOT NULL, -- 对象类型
 entity_id uuid NOT NULL, -- 对象编号
 from_version bigint, -- 原版本，创建时为空
 to_version bigint NOT NULL CHECK(to_version>0), -- 新版本
 audit_id uuid NOT NULL REFERENCES audit_log, -- 本次操作记录
 batch_id uuid REFERENCES processing_batch, -- 自动导入时关联批次
 reason text NOT NULL, -- 更新依据
 changed_at timestamptz NOT NULL DEFAULT now(), -- 更新时间
 CHECK ((from_version IS NULL AND to_version=1) OR (from_version IS NOT NULL AND from_version>0 AND to_version=from_version+1)),
 UNIQUE(entity_type,entity_id,to_version)
);
CREATE TABLE update_source ( -- 修订所依据的原件
 update_id uuid NOT NULL REFERENCES update_record, -- 业务更新
 record_id uuid NOT NULL REFERENCES source_record, -- 原件版本
 PRIMARY KEY(update_id,record_id)
);
CREATE TABLE merge_event ( -- 合并与撤销记录
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 合并事件
 candidate_id uuid NOT NULL UNIQUE REFERENCES match_candidate, -- 人工采纳的候选
 master_id uuid NOT NULL, -- 保留对象
 absorbed_id uuid NOT NULL, -- 被合并对象
 decision_log_id uuid NOT NULL REFERENCES audit_log, -- 合并依据
 before_ref text NOT NULL, -- 合并前资料和关联的受限快照
 provenance jsonb NOT NULL, -- 每项采用值的来源
 algorithm_version text NOT NULL, -- 算法版本
 rollback_log_id uuid REFERENCES audit_log, -- 撤销合并的操作记录
 CHECK(master_id<>absorbed_id)
);
CREATE UNIQUE INDEX merged_once ON merge_event(absorbed_id) WHERE rollback_log_id IS NULL;
CREATE TABLE index_task ( -- 检索同步事项
 update_id uuid PRIMARY KEY REFERENCES update_record, -- 业务版本唯一对应一项索引操作
 action text NOT NULL CHECK(action IN ('upsert','remove')), -- 更新或移除公开文档
 state text NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','running','done','failed','obsolete')), -- 同步状态
 attempts integer NOT NULL DEFAULT 0 CHECK(attempts>=0), -- 已尝试次数
 ready_at timestamptz NOT NULL DEFAULT now(), -- 下次尝试时间
 lease_until timestamptz, -- 本次占用期限
 lease_id uuid, -- 领取编号
 last_error text, -- 最近错误
 CHECK ((state='running' AND num_nonnulls(lease_id,lease_until)=2) OR (state<>'running' AND num_nonnulls(lease_id,lease_until)=0))
);
CREATE INDEX index_queue ON index_task(ready_at,update_id) WHERE state IN ('pending','failed');
CREATE TABLE notification_event ( -- 站内通知事件
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 事件编号
 audit_id uuid NOT NULL REFERENCES audit_log, -- 引发通知的操作
 recipient_id uuid NOT NULL REFERENCES user_account, -- 接收账号
 target_id uuid NOT NULL, -- 业务编号
 status text NOT NULL, -- 通知中的业务状态
 created_at timestamptz NOT NULL DEFAULT now(), -- 通知时间
 read_at timestamptz, -- 站内阅读时间
 UNIQUE(audit_id,recipient_id,target_id)
);
CREATE INDEX notification_inbox ON notification_event(recipient_id,created_at DESC);
CREATE TABLE delivery_attempt ( -- 外部通知投递尝试
 event_id uuid NOT NULL REFERENCES notification_event, -- 站内事件
 channel text NOT NULL, -- 外部发送渠道
 attempt_no smallint NOT NULL CHECK(attempt_no BETWEEN 1 AND 4), -- 首次及至多三次自动重试
 state text NOT NULL CHECK(state IN ('pending','sent','failed')), -- 尝试结果
 scheduled_at timestamptz NOT NULL DEFAULT now(), -- 计划发送时间
 attempted_at timestamptz, -- 实际尝试时间
 error_code text, -- 失败原因
 PRIMARY KEY(event_id,channel,attempt_no)
);
CREATE UNIQUE INDEX delivered_once ON delivery_attempt(event_id,channel) WHERE state='sent';
CREATE INDEX delivery_queue ON delivery_attempt(scheduled_at) WHERE state='pending';
CREATE TABLE search_snapshot ( -- 有效期五分钟的检索记录
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 查询凭据
 entity_type text NOT NULL CHECK(entity_type IN ('achievement','scholar','institution')), -- 查询对象
 query_hash text NOT NULL, -- 规范查询、筛选、排序及访问范围的摘要
 page_size smallint NOT NULL CHECK(page_size BETWEEN 1 AND 100), -- 每页上限
 index_version text NOT NULL, -- 检索目录版本
 candidate_ids uuid[] NOT NULL, -- 按原位置保存的候选编号
 visible_ids uuid[] NOT NULL, -- 初次查询时允许展示的编号
 created_at timestamptz NOT NULL DEFAULT now(), -- 创建时间
 expires_at timestamptz GENERATED ALWAYS AS (((created_at AT TIME ZONE 'UTC') + interval '5 minutes') AT TIME ZONE 'UTC') STORED -- 失效时间
);
CREATE INDEX snapshot_expiry ON search_snapshot(expires_at);
CREATE TABLE cache_epoch ( -- 公开结果的缓存版本
 namespace text PRIMARY KEY CHECK(namespace IN ('tree','public')), -- 分类或公开资料
 version bigint NOT NULL DEFAULT 1 CHECK(version>0) -- 对应范围的当前版本
);
INSERT INTO cache_epoch(namespace) VALUES ('tree'),('public');
COMMENT ON TABLE user_account IS '平台账号';
COMMENT ON COLUMN user_account.id IS '账号编号';
COMMENT ON COLUMN user_account.login_name IS '登录名';
COMMENT ON COLUMN user_account.credential_ref IS '认证凭据的受限引用';
COMMENT ON COLUMN user_account.roles IS '业务角色';
COMMENT ON COLUMN user_account.enabled IS '账号是否生效';
COMMENT ON COLUMN user_account.created_at IS '注册时间';
COMMENT ON TABLE institution IS '机构';
COMMENT ON COLUMN institution.id IS '平台机构编号';
COMMENT ON COLUMN institution.name IS '经核对的名称';
COMMENT ON COLUMN institution.country_code IS '国家或地区';
COMMENT ON COLUMN institution.parent_id IS '上级机构';
COMMENT ON COLUMN institution.authority_key IS '来源名称与官方编号组成的标识';
COMMENT ON COLUMN institution.version IS '公开资料版本';
COMMENT ON COLUMN institution.is_public IS '已审核且允许公开';
COMMENT ON TABLE institution_alias IS '机构别名';
COMMENT ON COLUMN institution_alias.institution_id IS '归属机构';
COMMENT ON COLUMN institution_alias.alias IS '原名或历史名称';
COMMENT ON COLUMN institution_alias.source_url IS '核验依据';
COMMENT ON COLUMN institution_alias.approved_by IS '核实人员，未核实留空';
COMMENT ON TABLE scholar IS '学者';
COMMENT ON COLUMN scholar.id IS '学者编号';
COMMENT ON COLUMN scholar.name IS '公开姓名，同名允许';
COMMENT ON COLUMN scholar.orcid IS '已核实的规范 ORCID';
COMMENT ON COLUMN scholar.research_area IS '研究方向';
COMMENT ON COLUMN scholar.version IS '资料版本';
COMMENT ON COLUMN scholar.is_public IS '已审核且允许公开';
COMMENT ON TABLE affiliation IS '任职经历';
COMMENT ON COLUMN affiliation.id IS '任职经历编号';
COMMENT ON COLUMN affiliation.scholar_id IS '学者';
COMMENT ON COLUMN affiliation.institution_id IS '任职单位';
COMMENT ON COLUMN affiliation.start_on IS '起始日期';
COMMENT ON COLUMN affiliation.end_on IS '结束日期';
COMMENT ON COLUMN affiliation.evidence_ref IS '任职依据';
COMMENT ON TABLE domain IS '学科领域';
COMMENT ON COLUMN domain.id IS '领域编号';
COMMENT ON COLUMN domain.code IS '稳定分类代码';
COMMENT ON COLUMN domain.name IS '展示名称';
COMMENT ON COLUMN domain.parent_id IS '上一级领域';
COMMENT ON COLUMN domain.enabled IS '停用后保留历史记录';
COMMENT ON TABLE data_source IS '数据来源';
COMMENT ON COLUMN data_source.id IS '来源编号';
COMMENT ON COLUMN data_source.source_name IS '来源名称';
COMMENT ON COLUMN data_source.endpoint IS '接口或导入说明';
COMMENT ON COLUMN data_source.license_note IS '当前使用条件';
COMMENT ON COLUMN data_source.verified_at IS '许可核验时间';
COMMENT ON COLUMN data_source.enabled IS '是否允许采集';
COMMENT ON COLUMN data_source.min_interval_ms IS '请求最短间隔，毫秒';
COMMENT ON TABLE collection_task IS '采集任务';
COMMENT ON COLUMN collection_task.id IS '任务编号';
COMMENT ON COLUMN collection_task.source_id IS '登记来源';
COMMENT ON COLUMN collection_task.created_by IS '管理员，调度任务留空';
COMMENT ON COLUMN collection_task.scope IS '本次范围、频率与许可快照';
COMMENT ON COLUMN collection_task.config_version IS '配置版本';
COMMENT ON COLUMN collection_task.request_key IS '防止重复创建的请求标识';
COMMENT ON COLUMN collection_task.state IS '当前任务状态';
COMMENT ON COLUMN collection_task.retry_count IS '已重试次数';
COMMENT ON COLUMN collection_task.checkpoint IS '上一次成功保存的读取位置';
COMMENT ON COLUMN collection_task.lease_id IS '当前执行权编号';
COMMENT ON COLUMN collection_task.lease_until IS '执行权到期时间';
COMMENT ON COLUMN collection_task.next_run_at IS '下次可领取时间';
COMMENT ON COLUMN collection_task.stop_requested IS '是否请求停止';
COMMENT ON COLUMN collection_task.last_error IS '最近的失败原因';
COMMENT ON COLUMN collection_task.created_at IS '创建时间';
COMMENT ON COLUMN collection_task.started_at IS '首次开始时间';
COMMENT ON COLUMN collection_task.finished_at IS '结束时间';
COMMENT ON TABLE processing_batch IS '处理批次';
COMMENT ON COLUMN processing_batch.id IS '批次编号';
COMMENT ON COLUMN processing_batch.task_id IS '所属采集任务';
COMMENT ON COLUMN processing_batch.source_id IS '由任务限定的来源';
COMMENT ON COLUMN processing_batch.batch_no IS '同一任务的顺序号';
COMMENT ON COLUMN processing_batch.start_position IS '本批起始位置';
COMMENT ON COLUMN processing_batch.next_position IS '保存成功后的读取位置';
COMMENT ON COLUMN processing_batch.committed_at IS '本批保存时间';
COMMENT ON TABLE source_record IS '来源原件版本';
COMMENT ON COLUMN source_record.id IS '一份原件版本的编号';
COMMENT ON COLUMN source_record.source_id IS '登记来源';
COMMENT ON COLUMN source_record.source_record_id IS '来源侧的稳定编号';
COMMENT ON COLUMN source_record.source_url IS '原始出处';
COMMENT ON COLUMN source_record.collected_at IS '首次读取时间';
COMMENT ON COLUMN source_record.last_seen_at IS '最近读取时间';
COMMENT ON COLUMN source_record.license_note IS '当时的许可依据';
COMMENT ON COLUMN source_record.raw_ref IS 'OBS 原件桶中的版本对象名';
COMMENT ON COLUMN source_record.digest IS '规范化载荷的 SHA-256';
COMMENT ON TABLE processing_entry IS '批次处理明细';
COMMENT ON COLUMN processing_entry.batch_id IS '处理批次';
COMMENT ON COLUMN processing_entry.row_no IS '批内顺序';
COMMENT ON COLUMN processing_entry.source_id IS '任务登记来源';
COMMENT ON COLUMN processing_entry.record_id IS '可识别的原件版本';
COMMENT ON COLUMN processing_entry.raw_ref IS '即使拒绝也保留原始输入位置';
COMMENT ON COLUMN processing_entry.result IS '接收、拒绝、重复或暂存';
COMMENT ON COLUMN processing_entry.rule_version IS '清洗规则版本';
COMMENT ON COLUMN processing_entry.warnings IS '质量提醒';
COMMENT ON COLUMN processing_entry.errors IS '错误原因';
COMMENT ON TABLE achievement IS '正式成果';
COMMENT ON COLUMN achievement.id IS '统一成果编号';
COMMENT ON COLUMN achievement.type IS '论文、专利、项目或获奖';
COMMENT ON COLUMN achievement.title IS '展示题名';
COMMENT ON COLUMN achievement.title_normalized IS '供比较的题名';
COMMENT ON COLUMN achievement.year IS '成果年份，缺失时留空';
COMMENT ON COLUMN achievement.primary_source_id IS '采用的主要原件';
COMMENT ON COLUMN achievement.review_status IS '审核结论';
COMMENT ON COLUMN achievement.visibility IS '公开范围';
COMMENT ON COLUMN achievement.record_version IS '正式资料版本';
COMMENT ON COLUMN achievement.quality_flags IS '质量提醒';
COMMENT ON COLUMN achievement.classified IS '是否已完成领域分类';
COMMENT ON COLUMN achievement.updated_at IS '最近变更时间';
COMMENT ON TABLE achievement_source IS '成果与原件的对应';
COMMENT ON COLUMN achievement_source.record_id IS '原件只能归入一项正式成果';
COMMENT ON COLUMN achievement_source.achievement_id IS '所属正式成果';
COMMENT ON TABLE paper IS '论文详情';
COMMENT ON COLUMN paper.achievement_id IS '继承的成果编号';
COMMENT ON COLUMN paper.type IS '固定为论文';
COMMENT ON COLUMN paper.doi IS '规范 DOI';
COMMENT ON COLUMN paper.venue IS '会议或期刊';
COMMENT ON TABLE patent IS '专利申请';
COMMENT ON COLUMN patent.achievement_id IS '继承的成果编号';
COMMENT ON COLUMN patent.type IS '固定为专利';
COMMENT ON COLUMN patent.country_code IS '国家或地区';
COMMENT ON COLUMN patent.application_no IS '申请号';
COMMENT ON TABLE patent_document IS '专利文献';
COMMENT ON COLUMN patent_document.patent_id IS '所属专利';
COMMENT ON COLUMN patent_document.kind_code IS '文献种类代码';
COMMENT ON COLUMN patent_document.publication_no IS '公布或公告号';
COMMENT ON COLUMN patent_document.published_on IS '公布或公告日';
COMMENT ON COLUMN patent_document.record_id IS '原始公开文献';
COMMENT ON TABLE research_project IS '科研项目详情';
COMMENT ON COLUMN research_project.achievement_id IS '继承的成果编号';
COMMENT ON COLUMN research_project.type IS '固定为科研项目';
COMMENT ON COLUMN research_project.funder IS '资助机构规范名称';
COMMENT ON COLUMN research_project.approval_no IS '项目批准号';
COMMENT ON COLUMN research_project.start_on IS '立项日期';
COMMENT ON COLUMN research_project.end_on IS '结题日期';
COMMENT ON TABLE award IS '奖励详情';
COMMENT ON COLUMN award.achievement_id IS '继承的成果编号';
COMMENT ON COLUMN award.type IS '固定为获奖';
COMMENT ON COLUMN award.issuer IS '颁奖机构';
COMMENT ON COLUMN award.award_year IS '颁奖年度';
COMMENT ON COLUMN award.award_no IS '奖项编号';
COMMENT ON COLUMN award.grade IS '等级';
COMMENT ON TABLE contribution IS '成果与学者的参与记录';
COMMENT ON COLUMN contribution.id IS '一处署名的稳定编号';
COMMENT ON COLUMN contribution.achievement_id IS '所属成果';
COMMENT ON COLUMN contribution.raw_name IS '原始署名';
COMMENT ON COLUMN contribution.position_no IS '原始次序，未知可空';
COMMENT ON COLUMN contribution.roles IS '该署名承担的职责';
COMMENT ON COLUMN contribution.scholar_id IS '已核实的学者';
COMMENT ON COLUMN contribution.confirmed IS '是否已确认身份';
COMMENT ON TABLE contribution_institution IS '署名单位';
COMMENT ON COLUMN contribution_institution.contribution_id IS '署名记录';
COMMENT ON COLUMN contribution_institution.institution_id IS '原件记载的单位';
COMMENT ON TABLE achievement_institution IS '正式成果所属单位';
COMMENT ON COLUMN achievement_institution.achievement_id IS '正式成果';
COMMENT ON COLUMN achievement_institution.institution_id IS '已确认的所属单位';
COMMENT ON TABLE domain_assignment IS '成果的领域归属';
COMMENT ON COLUMN domain_assignment.achievement_id IS '正式成果';
COMMENT ON COLUMN domain_assignment.domain_id IS '领域';
COMMENT ON COLUMN domain_assignment.is_primary IS '是否作为主领域统计';
COMMENT ON COLUMN domain_assignment.confidence IS '推荐结果的可信程度';
COMMENT ON COLUMN domain_assignment.reviewer_id IS '复核人';
COMMENT ON COLUMN domain_assignment.evidence IS '分类依据';
COMMENT ON TABLE scholar_portal IS '学者门户';
COMMENT ON COLUMN scholar_portal.id IS '门户编号';
COMMENT ON COLUMN scholar_portal.scholar_id IS '一名学者最多一个门户';
COMMENT ON COLUMN scholar_portal.owner_id IS '经批准的管理账号';
COMMENT ON COLUMN scholar_portal.field_policy IS '个人信息展示设置，默认隐藏';
COMMENT ON COLUMN scholar_portal.version IS '门户版本';
COMMENT ON TABLE portal_item IS '门户展示项';
COMMENT ON COLUMN portal_item.portal_id IS '门户';
COMMENT ON COLUMN portal_item.achievement_id IS '正式成果';
COMMENT ON COLUMN portal_item.visibility IS '仅限当前门户';
COMMENT ON COLUMN portal_item.display_fields IS '用户选择的展示内容';
COMMENT ON COLUMN portal_item.version IS '展示设置版本';
COMMENT ON TABLE claim_application IS '认领申请';
COMMENT ON COLUMN claim_application.id IS '申请编号';
COMMENT ON COLUMN claim_application.portal_id IS '申请管理的门户';
COMMENT ON COLUMN claim_application.applicant_id IS '提交申请的账号';
COMMENT ON COLUMN claim_application.state IS '申请状态';
COMMENT ON COLUMN claim_application.version IS '并发控制版本';
COMMENT ON COLUMN claim_application.material_version IS '当前证明版本';
COMMENT ON COLUMN claim_application.statement IS '申请说明';
COMMENT ON COLUMN claim_application.reviewer_id IS '审核人';
COMMENT ON COLUMN claim_application.decision_reason IS '处理理由';
COMMENT ON COLUMN claim_application.created_at IS '创建时间';
COMMENT ON COLUMN claim_application.updated_at IS '最近变更';
COMMENT ON TABLE claim_submission IS '申请与补充材料的提交历史';
COMMENT ON COLUMN claim_submission.application_id IS '申请编号';
COMMENT ON COLUMN claim_submission.applicant_id IS '申请人';
COMMENT ON COLUMN claim_submission.material_version IS '证明版本';
COMMENT ON COLUMN claim_submission.request_key IS '本次提交的去重标识';
COMMENT ON COLUMN claim_submission.statement IS '当时的申请说明';
COMMENT ON COLUMN claim_submission.evidence_refs IS '受限证明引用';
COMMENT ON COLUMN claim_submission.submitted_at IS '提交时间';
COMMENT ON TABLE correction_request IS '纠错与申诉';
COMMENT ON COLUMN correction_request.id IS '请求编号';
COMMENT ON COLUMN correction_request.receipt_no IS '对外回执编号';
COMMENT ON COLUMN correction_request.request_key IS '绑定提交主体的去重标识';
COMMENT ON COLUMN correction_request.target_type IS '目标类型';
COMMENT ON COLUMN correction_request.target_id IS '目标编号';
COMMENT ON COLUMN correction_request.expected_version IS '提交时看到的版本';
COMMENT ON COLUMN correction_request.reporter_id IS '匿名举报时留空';
COMMENT ON COLUMN correction_request.issue_type IS '问题类别';
COMMENT ON COLUMN correction_request.reason IS '问题描述';
COMMENT ON COLUMN correction_request.evidence_ref IS '依据';
COMMENT ON COLUMN correction_request.state IS '办理状态';
COMMENT ON COLUMN correction_request.handler_id IS '处理人';
COMMENT ON COLUMN correction_request.decision_reason IS '采纳或驳回依据';
COMMENT ON COLUMN correction_request.created_at IS '受理时间';
COMMENT ON TABLE match_candidate IS '匹配候选';
COMMENT ON COLUMN match_candidate.id IS '候选编号';
COMMENT ON COLUMN match_candidate.entity_type IS '成果、人员、机构或待核实署名';
COMMENT ON COLUMN match_candidate.left_id IS '署名匹配时为参与记录';
COMMENT ON COLUMN match_candidate.right_id IS '署名匹配时为候选学者';
COMMENT ON COLUMN match_candidate.feature_scores IS '逐项得分';
COMMENT ON COLUMN match_candidate.score IS '总分';
COMMENT ON COLUMN match_candidate.evidence_level IS '证据强度';
COMMENT ON COLUMN match_candidate.evidence_ref IS '证据位置';
COMMENT ON COLUMN match_candidate.algorithm_version IS '算法版本';
COMMENT ON COLUMN match_candidate.decision IS '人工判断';
COMMENT ON COLUMN match_candidate.reviewer_id IS '复核人';
COMMENT ON COLUMN match_candidate.batch_id IS '所属批次';
COMMENT ON TABLE audit_log IS '审计日志与业务操作记录';
COMMENT ON COLUMN audit_log.id IS '独立事件编号';
COMMENT ON COLUMN audit_log.request_id IS '请求编号';
COMMENT ON COLUMN audit_log.batch_id IS '涉及的批次';
COMMENT ON COLUMN audit_log.object_type IS '业务对象类型';
COMMENT ON COLUMN audit_log.object_id IS '对象编号';
COMMENT ON COLUMN audit_log.operator_id IS '人工操作者';
COMMENT ON COLUMN audit_log.system_actor IS '后台任务或自动处理身份';
COMMENT ON COLUMN audit_log.action IS '本次操作';
COMMENT ON COLUMN audit_log.before_ref IS '变更前版本或受限引用';
COMMENT ON COLUMN audit_log.after_ref IS '变更后版本或受限引用';
COMMENT ON COLUMN audit_log.reason IS '处理依据';
COMMENT ON COLUMN audit_log.algorithm_version IS '采用的算法版本';
COMMENT ON COLUMN audit_log.created_at IS '记录时间';
COMMENT ON TABLE update_record IS '业务对象更新记录';
COMMENT ON COLUMN update_record.id IS '更新编号';
COMMENT ON COLUMN update_record.entity_type IS '对象类型';
COMMENT ON COLUMN update_record.entity_id IS '对象编号';
COMMENT ON COLUMN update_record.from_version IS '原版本，创建时为空';
COMMENT ON COLUMN update_record.to_version IS '新版本';
COMMENT ON COLUMN update_record.audit_id IS '本次操作记录';
COMMENT ON COLUMN update_record.batch_id IS '自动导入时关联批次';
COMMENT ON COLUMN update_record.reason IS '更新依据';
COMMENT ON COLUMN update_record.changed_at IS '更新时间';
COMMENT ON TABLE update_source IS '修订所依据的原件';
COMMENT ON COLUMN update_source.update_id IS '业务更新';
COMMENT ON COLUMN update_source.record_id IS '原件版本';
COMMENT ON TABLE merge_event IS '合并与撤销记录';
COMMENT ON COLUMN merge_event.id IS '合并事件';
COMMENT ON COLUMN merge_event.candidate_id IS '人工采纳的候选';
COMMENT ON COLUMN merge_event.master_id IS '保留对象';
COMMENT ON COLUMN merge_event.absorbed_id IS '被合并对象';
COMMENT ON COLUMN merge_event.decision_log_id IS '合并依据';
COMMENT ON COLUMN merge_event.before_ref IS '合并前资料和关联的受限快照';
COMMENT ON COLUMN merge_event.provenance IS '每项采用值的来源';
COMMENT ON COLUMN merge_event.algorithm_version IS '算法版本';
COMMENT ON COLUMN merge_event.rollback_log_id IS '撤销合并的操作记录';
COMMENT ON TABLE index_task IS '检索同步事项';
COMMENT ON COLUMN index_task.update_id IS '业务版本唯一对应一项索引操作';
COMMENT ON COLUMN index_task.action IS '更新或移除公开文档';
COMMENT ON COLUMN index_task.state IS '同步状态';
COMMENT ON COLUMN index_task.attempts IS '已尝试次数';
COMMENT ON COLUMN index_task.ready_at IS '下次尝试时间';
COMMENT ON COLUMN index_task.lease_until IS '本次占用期限';
COMMENT ON COLUMN index_task.lease_id IS '领取编号';
COMMENT ON COLUMN index_task.last_error IS '最近错误';
COMMENT ON TABLE notification_event IS '站内通知事件';
COMMENT ON COLUMN notification_event.id IS '事件编号';
COMMENT ON COLUMN notification_event.audit_id IS '引发通知的操作';
COMMENT ON COLUMN notification_event.recipient_id IS '接收账号';
COMMENT ON COLUMN notification_event.target_id IS '业务编号';
COMMENT ON COLUMN notification_event.status IS '通知中的业务状态';
COMMENT ON COLUMN notification_event.created_at IS '通知时间';
COMMENT ON COLUMN notification_event.read_at IS '站内阅读时间';
COMMENT ON TABLE delivery_attempt IS '外部通知投递尝试';
COMMENT ON COLUMN delivery_attempt.event_id IS '站内事件';
COMMENT ON COLUMN delivery_attempt.channel IS '外部发送渠道';
COMMENT ON COLUMN delivery_attempt.attempt_no IS '首次及至多三次自动重试';
COMMENT ON COLUMN delivery_attempt.state IS '尝试结果';
COMMENT ON COLUMN delivery_attempt.scheduled_at IS '计划发送时间';
COMMENT ON COLUMN delivery_attempt.attempted_at IS '实际尝试时间';
COMMENT ON COLUMN delivery_attempt.error_code IS '失败原因';
COMMENT ON TABLE search_snapshot IS '有效期五分钟的检索记录';
COMMENT ON COLUMN search_snapshot.id IS '查询凭据';
COMMENT ON COLUMN search_snapshot.entity_type IS '查询对象';
COMMENT ON COLUMN search_snapshot.query_hash IS '规范查询、筛选、排序及访问范围的摘要';
COMMENT ON COLUMN search_snapshot.page_size IS '每页上限';
COMMENT ON COLUMN search_snapshot.index_version IS '检索目录版本';
COMMENT ON COLUMN search_snapshot.candidate_ids IS '按原位置保存的候选编号';
COMMENT ON COLUMN search_snapshot.visible_ids IS '初次查询时允许展示的编号';
COMMENT ON COLUMN search_snapshot.created_at IS '创建时间';
COMMENT ON COLUMN search_snapshot.expires_at IS '失效时间';
COMMENT ON TABLE cache_epoch IS '公开结果的缓存版本';
COMMENT ON COLUMN cache_epoch.namespace IS '分类或公开资料';
COMMENT ON COLUMN cache_epoch.version IS '对应范围的当前版本';
COMMIT;

