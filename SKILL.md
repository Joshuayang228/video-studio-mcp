---
name: video-studio-mcp
description: AI 创作助手 MCP — 让 Agent 帮你生视频、生图片、下载抖音/小红书内容、分析视频、写文案。当用户提到"生成视频"、"做图"、"分析视频"、"写文案"、"生成封面"、"查余额"、"下载视频"、"小红书"、"抖音"时使用此 skill。
---

# AI 创作助手 — MCP Skill

通过 `video-studio` MCP Server 连接云端 AI 创作服务 + 本地内容下载能力。

## 首次使用

如果工具返回"未登录"，让用户提供账号密码：

```
login(username, password)
```

登录一次后 token 自动保存。可用 `whoami()` 确认状态。

## 核心原则

1. **先查后做** — 执行生成前，先调 `list_models(service)` 获取可用模型和支持的参数
2. **不要猜参数** — 模型支持的尺寸、时长、积分都从 `list_models` 返回值中读取，绝不硬编码
3. **先确认再执行** — 把模型选择、参数选项展示给用户确认后再生成
4. **生成前查余额** — `check_balance()` 确认积分够用
5. **等待时保持沟通** — 轮询状态时告知用户进度

## 工具列表

### AI 创作（需登录、消耗积分）

| 工具 | 功能 |
|------|------|
| `login(username, password)` | 登录云端 |
| `whoami()` | 查看登录状态和余额 |
| `list_models(service?)` | 查询可用模型+参数（积分/时长/尺寸）。service 可选：video/image/chat/analysis |
| `video_create(prompt, model, seconds?, size?, reference_image_url?, reference_image_path?)` | 创建视频（支持本地图生视频） |
| `video_status(video_id)` | 查询视频生成进度（自动报告结果，触发积分返还） |
| `video_download(video_id)` | 获取视频下载链接 |
| `image_generate(prompt, model?, size?, n?, reference_image_url?, reference_image_path?)` | 生成图片（支持本地图参考） |
| `image_edit(image_path, prompt, model?, size?, n?)` | 编辑/修改本地图片（图生图） |
| `video_analyze(video_url, prompt?)` | 分析视频内容 |
| `chat(message, model?)` | AI 对话（文案/仿写/润色） |
| `check_balance()` | 查询积分余额 |

### 内容下载（本地执行，不消耗积分）

| 工具 | 功能 |
|------|------|
| `download_video(url)` | 下载抖音/小红书视频（无水印）。自动识别平台，下载到本地 |

> 下载的文件保存在 `mcp-server/downloads/` 目录

## 工作流程

### 用户要下载抖音/小红书视频时

```
1. download_video(url=用户的分享链接或文本)
   → 自动识别平台（抖音/小红书）
   → 双链路下载：主链路（iesdouyin 无水印接口）+ yt-dlp 兜底
   → 返回：标题、作者、时长、文件路径
2. 告诉用户下载完成，展示信息
3. 如果用户需要分析 → video_analyze(file_path)
4. 如果用户需要仿写 → 走"分析+仿写"流程
```

支持的链接格式：
- 抖音：`https://v.douyin.com/xxx`、`https://www.douyin.com/video/xxx`
- 小红书：`https://www.xiaohongshu.com/explore/xxx`、`https://xhslink.com/xxx`

### 用户要生成视频时

```
1. list_models(service="video")
   → 拿到所有视频模型及其支持的 时长/尺寸/积分
2. 向用户展示可选项：
   "有以下视频模型可选：
    - sora2：积分100，支持 4/8/12 秒，支持 16:9 和 9:16
    - grok-imagine-video：积分20，支持 6/10/12/16/20 秒，支持多种尺寸
    - ...
    你想用哪个模型？视频多长？横屏还是竖屏？"
3. 用户确认后 → check_balance() 确认积分够
4. video_create(prompt=用户描述, model=选定模型, seconds=选定时长, size=选定尺寸)
5. 告诉用户"视频已提交，正在生成中..."
6. 每 15-20 秒调用 video_status(video_id) 轮询
7. 完成后 video_download(video_id) 给用户下载链接
```

### 用户要生成图片时

```
1. list_models(service="image")
   → 拿到图片模型及其支持的 尺寸/积分
2. 向用户确认：内容描述、尺寸偏好
3. image_generate(prompt=..., model=..., size=从支持列表中选)
4. 图片自动保存到 mcp-server/output/ 目录
5. 把文件路径返回给用户（Agent 可用 ![](path) 展示）
```

### 用户要分析+仿写视频时

```
1. video_analyze(video_url, prompt="请分析视频结构和口播文案，包括：开场钩子、痛点描述、产品介绍、引导话术")
2. 把分析结果展示给用户
3. 问用户想怎么改（换引流词？换痛点？保留风格？）
4. chat("基于以下文案仿写...\n要求：...")
5. 展示仿写结果给用户确认
6. 确认后 → 走视频生成流程
```

### 用户要做"视频翻拍"完整流程时

