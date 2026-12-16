"""主機狀態頁：解析 /proc、判斷能不能跑瀏覽器、頁面要帳密、可以複製報告。"""
import base64
from datetime import timedelta, timezone
from types import SimpleNamespace

from aiohttp.test_utils import TestClient, TestServer

from reminderbot import hoststatus
from reminderbot.config import Config
from reminderbot.core import Assistant
from reminderbot.store import SqliteStore
from reminderbot.web import make_app

TZ = timezone(timedelta(hours=8))
AUTH = {"Authorization": "Basic " + base64.b64encode(b"me:pw").decode()}

MEMINFO = """MemTotal:         980000 kB
MemFree:          100000 kB
MemAvailable:     400000 kB
SwapTotal:       2097148 kB
SwapFree:        2000000 kB
"""


def test_parse_meminfo():
    m = hoststatus.parse_meminfo(MEMINFO)
    assert m == {"total": 957, "available": 390, "swap_total": 2047, "swap_free": 1953}


def test_parse_cpu_and_os():
    assert hoststatus.parse_cpuinfo("processor\t: 0\nmodel name\t: AMD EPYC 7551 32-Core Processor\n") \
        == "AMD EPYC 7551 32-Core Processor"
    assert hoststatus.parse_cpuinfo("processor\t: 0\nBogoMIPS\t: 50.00\n") == ""      # ARM 常常沒有型號
    assert hoststatus.parse_os_release('NAME="Ubuntu"\nPRETTY_NAME="Ubuntu 24.04.1 LTS"\n') == "Ubuntu 24.04.1 LTS"


def test_verdict():
    ok, msg = hoststatus.browser_verdict({"mem": {"total": 957}})
    assert not ok and "Ampere A1" in msg
    ok, msg = hoststatus.browser_verdict({"mem": {"total": 12000}})
    assert ok
    assert hoststatus.arch_label("aarch64").startswith("aarch64（ARM")


def test_collect_runs_here():
    info = hoststatus.collect(".")
    assert info["cpus"] and info["machine"]
    report = hoststatus.text_report(info, {"shape": "VM.Standard.E2.1.Micro", "ocpus": 1, "memory_gb": 1,
                                           "region": "ap-tokyo-1"})
    assert "VM.Standard.E2.1.Micro" in report and "記憶體" in report and "架構" in report


async def test_page(tmp_path, monkeypatch):
    async def fake_shape():
        return {"shape": "VM.Standard.A1.Flex", "ocpus": 2, "memory_gb": 12, "region": "ap-tokyo-1"}
    monkeypatch.setattr(hoststatus, "oracle_shape", fake_shape)
    cfg = Config(discord_token="x", channel_ids={1}, cwa_api_key="", db_path=str(tmp_path / "bot.db"), tz=TZ,
                 web_host="127.0.0.1", web_port=0, admin_email="", web_password="pw", web_user="me", owner_id=7,
                 reminder_channel_id=1)
    store = SqliteStore(cfg.db_path)
    bot = SimpleNamespace(config=cfg, tz=TZ, store=store, core=Assistant(store, TZ, owner_id=7))
    client = TestClient(TestServer(make_app(bot)))
    await client.start_server()
    try:
        assert (await client.get("/host")).status == 401                 # 要帳密
        r = await client.get("/host", headers=AUTH)
        html = await r.text()
        assert r.status == 200 and "VM.Standard.A1.Flex" in html and "架構" in html and "複製" in html
        assert "href='/host'" in await (await client.get("/", headers=AUTH)).text()      # 左邊有這頁
    finally:
        await client.close()
