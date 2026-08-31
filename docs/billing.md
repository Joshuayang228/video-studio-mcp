# MCP 计费回执

MCP 不直接扣积分，所有账务由云端 API 处理。生成工具调用完成后会附加 `计费回执`。

## 云端接口

- `GET /api/credits/costs`：读取默认和模型级计费规则；
- `GET /api/credits/balance`：读取当前账户余额；
- `GET /api/credits/history`：需要精确核对时查询积分流水；
- `POST /api/dispatch/request` → `POST /api/dispatch/report`：分析等直连服务的预扣和结算/退款。

## 回执语义

- 图片、图像编辑、对话：明确成功时结算，明确失败时由云端退款或不扣费；
- 视频创建：先预扣，`video_status` 到达成功/失败终态时才完成结算或退款；
- 视频分析：MCP 使用 dispatch ticket，完成上游调用后回报 ticket；
- `当前余额` 是调用后的并发快照，多请求同时运行时不能用它单独归因某一次调用。

示例：

```text
计费回执；规则费用=20积分；本次调用已由云端结算；当前余额=80积分。
```

失败但无法确认扣费状态时，MCP 会写明“云端应未扣费或已按失败路径退款”，不要把它解读为确定退款。请用 `check_balance()` 或 `/api/credits/history` 核对。

离线契约测试不消耗积分：

```bash
python test_contract.py
```

## MCP 来源标记

MCP 请求会发送 `X-Client-Source: mcp`。云端调用日志将它保存为 `[client_source=mcp]`，管理后台显示“调用来源：MCP”。该字段只用于观测和统计，可以被伪造，不参与鉴权、路由或计费，也不会转发给上游。
