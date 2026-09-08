---
name: video-studio-mcp
description: AI creation assistant MCP for generating videos/images, downloading Douyin/Xiaohongshu content, analyzing videos, and writing copy.
---

# Video Studio MCP Skill

Use the `video-studio` MCP server to call the cloud AI creation service and local download tools.

## Core Rules

1. Query before generating: call `list_models(service)` before `video_create` or `image_generate`.
2. Never guess model params: use the supported durations and costs returned by `list_models`. Image sizes use the generic pixel contract below rather than a model preset allowlist.
3. Confirm choices before spending credits.
4. Check balance before generation with `check_balance()`.
5. Poll video jobs calmly and report progress.
6. After a billed tool returns, show the `计费回执` to the user. It reports the cloud settlement/refund state and a current balance snapshot.
7. Do not claim an exact per-request balance when multiple calls are concurrent; use the cloud credit history for reconciliation.

## Version behavior

MCP version is sent as `X-MCP-Version` on every cloud request. Use
`check_mcp_update()` when the user asks about updates; it is read-only and does
not modify files. After `git pull` and dependency installation, restart the MCP
process or open a new agent session.

## Billing behavior

MCP does not deduct credits locally. The cloud API does it atomically:

- proxy generation calls reserve credits before trying routes;
- clear success settles the reservation;
- clear terminal failure refunds the reservation;
- uncertain upstream outcomes are not auto-refunded and require reconciliation;
- video creation is initially pre-charged and is settled or refunded when `video_status` reaches a terminal state;
- `video_analyze` uses `/api/dispatch/request` and `/api/dispatch/report`.

MCP reads:

- `GET /api/credits/costs` for the applicable pricing rule;
- `GET /api/credits/balance` for the post-call balance receipt;
- `GET /api/credits/history` only when exact ledger reconciliation is needed.

## API Style

Generation tools use OpenAI/New API style fields:

- Image: `model`, `prompt`, `size`, `n`, optional reference image inputs.
- Video: `model`, `prompt`, `size`, `seconds`, and optional `input_reference`.
- Image: `model`, `prompt`, `size`, `n`, and optional `images` for reference-image generation. The same endpoint selects text-to-image or image-to-image based on whether references are present.
- Image `size` accepts `auto` or any `宽x高` pixel size whose dimensions are 16-aligned and no larger than 4096x4096. Common ratio aliases are normalized locally; named `2K`/`4K` values are not sent as public parameters.
- Local reference images are compressed without touching the original. Alpha images stay PNG; opaque images use JPEG. The prepared payload is capped at 7 MiB and 4096 px longest edge.

MCP convenience arguments such as `reference_image_url` and `reference_image_path` are converted internally to the public fields above. Do not send removed client fields such as `aspect_ratio`, `resolution`, `image_size`, `reference_image`, `reference_images`, or `metadata`.

## Tools

| Tool | Purpose |
| --- | --- |
| `login(username, password)` | Log in to the cloud service |
| `whoami()` | Show account and balance status |
| `list_models(service?)` | List available models and supported params; `service` can be `video`, `image`, `chat`, or `analysis` |
| `check_balance()` | Check remaining credits |
| `check_mcp_update()` | Check MCP version and update policy |
| `video_create(prompt, model, seconds?, size?, reference_image_url?, reference_image_path?)` | Create a video; reference arguments map to `input_reference`; response includes a pending billing receipt |
| `video_status(video_id)` | Poll video status and settle/report the video ticket at terminal state |
| `video_download(video_id)` | Get the generated video download URL |
| `image_generate(prompt, model?, size?, n?, reference_image_url?, reference_image_path?, reference_image_urls?, reference_image_paths?)` | Unified image generation/editing; omit references for text-to-image or pass up to 9 references |
| `video_analyze(video_url, prompt?)` | Analyze a video through dispatch request/report; response includes a billing receipt |
| `chat(message, model?)` | Chat/copywriting helper; response includes a billing receipt |
| `download_video(url)` | Download a Douyin/Xiaohongshu video locally |

## Safety and privacy

- Never expose access tokens, refresh tokens, API keys, or passwords.
- Never access or modify the cloud SQLite database from MCP.
- Never upload `cloud/data` or `.env` during deployment.
- A live integration test spends credits; ask for explicit confirmation before running it.
