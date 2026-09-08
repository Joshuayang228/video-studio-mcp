# Video Studio MCP 更新指南

## 检查版本

在 MCP 中调用 `check_mcp_update()`，或查看仓库里的 `MCP_VERSION`。云端会
返回最新版本、最低兼容版本、更新地址和更新说明；版本检查不访问数据库。

## 快速更新（推荐）

```bash
cd ~/video-studio-mcp
git pull origin master
python -m pip install -r requirements.txt --upgrade
```

然后重新启动 MCP，或重新打开一个对话窗口。正在运行的 Python 进程不会
自行替换，重启是为了确保新代码和依赖已经加载。

## Skill 文件

如果宿主不会自动读取仓库 Skill 文件，再手动复制：

**Cursor：**
```bash
cp ~/video-studio-mcp/SKILL.md ~/.cursor/skills/video-studio-mcp/SKILL.md
```

**Claude Code：**
```bash
cp ~/video-studio-mcp/SKILL.md ~/.claude/skills/video-studio-mcp/SKILL.md
```

## 发布新版本

1. 修改 `MCP_VERSION`；
2. 更新 README、变更说明和测试；
3. 提交并推送 `master`；
4. 云端设置 `MCP_LATEST_VERSION`、`MCP_MINIMUM_VERSION` 和说明；
5. 用户执行上述更新命令并重启 MCP。

MCP 更新不修改云端数据库，也不上传 token、`.env` 或输出目录。
