"""Safe one-command updater for Video Studio MCP.

Usage: python update.py --check | python update.py --apply
The script only updates this Git checkout and its Python dependencies; it never
writes cloud data, credentials, or output files.
"""
from __future__ import annotations
import argparse, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REMOTE = "origin"
REPO = "https://github.com/Joshuayang228/video-studio-mcp.git"

def run(*args: str, check=True) -> str:
    return subprocess.run(args, cwd=ROOT, text=True, capture_output=True, check=check).stdout.strip()

def version(tag: str):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", tag.strip())
    return tuple(map(int, m.groups())) if m else None

def tags():
    run("git", "remote", "set-url", REMOTE, REPO)
    run("git", "fetch", REMOTE, "--tags", "--quiet")
    values = run("git", "tag", "--list", "v*", "--sort=-v:refname").splitlines()
    return sorted(((version(v), v) for v in values if version(v)), reverse=True)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="apply the newest stable tag")
    parser.add_argument("--check", action="store_true", help="check the newest stable tag (default)")
    args = parser.parse_args()
    current = version((ROOT / "VERSION").read_text(encoding="utf-8").strip())
    if current is None:
        raise SystemExit("当前 VERSION 不是 x.y.z 格式")
    available_tags = tags()
    latest = available_tags[0] if available_tags else (current, "")
    print(f"当前版本: {'.'.join(map(str, current))}")
    print(f"最新版本: {latest[1].lstrip('v') or '.'.join(map(str, current))}")
    if not args.apply:
        print("状态: " + ("有可用更新" if latest[0] > current else "已是最新版本"))
        return
    if latest[0] <= current:
        print("无需更新")
        return
    if run("git", "status", "--porcelain"):
        raise SystemExit("工作区有未提交修改，请先处理后再更新")
    head = run("git", "rev-parse", "HEAD")
    run("git", "merge", "--ff-only", f"{REMOTE}/{latest[1]}")
    try:
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], cwd=ROOT, check=True)
    except subprocess.CalledProcessError:
        print(f"代码已更新到 {latest[1]}，但依赖安装失败；请重试 pip install -r requirements.txt", file=sys.stderr)
        print(f"如需回滚代码: git reset --hard {head}", file=sys.stderr)
        raise SystemExit(2)
    print(f"更新完成: {latest[1]}。请重启 MCP 或重新打开会话。")

if __name__ == "__main__":
    main()
