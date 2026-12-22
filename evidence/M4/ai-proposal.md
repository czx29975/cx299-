# M4 方案（AI 自拟，待人工复核）

- `notify_tasks.capability()` 增加 `voice`（`notify.voice_ready()`）；`/api/capabilities` 聚合为 `channels/delivery_mode/notice`，全部未配置时 `delivery_mode=inapp_only`。
- 前端：`family.js`、`console.js` 初始化调用 `/api/capabilities`，在 `<main>` 顶部插入黄色「通知能力受限」横幅；`elder.js` 重写 `fireSOS()`：
  - 先判 `navigator.onLine === false` → 不出请求，提示没发出去；
  - `API.post('/api/sos')` 抛错或无 `alert_id` → 提示没发出去，不显示成功；
  - 成功弹窗按 `r.delivery.channels` 列出未接入的通道，并说明「是否有人接单以工单状态为准」，去掉「已经在叫人」「都收到了」。
- 结案：`family.js` 改用 `modalForm` 要求填写处理结果（`result`）；`console.js` 结案弹窗改为必填 textarea；不再默认发送「已确认安全」。
- 文案清理：`duty.py`（事件「已通知家属」→「给家属的留言（仅系统内可见）」，规则结案语去掉「通知家属」；`notified` 列表改名 idle→ message 语义）、`notify.py` 短信日志默认值「已送达」→「网关返回成功（不代表对方已读）」、`ai.py` 症状回复不再说「也告诉家属了」、SOS 回复说明通道未接入。
- 测试 4 项：能力接口、SOS 投递仅 inapp 且无虚报文案 + elder.js 静态检查、AI 回复与数据库一致、全 app 代码禁用无依据文案（否定语境豁免）。
