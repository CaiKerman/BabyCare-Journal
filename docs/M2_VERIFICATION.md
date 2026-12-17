# M2 同步切片：离线队列与冲突处理（进行中）

状态：M2 进行中。本次只交付“离线同步与冲突”切片；提醒/通知、补剂待办、病程与生病首页、交接尚未实现，不宣称 M2 退出。

## 范围

| 需求 | 已交付 / 边界 |
|---|---|
| R07,R25 | 写入失败（网络中断、超时、响应无效、5xx）进入 localStorage 持久队列；刷新或关闭页面不丢失；恢复在线、启动、可见性变化及前台轮询时自动重放 |
| A05 | 创建复用原 `client_key`，同键重试只产生一条记录；编辑/删除/恢复复用捕获时的 revision，过期 revision 显示冲突且不覆盖服务器记录 |
| A32（同步部分） | 按 household+user+child 隔离队列；离线可继续记录并显示待同步状态；重连后以服务端快照为准；冲突需人工刷新核对/放弃 |

尚未实现：双终端实时增量游标、Service Worker/后台同步、关闭页面期间发送、提醒任务暂停与重算、病程/生病布局、补剂与交接。

## 设计要点

- 队列键：`babycare.sync.v1.<household>.<user>.<child>`；每条包含方法、路径、请求体、幂等键、状态（待发送/失败/冲突）、尝试次数、下次重试时间与可读标签。
- 重放严格按入队顺序执行：创建请求携带原 `client_key`；编辑/删除/恢复携带入队时捕获的 revision，服务端 409 时不覆盖。
- 网络错误/5xx 保留“待发送”并按 5 秒起指数退避（上限 60 秒）；4xx 标记“失败”停止自动重试；409 标记“冲突”停止自动重放。
- 队列横幅逐条显示状态，提供“立即同步”“重试”“放弃”；冲突提供“刷新核对”，确认后放弃该条，服务器已保存内容不受影响。
- 401 仅清空内存状态并保留队列；显式退出登录在确认后清除当前作用域队列。没有 Service Worker，关闭页面期间不发送。

## 验证

自动测试：

```sh
node --check babycare/static/app.js
node tests/frontend_time.test.cjs
node tests/frontend_queue.test.cjs
python -m unittest discover -s tests -v
CHROMIUM_EXECUTABLE=<本机 Chromium/Edge> python -m tests.browser_smoke
```

Chromium 冒烟覆盖（合成家庭、390px 手机模拟）：

1. 拦截创建请求制造失败 → 出现“离线队列 · 1 条记录待同步”；刷新页面后队列仍在；解除拦截后“立即同步”只写入一条 50 mL 饮水记录。
2. 直接保存仍支持撤销/恢复。
3. 离线修改一条饮水记录，另一终端把同一条改为 100 mL；恢复在线后显示“冲突：记录已被修改……”，服务器值保持 100 mL；放弃该条后横幅消失且原记录不变。

## 2026-12-17 本地验证

- 环境：Windows，Python 3.12 隔离虚拟环境；Node.js 24；Chromium 使用本机 Microsoft Edge（`CHROMIUM_EXECUTABLE`）。
- `node --check babycare/static/app.js`、`node tests/frontend_time.test.cjs`、`node tests/frontend_queue.test.cjs` 通过。
- `python -m unittest discover -s tests -v` 21/21 通过（后端幂等/并发/revision 用例未改动）。
- `python -m tests.browser_smoke` 通过：离线创建→刷新后队列仍在→立即同步仅写入一条 50 mL 记录；另一终端修改后，离线修订重放显示冲突且服务器 100 mL 保持不变；撤销/恢复、窄屏与偏好流程回归通过。
- 真实手机、双终端同屏操作、关闭页面期间发送（未实现）仍待验收；不声称 M2 完成。
