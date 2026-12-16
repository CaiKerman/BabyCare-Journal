# 数据与一致性设计（逻辑模型）

本文件是逻辑实体/关系契约，不是已建数据库。物理 schema、迁移与外键由实现 PR 设计。

## 基本模型

| 实体 | 关键字段/语义 |
|---|---|
| Household | id, timezone(IANA), weather_location, preferences, version |
| Child | id, household_id, display_name, birth_date(本地日期), optional sex for scoped growth chart, profile version |
| Membership | household_id, user_id, role, active, permissions, revoked_at |
| CareShift | child_id, caregiver_id, start_at, end_at, confirmed_by |
| Event | event_id, household_id, child_id, event_type, occurred_at (UTC), occurred_timezone, recorded_at (server), actor_id, source(button/voice/import), payload schema_version, client_idempotency_key, revision, deleted_at, audit |
| SleepInterval | start_event_id, end_event_id nullable, kind(day/night/unknown), phase keyed by configurable routine, soothe_start_event_id nullable, subjective difficulty nullable, unusual flag, derived duration |
| SleepPolicy | child_id, version, stage_key, effective_from, baseline_minutes, reference_duration stats, coefficient, cap, min/max bounds if admin set, reminder_lead, effective nap plan |
| SleepPrediction | anchor_event_id, prediction_version, policy_version, predicted_sleep_at, reminder_at, adjustment, evidence_summary, status |
| SleepRecommendation | sampled intervals, stage, coverage/count, robust summary, suggested change, reason/uncertainty, status, reviewer and effective version |
| SupplementPlan | name, admin/clinician-approved dose and unit, period, schedule/timezone, active version; period unique key |
| SupplementCompletion | plan_id+period_key, amount, actual event, confirmation and conflicts |
| FoodIngredient | name, category, synonyms, form(s), allergen labels, status (untried/observing/tolerated/suspected/restricted/confirmed), restriction_reason & source, revision |
| FoodTrial | ingredient_id, event_id, amount nullable/unit, preparation, observed symptoms and timing, notes, reviewer/status |
| MealPlan | week local date, candidate/published/rejected, revision, evidence URLs, generated_at, approved_by/at, constraints snapshot |
| MealItem | plan_id, local day & meal/nap trigger, ingredient ids/all components, method, texture, duration estimate, source, prepared/served/skipped state |
| VaccineRuleSet | jurisdiction, official/nonprogram source, version/effective date, source URL, checked_at, verified status, product-specific eligibility/dose/interval reference |
| VaccineCandidate / Appointment | dose reference, recommended window/status, scheduled_at nullable, clinic, rule version, admin approval; separate actual record |
| VaccineAdministration | actual date/time, dose, ingredient/product, manufacturer/batch if available, clinic, outcome/notes, record evidence confirmed, links |
| IllnessEpisode | episode_id, household_id, child_id, start_at, end_at nullable, display_label nullable, status(active/recovered), created/revised_by, revision; status and actual recovery require authorized confirmation, not inferred diagnosis |
| HealthObservation | event_id, episode_id nullable, measured numerical value/unit or symptom type/text, measured_at/onset/time, optional method/site, optional status change, notes, severity descriptive only; repeated values are independent events with revision and actor |
| MedicalEncounter | encounter_id, child_id, episode_id nullable, visited_at, institution/department optional, clinician-recorded diagnosis text (optional, distinction from lay notes), clinician instructions optional, followup_at nullable, actor/revision; multiple encounters per episode, routine checkup or unrelated encounters may remain independent |
| MedicalDocument | document_id, household_id, child_id, encounter_id, episode_id derived/consistent, doc_type (medical_record/lab_report/exam/prescription/other), document_date nullable, description nullable, actor, revision, linked_attachment_ids; later-issued results can append to existing encounter |
| MedicationPlan | clinician/admin-provided identity, dose, schedule, active state; administration is separate event; no generated changes |
| HealthMode | child_id, type(normal/unwell/post_vaccine/travel), start/end, scope, reason, approved_by, revision; 独立的经授权特殊状态，不为每个病程重复创建 unwell 实体 |
| Growth / Checkup | time, measured parameter+unit, optional clinician notes/references, checkup appointment/completion, growth chart source version |
| Attachment | attachment_id, household_id, child_id, linked_entity_type/id, media type, original filename sanitized, private storage key, thumbnail key optional, checksum, size, upload status, created_by/at, retention policy, deleted_at; OCR candidates staged only when authorized; no anonymous URL or public bucket |
| EnvironmentalSnapshot | configured location, provider, observation time, retrieved_at, freshness, data values & missing/alerts |
| ReminderRule | type, recipients, local schedule or event trigger, enabled, quiet policy, lead offset, version |
| ReminderJob | rule_version, child_id, anchor (event/appointment/meal period), due UTC, unique dedup key, state, expiry, generation, attempts, cancellation reason |
| DeliveryAttempt / Acknowledgment | job_id+device/channel or user, sent/delivered-if-observed/failed/unconfirmed state, timestamp, dedup, ack/snooze/skip |
| Device / PushSubscription | user, session/device id, capabilities, permission, token encrypted/rotatable; revoke/expire |
| Audit / Outbox | actor/action/resource/revision/time, reason without unnecessary content; transactionally persisted domain change |

