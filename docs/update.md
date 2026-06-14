# Video Studio MCP 更新指南

请按以下步骤更新 Video Studio MCP Server。

## 步骤 1：拉取最新代码

```bash
cd ~/video-studio-mcp
git pull
```

## 步骤 2：更新依赖

```bash
pip install -r ~/video-studio-mcp/requirements.txt --upgrade
```

## 步骤 3：更新 Skill 文件

**Cursor：**
```bash
cp ~/video-studio-mcp/SKILL.md ~/.cursor/skills/video-studio-mcp/SKILL.md
```

**Claude Code：**
```bash
cp ~/video-studio-mcp/SKILL.md ~/.claude/skills/video-studio-mcp/SKILL.md
```

## 步骤 4：重启 MCP

告诉用户重新打开一个对话窗口（MCP Server 会在新对话时自动重启加载新代码）。

## 完成

告诉用户更新完成，展示主要更新内容（可以通过 `git log --oneline -5` 查看最近提交）。
