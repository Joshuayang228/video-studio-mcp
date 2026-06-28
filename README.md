# Video Studio MCP Server

Video Studio MCP lets AI agents call the cloud AI creation service and local content download tools.

## Features

- AI video generation with models such as Sora, Grok, and Veo.
- AI image generation and editing.
- Video content analysis.
- Copywriting/chat helper.
- Douyin/Xiaohongshu download helpers.
- Balance and generation status checks.

## Quick Start

Install dependencies:

```bash
pip install -r requirements.txt
```

Add the server to your MCP config:

```json
{
  "mcpServers": {
    "video-studio": {
      "command": "python",
      "args": ["/path/to/mcp-server/server.py"]
    }
  }
}
```

Then ask your agent to log in:

```text
Login to video-studio with username xxx and password xxx.
```

## Tools

| Tool | Purpose | Costs credits |
| --- | --- | --- |
| `login` | Log in to the cloud service | No |
| `whoami` | Show login and balance status | No |
| `list_models` | List available models and supported params | No |
| `check_balance` | Check remaining credits | No |
| `video_create` | Create an AI video | Yes |
| `video_status` | Poll video generation progress | No |
| `video_download` | Get video download URL | No |
| `image_generate` | Generate an AI image | Yes |
| `image_edit` | Edit a local image | Yes |
| `video_analyze` | Analyze video content | Yes |
| `chat` | Chat/copywriting helper | Yes |
| `download_video` | Download Douyin/Xiaohongshu content locally | No |

## Generation Contract

MCP follows the same client contract as frontend, local backend, and future CLI clients:

- Image requests use OpenAI-style fields such as `model`, `prompt`, `size`, `n`, and reference image inputs.
- Video requests use OpenAI-style fields such as `model`, `prompt`, `size`, `seconds`, and reference image inputs.
- Cloud normalizes those fields into canonical routing params and then applies provider `field_mapping`.

Do not expose provider-only fields like `aspect_ratio`, `image_size`, `input_reference`, or `reference_images` as client payload fields.

## Project Structure

```text
mcp-server/
  server.py
  SKILL.md
  requirements.txt
  .env.example
  output/
  downloads/
```

## License

MIT
