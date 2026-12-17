# 模块边界与技术架构

状态：M0 设计基线，M1 候选已按 [ADR-0001](adr/0001-m1-technology.md) 实现核心记录；其余模块仍为设计。首版优先模块化单体，不为单家庭过早引入微服务；前后端逻辑明确分层，独立可测试。

## 逻辑结构
```
家庭设备（PWA / 手机浏览器 / 管理端）
  ├─ 界面、表单、可选语音录制、离线队列、通知订阅
  └─ HTTPS API（认证、角色、同步、版本与幂等）
      ├─ 家庭 / 事件账本 / 计划与档案
      ├─ 睡眠计算 / 指标统计 / 食谱与疫苗
      ├─ 提醒规则 + 持久任务调度 + 送达日志
      ├─ 外部能力适配器（ASR/TTS/LLM/Search/Weather）
      └─ 数据库 + 私有附件存储 + 备份
```

| 模块 | 职责 | 输入 / 输出 | 需求 |
|---|---|---|---|
| Identity | 家庭、儿童、成员、授权、当前照料人 | token/session → household-scoped context；交接事件 | R01 |
| EventLedger | 事件创建/修订、撤销、校验、时间轴、配对状态、同步 | typed event + client idempotency key → versioned canonical event | R03–R07,R25 |
| CareDashboard | 聚合当前睡/醒、奶量、健康病程/摘要、今日待办及天气；依据确定性 Health context 派生首页模式及布局优先级，不修改事件或个人快捷配置 | event snapshot + versioned health context + reminder state → daily/illness or unknown/stale dashboard snapshot | R02,R23,R27 |
| Speech | 录音/ASR/解析候选、确认协议 | audio/text → validated candidate[]；确认后走 EventLedger | R08 |
| Sleep | 睡眠区间、阶段编号、窗口、修正、学习建议及批准版本 | verified events + policy version → prediction + evidence | R09–R11 |
| Supplement | 周期任务、剂量记录、重复保护 | configured regimen + period key → completion | R12 |
| Food | 食物档案、观察、限制、已发布菜单、餐准备 | catalog + approved meal plan → menu/prep state | R05,R13–R15 |
| Weather | 地区配置、天气与环境缓存、过期/风险标识 | city/provider → timestamped environmental snapshot | R16 |
| Vaccine | 版本化规则、接种史、预约、证件OCR候选 | location+age+history+official rule → candidate schedule | R17–R18 |
| Health | 病程生命周期与归属、独立测温和症状时序、就医档案/医疗附件关系、医嘱/特殊状态、紧急卡、成长体检；以授权、已确认的当前病程/独立不适状态为权威，向首页及提醒/睡眠提供统一健康上下文 | events + episodes + authorized health modes + encounters + attachment references → versioned health timeline/context + tasks | R19–R20,R23,R27–R28 |
| PrivateMedia | 家庭授权的医疗照片/其他媒体上传、文件校验、存储、缩略图预览/下载、上传恢复、备份与清理 | authenticated upload + entity reference → private attachment id/status; no public URLs | R20,R25,R28 |
| Analytics | 可靠区间统计、时间分布、关联、病程体温时序及就医报告与选择性附件导出 | ledger + coverage + authorized clinical records → metrics/plots/reports | R21–R22,R27–R28 |
| Reminder | 唯一可信调度、计划/事件触发、去重、取消重排、通知路由 | rule + versioned trigger → persisted job/attempt/ack | R11–R12,R14–R18,R24 |
| Admin & Ops | 配置、密钥管理、备份、可观测性、数据恢复 | admin policy → versioned config / audit | R25–R26 |

模块不得直接跨边界随意修改数据：例如 Sleep 修改预测不修改实际睡眠，提醒确认不自动写实际喂奶/接种，语音和 OCR 不绕过正常业务校验。

Health 负责提交及发布病程/特殊状态变更；CareDashboard 接收最新版本并按 R02/R23/R27 的派生契约自动重排同一首页，前端不得自行根据测温、症状、日期或 AI 输出判定生病/恢复，也不得将首页模式另作权威存储。服务端权威状态变更同时通知同步、Reminder 和 Sleep，统一应用特殊照护规则；恢复后重算有效未来任务而不补发过期提醒。加载/离线/冲突时显示缓存与待确认状态。

## 技术选型方向（暂定）
- 移动端响应式 PWA，HTML/CSS/JS/TypeScript；具体 UI 框架由 M1 ADR 确认。Service Worker 离线缓存应用壳及本地队列，设备撤销访问后清理敏感缓存；不得在共享设备长期残留完整健康档案。
- 后端建议 Python (FastAPI) 或等效轻量框架，关系数据库（单家庭可优先 SQLite WAL，验证多写者和可靠备份；增长时评估 PostgreSQL）；持久任务与业务事务/幂等配合，不只在浏览器中 setTimeout。
- 服务端集成接口：/auth、/households、/children、/events、/sync、/plans、/sleep/predictions、/sleep/recommendations、/food、/menus、/supplements、/vaccines、/health、/health/episodes、/health/encounters、/attachments、/reminders、/weather、/analytics、/exports；最终 HTTP 路由及 schema M1/Mx 确定。均按家庭授权、版本校验和输入验证；禁止将实际隐私写在 URL/query 日志。
- 事件修改/审批应通过事务保存记录及 outbox，再由调度和统计消费者更新；后台重启恢复 jobs，任务采用 at-least-once 处理与业务幂等。
- ASR/LLM/TTS/search/weather 抽象接口，管理员配置供应商、超时、预算、降级；API key 仅服务端 secret，离线开发用 mock。LLM 只能输出候选结构，不能自行调用写入/诊疗动作。
- 目标：中国大陆家庭常用Android/iOS浏览器；M1 实测 PWA、录音权限、前台语音、后台推送、锁屏通知、方言。若后台自动语音不可行，明确限制，用系统通知；需要原生端时单独决策，不承诺锁屏自动播报。
- VPS 自托管方向：HTTPS 反代、最小开放端口、认证会话、速率限制、防 CSRF/XSS、CSP 与安全 Cookie、授权隔离、私有附件、加密备份和恢复演练；不默认公网匿名访问，不部署到真实服务器直到用户批准。开发测试使用合成数据。
- 可观测性：模块健康、任务延迟/失败/重复、天气/数据源刷新、ASR失败率；日志仅脱敏ID和错误类别，禁止内容/音频/密钥。健康数据导出、删除和备份访问仅授权管理员且审计。

## 架构验收决策
M1 冻结 DB/框架、部署/备份方案、手机实测矩阵、音频与通知权限模型、数据保留策略、认证及同步协议。选择后更新本文件，说明取舍。后续模块通过契约测试和合成 fixture 落地。
