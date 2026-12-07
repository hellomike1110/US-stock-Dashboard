"""Read-only sharing helper: LAN URL detection + optional zero-signup HTTPS public tunnel."""

from __future__ import annotations

import json
import os
import re
import select
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path

STATE_FILE = Path("/tmp/tesla_workbench_share_tunnel.json")
URL_PATTERN = re.compile(r"https://[a-zA-Z0-9.-]+\.(?:trycloudflare\.com|lhr\.life|localhost\.run)")


def get_lan_ip() -> str:
    """Return this Mac's local LAN IPv4 address (for same Wi-Fi sharing)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def _is_pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def get_active_tunnel() -> dict | None:
    """Return active public tunnel metadata if still running, else None."""
    if not STATE_FILE.exists():
        return None
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        pid = int(data.get("pid", 0))
        url = str(data.get("url", ""))
        if pid > 0 and url and _is_pid_alive(pid):
            return {"pid": pid, "url": url, "provider": data.get("provider", "ssh")}
    except Exception:
        pass
    STATE_FILE.unlink(missing_ok=True)
    return None


def stop_public_tunnel() -> bool:
    """Stop any running public share tunnel."""
    active = get_active_tunnel()
    if not active:
        return False
    try:
        os.kill(active["pid"], signal.SIGTERM)
    except OSError:
        pass
    STATE_FILE.unlink(missing_ok=True)
    return True


def _find_cloudflared() -> str | None:
    found = shutil.which("cloudflared")
    if found:
        return found
    for cand in (
        Path.home() / ".local" / "bin" / "cloudflared",
        Path("/opt/homebrew/bin/cloudflared"),
        Path("/usr/local/bin/cloudflared"),
    ):
        if cand.exists() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def start_public_tunnel(port: int = 8501, timeout_sec: float = 15.0) -> tuple[str | None, str]:
    """Start a temporary read-only HTTPS tunnel pointing to localhost:<port>.

    Returns (base_url_or_None, status_message).
    """
    existing = get_active_tunnel()
    if existing:
        return existing["url"], f"公网只读分享通道已开启（{existing['provider']}）"

    cf_bin = _find_cloudflared()
    if cf_bin:
        cmd = [
            cf_bin,
            "tunnel",
            "--url",
            f"http://localhost:{port}",
            "--protocol",
            "http2",
            "--no-autoupdate",
        ]
        provider = "cloudflared"
    elif shutil.which("ssh"):
        cmd = [
            "ssh",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "ServerAliveInterval=30",
            "-o", "ConnectTimeout=8",
            "-R", f"80:localhost:{port}",
            "nokey@localhost.run",
        ]
        provider = "localhost.run"
    else:
        return None, "本机未找到可用的公网隧道工具（cloudflared / ssh），请使用下方局域网链接分享。"

    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            start_new_session=True,
        )
    except OSError as exc:
        return None, f"启动公网分享隧道失败：{exc}"

    found_url: str | None = None
    deadline = time.time() + timeout_sec
    assert proc.stdout is not None
    fd = proc.stdout.fileno()

    while time.time() < deadline:
        if proc.poll() is not None:
            break
        remaining = max(0.1, deadline - time.time())
        ready, _, _ = select.select([fd], [], [], min(0.5, remaining))
        if ready:
            line = proc.stdout.readline()
            if not line:
                break
            m = URL_PATTERN.search(line)
            if m:
                found_url = m.group(0)
                break

    if found_url:
        STATE_FILE.write_text(
            json.dumps({"pid": proc.pid, "url": found_url, "provider": provider}),
            encoding="utf-8",
        )
        return found_url, f"已生成公网临时只读链接（通道：{provider}；关闭本机或点击停止分享后链接自动失效）"

    # Clean up failed process
    try:
        proc.terminate()
    except OSError:
        pass
    return None, "公网临时通道连接超时（可能受当前网络限制），可直接使用下方局域网只读链接或稍后重试。"
