"""期間限定：開票回報。讀公視開票網頁背後的 JSON，整理指定縣市的開票率和票數。"""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime

DEFAULT_URL = "https://news.pts.org.tw/projects/2026-election/api/public/election/2026/mayors"


def norm(name: str) -> str:
    return name.strip().replace("台", "臺")


def counties(raw: str) -> list[str]:
    return [norm(x) for x in re.split(r"[,，、/\s]+", raw or "") if x.strip()]


def pick(data: dict, wanted: list[str]) -> list[dict]:
    all_ = data.get("counties", [])
    out = []
    for n in wanted:          # 「台北」「臺北市」都算
        hit = next((c for c in all_ if norm(c.get("name", "")) == n), None) or \
            next((c for c in all_ if norm(c.get("name", "")).startswith(n)), None)
        if hit and hit not in out:
            out.append(hit)
    return out


def finished(rows: list[dict]) -> bool:
    return bool(rows) and all(r.get("tbox_tot") and r.get("tbox_rcv", 0) >= r["tbox_tot"] for r in rows)


def elected(c: dict) -> bool:
    return str(c.get("victor_status") or "none").lower() not in ("none", "", "0", "false")


def yahoo_charts(raw: str) -> dict[str, str]:
    """「臺北市=unnwd,桃園市=thVRm」→ {臺北市: unnwd}（Yahoo 開票專題裡每個縣市一張 Datawrapper 圖表）。"""
    out = {}
    for part in re.split(r"[,，\n]+", raw or ""):
        if "=" in part:
            k, _, v = part.partition("=")
            if k.strip() and v.strip():
                out[norm(k)] = v.strip()
    return out


def dw_version(html: str) -> str | None:
    """https://datawrapper.dwcdn.net/<id>/ 回的是轉址頁，裡面寫著最新版號。"""
    m = re.search(r"dwcdn\.net/[A-Za-z0-9]+/(\d+)/", html)
    return m.group(1) if m else None


def parse_yahoo(text: str) -> list[dict]:
    """Yahoo 的 dataset.csv：候選人、得票數、得票率、當選（只有前幾名）。"""
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        name = (row.get("候選人") or "").strip()
        votes = re.sub(r"[^\d]", "", row.get("得票數") or "")
        if not name or not votes:
            continue
        try:
            rate = float(row.get("得票率") or 0)
        except ValueError:
            rate = 0.0
        won = any((row.get(k) or "").strip() for k in ("當選", "結果"))
        out.append({"name": name, "tks": int(votes), "tks_rate": rate,
                    "victor_status": "elected" if won else "none"})
    return out


def _total(cands: list[dict]) -> int:
    return sum(int(c.get("tks") or 0) for c in cands)


def report(data: dict, wanted: list[str], tz=None, yahoo: dict | None = None) -> str:
    """每個縣市比對中選會（公視）和 Yahoo，票數總和多的為準；開票率只有中選會有。"""
    rows = pick(data, wanted)
    yahoo = yahoo or {}
    try:
        at = datetime.fromisoformat(data.get("record_time", "")).astimezone(tz).strftime("%H:%M")
    except ValueError:
        at = datetime.now(tz).strftime("%H:%M")
    lines = [f"🗳️ 開票進度 {at}" + ("・開票結束" if finished(rows) else "")]
    names = [r["name"] for r in rows] + [n for n in wanted if n not in {norm(r["name"]) for r in rows} and n in yahoo]
    by_name = {norm(r["name"]): r for r in rows}
    for name in names:
        r = by_name.get(norm(name), {})
        pts = r.get("candidates", [])
        yh = yahoo.get(norm(name)) or []
        use_yahoo = _total(yh) > _total(pts)
        cands = yh if use_yahoo else pts
        rcv, tot = int(r.get("tbox_rcv") or 0), int(r.get("tbox_tot") or 0)
        progress = f"中選會開票率 {rcv / tot * 100:.1f}%（{rcv:,}／{tot:,} 所）" if tot else "開票率 不明"
        src = "Yahoo" if use_yahoo else "中選會"
        lines.append(f"\n**{name}**　{progress}\n-# 票數來源：{src}")
        ranked = sorted(cands, key=lambda c: (-float(c.get("tks_rate") or 0), -(c.get("tks") or 0), c.get("cand_no", 0)))
        counted_any = _total(cands) > 0
        for i, c in enumerate(ranked):
            medal = ("🥇 第一名　", "🥈 第二名　")[i] if counted_any and i < 2 else ""   # 還沒開出票就不排名
            mark = " ✅ 當選" if elected(c) else ""
            lines.append(f"{medal}{c['name']}　{int(c.get('tks') or 0):,} 票　{float(c.get('tks_rate') or 0):.2f}%{mark}")
    if not names:
        lines.append("找不到指定的縣市，檢查一下名稱")
    return "\n".join(lines)