```
1. download_video(url) → 下载原视频
2. video_analyze(video_path, "分析口播文案和分镜") → 拆解
3. chat("仿写...") → 生成新文案
4. 逐镜头 image_generate() 或 video_create() → 重制内容
5. 汇总所有输出路径给用户
```

### 用户要批量生产时

```
1. 确认痛点方向和数量
2. chat() 生成多条文案变体
3. 展示让用户筛选/修改
4. 逐条 video_create（间隔几秒避免重复拦截）
5. 并行轮询所有视频状态
6. 全部完成后汇总（成功几条、链接列表）
```

## 关键规则

### 参数来源

- **模型名称** → 来自 `list_models()` 返回
- **支持的时长** → 来自 `list_models()` 返回的 `时长` 字段
- **支持的尺寸** → 来自 `list_models()` 返回的 `尺寸` 字段
- **积分消耗** → 来自 `list_models()` 返回的 `积分` 字段
- **不要凭记忆假设参数**，每次都从接口获取最新值

### video_create 参数说明

- `prompt`：视频内容描述，越详细越好（画面、运镜、光线、氛围）
- `model`：从 list_models 获取的模型名
- `seconds`：从 list_models 获取的该模型支持的时长之一
- `size`：从 list_models 获取的该模型支持的尺寸之一（有的是比例如 "16:9"，有的是像素如 "1920x1080"）
- `reference_image_url`：可选，图生视频时的参考图 URL

### image_generate 参数说明

- `prompt`：图片描述
- `model`：从 list_models 获取（默认 gpt-image-2）
- `size`：支持两种方式：
  - 从 list_models 返回的预设尺寸中选（如 `1024x1024`、`2048x2048`）
  - **gpt-image-2 支持任意自定义分辨率**，只需满足：
    - 两边是 **16 的倍数**（如 1280x720 ✅，1280x700 ❌）
    - 最大边 ≤ **3840px**
    - 长短边比例 ≤ **3:1**
    - 总像素在 **655,360 ~ 8,294,400** 之间
  - 常用自定义示例：`1280x720`、`1920x1080`、`720x1280`、`1080x1920`
  - 传 `auto` 让模型自动决定
- `n`：生成数量 1-4
- `reference_image_url`：可选，图生图参考

### download_video 参数说明

- `url`：分享链接或包含链接的文本
- 自动识别平台：抖音→主链路(iesdouyin)+兜底(yt-dlp)；小红书→yt-dlp
- 输出文件到 `mcp-server/downloads/` 目录
- 如果本地没有 yt-dlp，需先 `pip install yt-dlp`

### 轮询策略

- 视频生成后每 **15-20 秒**查询一次状态
- 不要太频繁（服务器有防重保护）
- 超过 5 分钟未完成，提示用户可能需要更长时间
- 如果 status 为 failed，告诉用户失败原因并建议换模型重试

### 失败处理

- 如果模型返回失败 → 建议换模型重试（如 sora2 失败换 grok-imagine-video）
- 如果余额不足 → 告知用户充值
- 如果 token 过期 → 提示重新 login
- 如果下载失败 → 可能需要在浏览器登录抖音/小红书（yt-dlp 读取浏览器 Cookie）

## 图片输出

生成的图片保存在 `mcp-server/output/` 目录下：
- 文件名格式：`img_YYYYMMDD_HHMMSS_序号.png`
- 返回绝对路径，Agent 可直接用 `![](path)` 在对话中展示
- 如果上游返回 URL 而非 base64，则直接返回 URL

## 互联网内容获取（扩展能力）

本工具内置了抖音/小红书下载。如需更多互联网能力（搜Twitter、读Reddit、YouTube字幕），推荐配合 [Agent-Reach](https://github.com/Panniantong/Agent-Reach)（28K Star）：

```
帮我安装 Agent Reach：https://raw.githubusercontent.com/Panniantong/agent-reach/main/docs/install.md
```

Agent-Reach 支持的平台：
- 🌐 网页阅读（Jina Reader，免费）
- 📺 YouTube 字幕提取（yt-dlp）
- 🐦 Twitter/X 搜索+阅读（twitter-cli，Cookie 认证）
- 📺 B站搜索+视频详情（bili-cli）
- 📕 小红书搜索+阅读（OpenCLI/xiaohongshu-mcp）
- 📖 Reddit 搜索+阅读（OpenCLI/rdt-cli）
- 🔍 全网语义搜索（Exa，免费 MCP）
- 📡 RSS 订阅（feedparser）

> 注意：Agent-Reach 是"读内容"的能力层（搜索、阅读），本 skill 的 `download_video` 是"下载媒体文件"，两者互补。

## 配置

`.cursor/mcp.json`：

```json
{
  "mcpServers": {
    "video-studio": {
      "command": "python",
      "args": ["mcp-server/server.py"]
    }
  }
}
```

首次使用在对话中说"登录"即可，无需手动配置 token。

### 依赖

```bash
pip install mcp httpx yt-dlp
```

> yt-dlp 是下载功能的可选依赖。如果只用生成功能，不需要安装。
