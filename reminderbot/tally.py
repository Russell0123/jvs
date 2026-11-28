"""期間限定：開票回報。讀公視開票網頁背後的 JSON，整理指定縣市的開票率和票數。"""
from __future__ import annotations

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


def report(data: dict, wanted: list[str], tz=None) -> str:
    rows = pick(data, wanted)
    try:
        at = datetime.fromisoformat(data.get("record_time", "")).astimezone(tz).strftime("%H:%M")
    except ValueError:
        at = ""
    lines = [f"🗳️ 開票進度{' ' + at if at else ''}" + ("・開票結束" if finished(rows) else "")]
    for r in rows:
        rcv, tot = int(r.get("tbox_rcv") or 0), int(r.get("tbox_tot") or 0)
        rate = rcv / tot * 100 if tot else 0
        lines.append(f"\n**{r['name']}**　開票率 {rate:.1f}%（{rcv:,}／{tot:,} 所）")
        for c in sorted(r.get("candidates", []), key=lambda c: (-(c.get("tks") or 0), c.get("cand_no", 0))):
            mark = " ✅ 當選" if elected(c) else ""
            lines.append(f"{c['name']}　{int(c.get('tks') or 0):,} 票　{float(c.get('tks_rate') or 0):.2f}%{mark}")
    if not rows:
        lines.append("找不到指定的縣市，檢查一下名稱")
    return "\n".join(lines)
