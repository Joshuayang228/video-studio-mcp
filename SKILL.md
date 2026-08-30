---
name: video-studio-mcp
description: AI creation assistant MCP for generating videos/images, downloading Douyin/Xiaohongshu content, analyzing videos, and writing copy.
---

# Video Studio MCP Skill

Use the `video-studio` MCP server to call the cloud AI creation service and local download tools.

## Core Rules

1. Query before generating: call `list_models(service)` before `video_create` or `image_generate`.
2. Never guess model params: use the supported sizes, durations, and costs returned by `list_models`.
3. Confirm choices before spending credits.
4. Check balance before generation with `check_balance()`.
5. Poll video jobs calmly and report progress.

## API Style

Generation tools use OpenAI/New API style fields:

- Image: `model`, `prompt`, `size`, `n`, optional reference image inputs.
- Video: `model`, `prompt`, `size`, `seconds`, and optional `input_reference`.
- Image: `model`, `prompt`, `size`, `n`, and optional `images` for reference-image generation.

MCP convenience arguments such as `reference_image_url` and `reference_image_path` are converted internally to the public fields above. Do not send removed client fields such as `aspect_ratio`, `resolution`, `image_size`, `reference_image`, `reference_images`, or `metadata`.

## Tools

| Tool | Purpose |
| --- | --- |
| `login(username, password)` | Log in to the cloud service |
| `whoami()` | Show account and balance status |
| `list_models(service?)` | List models and supported params; `service` can be `video`, `image`, `chat`, or `analysis` |
| `check_balance()` | Check remaining credits |
| `video_create(prompt, model, seconds?, size?, reference_image_url?, reference_image_path?)` | Create a video; reference arguments map to `input_reference` |
| `video_status(video_id)` | Poll video generation status |
| `video_download(video_id)` | Get the generated video download URL |
| `image_generate(prompt, model?, size?, n?, reference_image_url?, reference_image_path?, reference_image_urls?, reference_image_paths?)` | Generate an image with up to 9 references; arguments map to `images` |
| `image_edit(image_path, prompt, model?, size?, n?)` | Edit a local image |
| `video_analyze(video_url, prompt?)` | Analyze video content |
| `chat(message, model?)` | Chat/copywriting helper |
| `download_video(url)` | Download Douyin/Xiaohongshu content locally |

## Video Workflow

```text
1. list_models(service="video")
2. Present available models, sizes, durations, and costs.
3. Confirm model, duration, size, and whether image input is needed.
4. check_balance()
5. video_create(prompt=..., model=..., seconds=..., size=...)
6. Poll with video_status(video_id) every 15-20 seconds.
7. When complete, call video_download(video_id).
```

## Image Workflow

```text
1. list_models(service="image")
2. Present available models, sizes, and costs.
3. Confirm prompt, model, size, image count, and up to 9 reference images when needed.
4. check_balance()
5. image_generate(prompt=..., model=..., size=..., n=...)
6. Return saved local files or URLs.
```

## Download Workflow

Use `download_video(url)` for Douyin/Xiaohongshu links. Downloaded files are saved under `mcp-server/downloads/`.

If `yt-dlp` is missing, install it with:

```bash
pip install yt-dlp
```

## Polling And Failure Handling

- Poll video jobs every 15-20 seconds.
- Avoid excessive polling.
- If a job runs longer than 5 minutes, tell the user it may need more time.
- If a job fails, report the failure reason and suggest trying another model.
- If the token expires, ask the user to log in again.
- If balance is insufficient, ask the user to recharge.

## Output

Generated images are saved under `mcp-server/output/` when the server receives binary/base64 image data. If the upstream returns a URL, return that URL.
