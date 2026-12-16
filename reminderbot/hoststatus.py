"""設定網頁的「主機狀態」：記憶體、CPU、架構、硬碟、系統、Oracle 機型。只讀，不改任何東西。

讀的都是 /proc 和標準函式庫，bot 用 jvs 帳號、ProtectSystem=strict 也讀得到。
Oracle 機型從主機內部的 metadata 服務（169.254.169.254）查，查不到就略過。
"""
from __future__ import annotations

import asyncio
import os
import platform
import shutil
from pathlib import Path

import aiohttp

# 跑瀏覽器（Chromium + 遠端畫面）大概要多少總記憶體才夠，含 bot 本身和系統
BROWSER_MIN_MB = 2048


def parse_meminfo(text: str) -> dict:
    """/proc/meminfo → {"total": MB, "available": MB, "swap_total": MB, "swap_free": MB}"""
    vals = {}
    for line in text.splitlines():
        name, _, rest = line.partition(":")
        parts = rest.split()
        if parts and parts[0].isdigit():
            vals[name.strip()] = int(parts[0]) // 1024          # kB → MB
    return {"total": vals.get("MemTotal"), "available": vals.get("MemAvailable"),
            "swap_total": vals.get("SwapTotal"), "swap_free": vals.get("SwapFree")}


def parse_cpuinfo(text: str) -> str:
    """CPU 型號：x86 有 model name；ARM 常常沒有，回空字串。"""
    for line in text.splitlines():
        name, _, val = line.partition(":")
        if name.strip() in ("model name", "Model", "Hardware") and val.strip():
            return val.strip()
    return ""


def parse_os_release(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("PRETTY_NAME="):
            return line.split("=", 1)[1].strip().strip('"')
    return ""


def _read(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def arch_label(machine: str) -> str:
    m = machine.lower()
    if m in ("x86_64", "amd64"):
        return f"{machine}（Intel／AMD）"
    if m in ("aarch64", "arm64"):
        return f"{machine}（ARM，例如 Oracle Ampere A1）"
    return machine


def collect(disk_path: str = ".") -> dict:
    mem = parse_meminfo(_read("/proc/meminfo"))
    try:
        load = os.getloadavg()
    except OSError:
        load = None
    try:
        du = shutil.disk_usage(disk_path)
        disk = {"total": du.total // 2**20, "free": du.free // 2**20, "used": du.used // 2**20}
    except OSError:
        disk = None
    up = _read("/proc/uptime").split()
    rss = None
    for line in _read("/proc/self/status").splitlines():
        if line.startswith("VmRSS:"):
            rss = int(line.split()[1]) // 1024
    return {
        "mem": mem, "cpus": os.cpu_count(), "cpu_model": parse_cpuinfo(_read("/proc/cpuinfo")),
        "machine": platform.machine(), "os": parse_os_release(_read("/etc/os-release")) or platform.platform(),
        "kernel": platform.release(), "python": platform.python_version(), "load": load, "disk": disk,
        "uptime": int(float(up[0])) if up else None, "bot_rss": rss,
    }


async def oracle_shape() -> dict | None:
    """Oracle Cloud 的機型（例如 VM.Standard.E2.1.Micro、VM.Standard.A1.Flex）；不是 Oracle 或查不到回 None。"""
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=2)) as s:
            async with s.get("http://169.254.169.254/opc/v2/instance/",
                             headers={"Authorization": "Bearer Oracle"}) as r:
                if r.status != 200:
                    return None
                d = await r.json(content_type=None)
        cfg = d.get("shapeConfig") or {}
        return {"shape": d.get("shape"), "ocpus": cfg.get("ocpus"), "memory_gb": cfg.get("memoryInGBs"),
                "region": d.get("canonicalRegionName") or d.get("region"), "name": d.get("displayName")}
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, AttributeError):
        return None


def browser_verdict(info: dict) -> tuple[bool, str]:
    """能不能跑瀏覽器連接器：看總記憶體。"""
    total = (info.get("mem") or {}).get("total")
    if not total:
        return False, "看不到記憶體大小，沒辦法判斷。"
    if total >= BROWSER_MIN_MB:
        return True, f"記憶體 {total / 1024:.1f} GB，夠跑瀏覽器連接器。"
    return False, (f"記憶體只有 {total / 1024:.1f} GB，跑不動瀏覽器（Chromium 加遠端畫面至少要 2 GB）。"
                   "建議換成 Oracle 免費的 Ampere A1 機型。")


def text_report(info: dict, shape: dict | None) -> str:
    """一段純文字，方便整段複製貼給別人。"""
    mem, disk = info.get("mem") or {}, info.get("disk") or {}
    lines = []
    if shape:
        lines.append(f"Oracle 機型：{shape.get('shape')}（{shape.get('ocpus')} OCPU、{shape.get('memory_gb')} GB）"
                     f" 區域 {shape.get('region')}")
    lines += [
        f"記憶體：總共 {mem.get('total')} MB，可用 {mem.get('available')} MB；swap {mem.get('swap_total')} MB"
        f"（剩 {mem.get('swap_free')} MB）",
        f"CPU：{info.get('cpus')} 核 {info.get('cpu_model') or ''}".rstrip(),
        f"架構：{info.get('machine')}",
        f"硬碟：總共 {disk.get('total')} MB，剩 {disk.get('free')} MB" if disk else "硬碟：看不到",
        f"系統：{info.get('os')}，核心 {info.get('kernel')}，Python {info.get('python')}",
        f"負載：{' / '.join(f'{x:.2f}' for x in info['load'])}" if info.get("load") else "負載：看不到",
        f"bot 程式用了 {info.get('bot_rss')} MB 記憶體",
        "瀏覽器連接器：" + browser_verdict(info)[1],
    ]
    return "\n".join(lines)
