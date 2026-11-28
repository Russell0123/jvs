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
    assert lines[i + 4] == "🥉 第三名　郭璽　500 票　0.24%" and lines[i + 5] == ""          # 只列前三名
    assert "第一名" not in text.split("**桃園市**")[1]                                    # 沒開出票：不排名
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
    me._tally_fetch = lambda wanted: botmod.ReminderBot._tally_fetch(me, wanted)
    await botmod.ReminderBot._tally_tick(me)
    assert sent == []                                            # 沒設頻道：不報
    store.save_settings({"tally_channel": "42"})
    await botmod.ReminderBot._tally_tick(me)
    assert len(sent) == 1 and "臺北市" in sent[0]
    clock["t"] += 540
    me._tally_cache = None
    await botmod.ReminderBot._tally_tick(me)
    assert len(sent) == 1                                        # 還不到 10 分鐘
    clock["t"] += 60
    await botmod.ReminderBot._tally_tick(me)
    assert len(sent) == 2
    d = DATA
    for name in ("臺北市", "桃園市", "高雄市"):
        d = counted(d, name, None, {})
    payload["data"] = d
    me._tally_cache = None                                       # 不要用 30 秒內的快取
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


def test_mentioned_counties():
    assert tally.mentioned_counties("花蓮市開票") == ["花蓮縣"]
    assert tally.mentioned_counties("台中跟高雄開票") == ["臺中市", "高雄市"]
    assert tally.mentioned_counties("新竹開票") == ["新竹市", "新竹縣"]
    assert tally.mentioned_counties("新竹市開票") == ["新竹市"]
    assert tally.mentioned_counties("開票") == []


def test_chat_asks_for_tally():
    from datetime import datetime as dt

    from reminderbot.core import Assistant, Incoming, TallyAsk, User
    from reminderbot.settings import seed_profile
    from reminderbot.store import MemoryStore
    store = MemoryStore()
    seed_profile(store, "jbao")
    core = Assistant(store, TZ, owner_id=7)
    now = dt(2026, 11, 28, 17, 0, tzinfo=TZ)
    ming = User(8, "小明")
    assert not any(isinstance(a, TallyAsk) for a in core.handle(Incoming(ming, "蔣寶 開票", 1, 5, mentioned=False), now))
    store.save_settings({"tally_channel": "42"})                        # 開著才會回
    for t, counties in [("蔣寶 開票", []), ("蔣寶更新", []), ("蔣寶 刷新一下", []), ("蔣寶花蓮市開票", ["花蓮縣"])]:
        out = core.handle(Incoming(ming, t, 1, 6, mentioned=False), now)
        [ask] = [a for a in out if isinstance(a, TallyAsk)]
        assert ask.counties == counties and ask.message_id == 6, t
    assert core.handle(Incoming(ming, "開票了嗎", 1, 7, mentioned=False), now) == []      # 沒叫蔣寶
    assert core.handle(Incoming(ming, "蔣寶 開票", 1, 8, mentioned=False, from_bot=True), now) == []   # bot 講的不算
    store.save_settings({"tally_channel": ""})                          # 你用指令關掉之後就不理
    assert not any(isinstance(a, TallyAsk) for a in core.handle(Incoming(ming, "蔣寶 開票", 1, 9, mentioned=False), now))


async def test_tally_answer_replies():
    from reminderbot import bot as botmod
    from reminderbot.core import TallyAsk
    from reminderbot.store import MemoryStore
    store = MemoryStore()
    replies = []

    async def fetch(wanted):
        return DATA, {"花蓮縣": [{"name": "甲", "tks": 10, "tks_rate": 60.0, "victor_status": "none"},
                                {"name": "乙", "tks": 5, "tks_rate": 40.0, "victor_status": "none"}]}

    async def reply(text, **kw):
        replies.append(text)
        return SimpleNamespace(id=555)
    me = SimpleNamespace(store=store, tz=TZ, _tally_fetch=fetch)
    await botmod.ReminderBot._tally_answer(me, TallyAsk(1, 9, ["花蓮縣"]), SimpleNamespace(reply=reply))
    assert "**花蓮縣**" in replies[0] and "🥇 第一名　甲　10 票" in replies[0] and "臺北市" not in replies[0]