Event payload minimal common types: sleep_start, sleep_end, soothe_start, difficulty, milk_feed(amount_ml nullable, prepared_ml optional, kind, duration optional), water, solid_feed(ingredient ids, quantities nullable, eaten estimate), diaper(urine/stool/both, optional shape/color), outdoor_start/end, bath, supplement_taken, medication_taken, temperature, symptom, vaccine_administered, growth, checkup, milestone, note. Actual events distinct from planned/estimated states.

## 首页情境派生契约（R02/R23/R27）

- 当前有效时间使用统一的服务器时间及用户所在家庭时区展示；按 child_id 和家庭授权查询。当前病程为已确认 `status=active`、`start_at <= now` 且未结束的 IllnessEpisode；进行中记录的 `end_at` 为空，已恢复记录必须有获授权者确认的实际结束时间。独立不适状态为经授权开启的 `HealthMode.type=unwell`、已开始且尚未由获授权者确认结束的记录（不因预估结束时间自动失效）。普通/接种后/旅行不得覆盖当前生病模式。
- 派生 `home_mode = illness` 当且仅当存在任一当前病程或有效独立不适状态，否则 `daily`；无法取得有效状态时标记 unknown/stale，不用空响应代替正常。首页快照包含派生模式、当前病程 ID 列表与独立不适来源、状态 revision/生成时间、同步状态以及授权范围内的健康/喂养摘要。模式不是额外持久化的个人 UI 开关，不独立修改，不双写病程与 HealthMode，不由体温阈值/症状推断。
- 创建、明确结束/恢复、重新开启、撤销/修订影响状态的记录均经鉴权和版本/幂等校验；提交后发布状态变化并重算首页与未来有效提醒。结束最后一个病程但存在有效独立不适状态时继续 `illness`，明确显示剩余来源；结束最后来源后回到 `daily`，保留已结束历史。历史已恢复病程补记、不影响当前状态的编辑不触发模式切换，跨午夜不重置。
- 各终端按同一权威快照更新；离线可以基于最后有效快照和本地待同步操作暂显对应布局，必须标记待同步/过期，冲突拒绝静默覆盖；重连按确认状态纠正。喂养、睡眠、排泄及健康事件沿用同一事件账本和统计契约，不因布局切换重建记录或改变日期/实际值。个人快捷配置保持独立，生病布局优先级不持久改写它。

## 时间、同步及统计一致性
- 日期/计划/每周六20点使用家庭 IANA 时区计算，储存 UTC 时间和原始时区；本地日界线计算日报。时间戳使用明确时区；相对语音以采集时间为基准，模糊日期需确认。年龄由本地出生日期和当前本地日期计算，月龄按日历月，不以30天硬除。
- 睡眠/户外为配对区间，开放区间不伪造结束时间；跨日统计按与各日相交的分钟数切分，实际总体时长不重复计算。夜醒和睡眠阶段分类依据管理员配置+人工修订；不能仅因过午夜截断状态。非法重叠需确认/修复，不能静默补全。
- 单个奶量记录区分未知值和0；亲喂无量时不估算进总 mL，统计标注已知奶量与未知记录数。排泄和辅食同样有缺失/覆盖标志；未记录不能当0。统计窗口指出记录不完整。
- 使用 client-generated idempotency key，家庭范围唯一；服务端事务校验 membership、类型及修订版本。重复重试返回原结果；两个不同真实事件不能因近似时间自动去重。识别疑似重复需人工确认。补剂按 plan_id + period uniqueness 防双人竞争；本地待同步不代表对方已知。
- 编辑/撤销保留旧版本与修改人；拒绝 stale revision，显示冲突并让管理员合并/纠正；不无声覆盖。离线队列有本地状态（待发送/同步/冲突/失败），重连重放；删除/修订后重新归算指标和未来提醒，过期任务不回放。
- 多设备使用同步增量游标/轮询或推送，后端权威；缓存不得越权。服务端定时任务对同一 rule+anchor+generation+recipient/channel 去重。管理员变更规则形成版本，历史保留原证据。
- 病程为事件分组，不覆盖实际发生时间；症状、独立体温测量、用药、就医与附件可按权限归属、调整或留空；不能自动合并多个病程。报告按所选病程/时间范围列出原始测量、测量方式（如知）、症状变化及就医记录；遗漏和未知保持显式。图片上传以附件 ID/幂等上传会话识别重试，校验完整性后提交引用；待同步/失败不等同已保存，附件权限沿用家庭+儿童+就医记录检查。删除/修订保留必要审计，支持选择性报告导出；原始医疗材料与导出需私有备份和授权访问。不得将照片内容、医疗编号等写入日志。
- 外部资料/模型输出只存候选和最少必要元数据，医疗来源版本可追溯；备份与导出不泄露其他家庭，真实数据禁止进入 Git/CI。
