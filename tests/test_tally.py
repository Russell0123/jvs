"""期間限定：開票回報。資料格式照公視開票網頁背後的 JSON（tests/fixture_mayors.json 是開票前抓的真資料）。"""
import copy
import json
from datetime import timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from reminderbot import tally

TZ = timezone(timedelta(hours=8))
DATA = json.loads((Path(__file__).parent / "fixture_mayors.json").read_text(encoding="utf-8"))


def counted(data, name, rcv, votes, elected=None):
    d = copy.deepcopy(data)
    c = next(c for c in d["counties"] if c["name"] == name)
    c["tbox_rcv"] = rcv if rcv is not None else c["tbox_tot"]
    total = sum(votes.values())
    for x in c["candidates"]:
        x["tks"] = votes.get(x["name"], 0)
        x["tks_rate"] = round(x["tks"] / total * 100, 2) if total else 0
        if x["name"] == elected:
            x["victor_status"] = "elected"
    return d


def test_report_counties_and_order():
    d = counted(DATA, "臺北市", 179, {"蔣萬安": 120000, "沈伯洋": 90000, "郭璽": 500})
    text = tally.report(d, tally.counties("台北,桃園市,高雄市"), TZ)
    assert text.startswith("🗳️ 開票進度 16:04")
    assert "**臺北市**　中選會開票率 10.0%（179／1,790 所）" in text
    lines = text.splitlines()
    i = lines.index("**臺北市**　中選會開票率 10.0%（179／1,790 所）")
    assert lines[i + 1] == "-# 票數來源：中選會"
    assert lines[i + 2] == "🥇 第一名　蔣萬安　120,000 票　57.01%" and lines[i + 3].startswith("🥈 第二名　沈伯洋　90,000 票")
    assert not lines[i + 4].startswith("🥉") and "第一名" not in text.split("**桃園市**")[1]   # 沒開出票：不排名
    assert "**桃園市**" in text and "**高雄市**" in text and "宜蘭縣" not in text
    assert "開票結束" not in text


def test_finished_and_elected():
    d = DATA
    for name, votes, win in [("臺北市", {"蔣萬安": 2, "沈伯洋": 1}, "蔣萬安"), ("桃園市", {"張善政": 3}, "張善政"),
                             ("高雄市", {"賴瑞隆": 3}, "賴瑞隆")]:
        d = counted(d, name, None, votes, win)
    wanted = tally.counties("臺北市,桃園市,高雄市")
    assert tally.finished(tally.pick(d, wanted))
    text = tally.report(d, wanted, TZ)
    assert "開票結束" in text and "🥇 第一名　蔣萬安　2 票　66.67% ✅ 當選" in text
    assert not tally.finished(tally.pick(DATA, wanted))


def test_unknown_county():
    assert "找不到指定的縣市" in tally.report(DATA, tally.counties("火星市"), TZ)


async def test_tick_sends_and_stops(monkeypatch):
    from reminderbot import bot as botmod
    from reminderbot.store import MemoryStore
    store = MemoryStore()
    sent = []
    payload = {"data": DATA}

    class Resp:
        async def json(self, content_type=None):
            return payload["data"]

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

    class Session:
        def __init__(self, *a, **k):
            pass

        def get(self, url, headers=None):
            if "datawrapper" in url:
                raise botmod.aiohttp.ClientError("Yahoo 不通")    # 一邊抓不到：照樣用另一邊
            assert url == store.settings()["tally_url"]
            return Resp()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass
    monkeypatch.setattr(botmod.aiohttp, "ClientSession", Session)
    n = iter(range(100, 200))

    async def send(text, **kw):
        sent.append(text)
        return SimpleNamespace(id=next(n))

    async def channel(cid):
        assert cid == 42
        return SimpleNamespace(send=send)
    clock = {"t": 1_800_000_000}
    from datetime import datetime
    me = SimpleNamespace(store=store, is_ready=lambda: True, _channel=channel, tz=TZ,
                         now=lambda: datetime.fromtimestamp(clock["t"], TZ))
    await botmod.ReminderBot._tally_tick(me)
    assert sent == []                                            # 沒設頻道：不報
    store.save_settings({"tally_channel": "42"})
    await botmod.ReminderBot._tally_tick(me)
    assert len(sent) == 1 and "臺北市" in sent[0]
    clock["t"] += 600
    await botmod.ReminderBot._tally_tick(me)
    assert len(sent) == 1                                        # 還不到 15 分鐘
    clock["t"] += 300
    await botmod.ReminderBot._tally_tick(me)
    assert len(sent) == 2
    d = DATA
    for name in ("臺北市", "桃園市", "高雄市"):
        d = counted(d, name, None, {})
    payload["data"] = d
    clock["t"] += 900
    await botmod.ReminderBot._tally_tick(me)
    assert "開票結束" in sent[-1] and store.settings()["tally_channel"] == ""   # 全部開完：自動停
    assert botmod.DEPTH[next(iter(sorted(k for k in botmod.DEPTH if 100 <= k < 200)))] == botmod.NO_CHAIN_DEPTH


YAHOO_CSV = (Path(__file__).parent / "fixture_dw_taipei.csv").read_text(encoding="utf-8")
DW_REDIRECT = (Path(__file__).parent / "fixture_dw_redirect.html").read_text(encoding="utf-8")


def test_parse_yahoo_and_version():
    assert tally.dw_version(DW_REDIRECT) == "228"
    rows = tally.parse_yahoo(YAHOO_CSV)
    assert [(r["name"], r["tks"], r["tks_rate"]) for r in rows] == [("沈伯洋", 50277, 43.73), ("蔣萬安", 64701, 56.27)]
    assert tally.yahoo_charts("臺北市=unnwd, 台中=abc") == {"臺北市": "unnwd", "臺中": "abc"}


def test_merge_takes_larger_total():
    yh = {"臺北市": tally.parse_yahoo(YAHOO_CSV)}
    wanted = tally.counties("臺北市,桃園市")
    text = tally.report(DATA, wanted, TZ, yh)                         # 中選會還是 0：用 Yahoo
    assert "**臺北市**　中選會開票率 0.0%（0／1,790 所）\n-# 票數來源：Yahoo\n🥇 第一名　蔣萬安　64,701 票　56.27%\n🥈 第二名　沈伯洋" in text
    assert "**桃園市**　中選會開票率 0.0%（0／1,479 所）\n-# 票數來源：中選會" in text
    ahead = counted(DATA, "臺北市", 900, {"蔣萬安": 300000, "沈伯洋": 250000})   # 中選會超過 Yahoo：用中選會
    assert "-# 票數來源：中選會\n🥇 第一名　蔣萬安　300,000 票" in tally.report(ahead, wanted, TZ, yh)
    only_yahoo = tally.report({}, tally.counties("臺北市"), TZ, yh)    # 公視抓不到：只用 Yahoo
    assert "**臺北市**　開票率 不明\n-# 票數來源：Yahoo" in only_yahoo
