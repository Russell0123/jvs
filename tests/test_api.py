"""外部唯讀 API：用 token 讀提醒（不用網頁帳密），不能改；token 存在主機資料庫、可以在設定頁重新產生。"""
import base64
import re
import time
from datetime import timedelta, timezone
from types import SimpleNamespace

from aiohttp.test_utils import TestClient, TestServer

from reminderbot.config import Config
from reminderbot.core import Assistant
from reminderbot.store import SqliteStore
from reminderbot.web import make_app

TZ = timezone(timedelta(hours=8))
AUTH = {"Authorization": "Basic " + base64.b64encode(b"me:pw").decode()}


async def setup(tmp_path):
    cfg = Config(discord_token="x", channel_ids={1}, cwa_api_key="", db_path=str(tmp_path / "bot.db"), tz=TZ,
                 web_host="127.0.0.1", web_port=0, admin_email="", web_password="pw", web_user="me", owner_id=7,
                 reminder_channel_id=1, public_url="https://example.sslip.io")
    store = SqliteStore(cfg.db_path)
    now = int(time.time())
    store.add_reminder(channel_id=1, creator_id=7, targets=["u:7"], text="交報告", due_at=now + 3600, now=now)
    store.add_reminder(channel_id=1, creator_id=7, targets=["u:7"], text="倒垃圾", due_at=now + 60, now=now)
    done = store.add_reminder(channel_id=1, creator_id=7, targets=["u:7"], text="繳費", due_at=now - 600, now=now - 900)
    store.update_reminder(done, status="done", fired_at=now - 600)
    old = store.add_reminder(channel_id=1, creator_id=7, targets=["u:7"], text="很久以前", due_at=now - 30 * 86400, now=now - 31 * 86400)
    store.update_reminder(old, status="done", fired_at=now - 30 * 86400)
    gone = store.add_reminder(channel_id=1, creator_id=7, targets=["u:7"], text="取消了", due_at=now + 99, now=now)
    store.update_reminder(gone, status="cancelled")
    bot = SimpleNamespace(config=cfg, tz=TZ, store=store, core=Assistant(store, TZ, owner_id=7), get_user=lambda i: None)
    client = TestClient(TestServer(make_app(bot)))
    await client.start_server()
    return client, store


async def test_read_with_token_only(tmp_path):
    client, store = await setup(tmp_path)
    try:
        html = await (await client.get("/", headers=AUTH)).text()          # 設定頁第一次打開時產生 token
        url = re.search(r"value='(https://example\.sslip\.io/api/reminders\?token=[^']+)'", html).group(1)
        token = url.split("token=")[1]
        assert token == store.get_meta("api_token") and len(token) >= 30
        assert (await client.get("/api/reminders")).status == 401                       # 沒 token
        assert (await client.get("/api/reminders?token=wrong")).status == 401
        assert (await client.get("/api/reminders", headers=AUTH)).status == 401         # 網頁帳密不能代替 token
        r = await client.get(f"/api/reminders?token={token}")                           # 不用網頁帳密
        assert r.status == 200
        d = await r.json()
        assert [x["text"] for x in d["pending"]] == ["倒垃圾", "交報告"]                 # 照時間排
        assert [x["text"] for x in d["recent_done"]] == ["繳費"]                         # 只有最近 7 天
        assert all(x["text"] != "取消了" for x in d["pending"] + d["recent_done"])
        assert d["pending"][0]["due_at"].endswith("+08:00") and d["pending"][0]["created_at"]
        r = await client.get("/api/reminders", headers={"Authorization": f"Bearer {token}"})
        assert r.status == 200                                                           # header 也可以
        assert (await client.post(f"/api/reminders?token={token}")).status == 405       # 只能讀
    finally:
        await client.close()


async def test_regenerate_token(tmp_path):
    client, store = await setup(tmp_path)
    try:
        await client.get("/", headers=AUTH)
        old = store.get_meta("api_token")
        assert (await client.post("/api/token")).status == 401                          # 換 token 要網頁帳密
        r = await client.post("/api/token", headers=AUTH, allow_redirects=False)
        assert r.status == 303 and store.get_meta("api_token") != old
        assert (await client.get(f"/api/reminders?token={old}")).status == 401          # 舊的立刻失效
        assert (await client.get(f"/api/reminders?token={store.get_meta('api_token')}")).status == 200
    finally:
        await client.close()
