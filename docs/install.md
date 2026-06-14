# Video Studio MCP 安装指南

请按以下步骤为用户安装 Video Studio MCP Server。

## 步骤 1：下载代码

```bash
cd ~
git clone https://github.com/Joshuayang228/video-studio-mcp.git
```

如果已经存在则更新：

```bash
cd ~/video-studio-mcp && git pull
```

## 步骤 2：安装依赖

```bash
pip install -r ~/video-studio-mcp/requirements.txt
```

需要的包：`mcp[cli]`、`httpx`、`yt-dlp`

## 步骤 3：配置 MCP

根据用户使用的 IDE，写入对应的 MCP 配置文件。

### Cursor

配置文件位置：`~/.cursor/mcp.json`（全局）或项目根目录 `.cursor/mcp.json`

在 `mcpServers` 对象中添加：

```json
{
  "video-studio": {
    "command": "python",
    "args": ["~/video-studio-mcp/server.py"]
  }
}
```

注意：`args` 中的路径请替换为实际的绝对路径（展开 `~`）。

### Claude Code

配置文件位置：`~/.claude/mcp.json`

同样添加上面的配置。

### Windsurf

配置文件位置：`~/.windsurf/mcp.json`

同样添加上面的配置。

## 步骤 4：安装 Skill（可选）

将使用指南复制到 Agent 的 skills 目录：

**Cursor：**
```bash
mkdir -p ~/.cursor/skills/video-studio-mcp
cp ~/video-studio-mcp/SKILL.md ~/.cursor/skills/video-studio-mcp/SKILL.md
```

**Claude Code：**
```bash
mkdir -p ~/.claude/skills/video-studio-mcp
cp ~/video-studio-mcp/SKILL.md ~/.claude/skills/video-studio-mcp/SKILL.md
```

## 步骤 5：验证

告诉用户安装完成，让用户提供账号密码登录：

> "Video Studio MCP 已安装完成！请提供你的账号和密码，我帮你登录。"

登录后使用 `whoami()` 验证连接成功。

## 完成

安装完成后，用户可以在任何对话中直接说：
- "生成一个护肤品视频"
- "帮我下载这个抖音视频"
- "分析一下这个视频的文案"

Agent 会自动调用对应的 MCP 工具。
