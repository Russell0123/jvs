"""Discord 轉接層：把 Discord 的訊息／按鈕轉給 core.Assistant，再把它回傳的動作做出來。"""
from __future__ import annotations

import asyncio
import collections
import contextvars
import io
import logging
import re
import time as time_mod
from datetime import datetime, timedelta, timezone

import aiohttp
import discord
from discord import app_commands
from discord.ext import tasks

from . import images, tally, weather
from .emojis import unicode_emoji
from .config import Config
from .core import (Assistant, Button, Edit, Handoff, Incoming, NeedWeather, PeerSay, Purge, React, Rename, Send, TallyAsk,
                   User)
from .rules import seed_rules
from .settings import seed_profile
from .store import SqliteStore

log = logging.getLogger(__name__)

PINGS = discord.AllowedMentions(everyone=False, users=True, roles=True, replied_user=False)
NO_PINGS = discord.AllowedMentions.none()
# bot 講的每一則都記「第幾層」：人講的話是 0 層，因為它而回的是 1 層，再被觸發回的是 2 層…
# - 另一個 bot（賈維斯／蔣寶）講的：只接 1 層（listen_bots），不會互相無限接話
# - 自己講的：設定 self_loop 層以內會再觸發自己（蔣寶預設 10）
# - 轉介那句（帶 @賈維斯）已經直接交給賈維斯，記成很深，誰都不接
CUR_DEPTH: contextvars.ContextVar[int] = contextvars.ContextVar("depth", default=0)
DEPTH: collections.OrderedDict = collections.OrderedDict()
NO_CHAIN_DEPTH = 10 ** 6
PEER_WAIT = 0.8         # 等送出的那邊把層數記好（Discord 的事件有時比送出的回應先到）


FROM_RULE: collections.OrderedDict = collections.OrderedDict()     # 訊息 ID → 哪條自訂回覆送的


def remember_depth(message_id: int, depth: int, rule_id: int = 0):
    DEPTH[message_id] = depth
    if rule_id:
        FROM_RULE[message_id] = rule_id
    while len(DEPTH) > 2000:
        DEPTH.popitem(last=False)
    while len(FROM_RULE) > 2000:
        FROM_RULE.popitem(last=False)
# 說法裡的 :duzi: → <:duzi:ID>（bot 送 :名字: 不會自己變表情）；<:x:1>、<a:x:1>、12:30:00 不會被動到
EMOJI_RE = re.compile(r"(?<![<\w])[:：]([A-Za-z0-9_]{2,32})[:：](?!\d)")
STYLES = {"success": discord.ButtonStyle.success, "danger": discord.ButtonStyle.danger,
          "primary": discord.ButtonStyle.primary,
          "secondary": discord.ButtonStyle.secondary}


class CoreButton(discord.ui.DynamicItem[discord.ui.Button], template=r"rem:[a-z]+:\d+(?::[0-9a-z]+)?"):
    """所有提醒按鈕共用：custom_id 原封不動交給 core.press，bot 重開後舊按鈕也能按。"""

    def __init__(self, custom_id: str, label: str = "", emoji: str = "", style: str = "secondary"):
        super().__init__(discord.ui.Button(label=label or None, emoji=emoji or None,
                                           style=STYLES.get(style, discord.ButtonStyle.secondary),
                                           custom_id=custom_id))
        self.cid = custom_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(item.custom_id)

    async def callback(self, interaction: discord.Interaction):
        await interaction.client.on_press(interaction, self.cid)


def make_view(buttons: list[Button]) -> discord.ui.View | None:
    if not buttons:
        return None
    view = discord.ui.View(timeout=None)
    for b in [b for b in buttons if b.url]:
        view.add_item(discord.ui.Button(label=b.label, url=b.url))
    buttons = [b for b in buttons if not b.url]
    for b in buttons:
        view.add_item(CoreButton(b.custom_id, b.label, b.emoji, b.style))
    return view


class EditMenu(discord.ui.View):
    """只有本人看得到的編輯選單（不用存，10 分鐘後失效）。"""

    def __init__(self, bot: "ReminderBot", rems: list[dict]):
        super().__init__(timeout=600)
        self.bot = bot
        options = [discord.SelectOption(label=f"#{r['id']} {r['text'] or '提醒'}"[:100],
                                        description=self.bot.core.when_label(r)[:100], value=str(r["id"]))
                   for r in rems[:25]]
        select = discord.ui.Select(placeholder="選一個提醒", options=options)
        select.callback = self.chosen
        self.select = select
        self.add_item(select)

    async def chosen(self, interaction: discord.Interaction):
        rid = int(self.select.values[0])
        rem = self.bot.store.get_reminder(rid)
        line = f"`#{rid}` {self.bot.core.when_label(rem)}・{rem['text'] or '提醒'}"
        await interaction.response.edit_message(content=line, view=EditActions(self.bot, rid))


class EditActions(discord.ui.View):
    def __init__(self, bot: "ReminderBot", rid: int):
        super().__init__(timeout=600)
        self.bot, self.rid = bot, rid

    @discord.ui.button(label="改時間", style=discord.ButtonStyle.primary)
    async def when(self, interaction: discord.Interaction, _):
        await interaction.response.send_modal(EditModal(self.bot, self.rid, "when"))

    @discord.ui.button(label="改內容")
    async def text(self, interaction: discord.Interaction, _):
        await interaction.response.send_modal(EditModal(self.bot, self.rid, "text"))

    @discord.ui.button(label="取消提醒", style=discord.ButtonStyle.danger)
    async def cancel(self, interaction: discord.Interaction, _):
        res = self.bot.core.press(f"rem:cancel:{self.rid}", to_user(interaction.user), self.bot.now())
        await interaction.response.edit_message(content=res.ephemeral or res.append.removeprefix("-# "), view=None)


class EditModal(discord.ui.Modal):
    def __init__(self, bot: "ReminderBot", rid: int, what: str):
        super().__init__(title="改時間" if what == "when" else "改內容")
        self.bot, self.rid, self.what = bot, rid, what
        rem = bot.store.get_reminder(rid)
        self.field = discord.ui.TextInput(
            label="什麼時候？" if what == "when" else "提醒內容",
            placeholder="明天下午3點、10分鐘後、每天早上8點" if what == "when" else "",
            default=None if what == "when" else (rem["text"] if rem else ""), max_length=100)
        self.add_item(self.field)

    async def on_submit(self, interaction: discord.Interaction):
        value = str(self.field.value)
        ok, msg = self.bot.core.edit_reminder(self.rid, to_user(interaction.user), self.bot.now(),
                                              when_text=value if self.what == "when" else "",
                                              new_text=value if self.what == "text" else "")
        rem = self.bot.store.get_reminder(self.rid)
        detail = f"\n`#{self.rid}` {self.bot.core.when_label(rem)}・{rem['text'] or '提醒'}" if ok and rem else ""
        await interaction.response.send_message(msg + detail, ephemeral=True)


def make_embed(card: dict) -> discord.Embed:
    e = discord.Embed(title=card.get("title"), description=card.get("description") or None,
                      color=card.get("color"))
    for f in card.get("fields", []):
        e.add_field(name=f["name"], value=f["value"] or "—", inline=f.get("inline", True))
    if card.get("footer"):
        e.set_footer(text=card["footer"])
    return e


def to_user(member: discord.abc.User) -> User:
    return User(member.id, member.display_name, {r.id for r in getattr(member, "roles", [])})


class ReminderBot(discord.Client):
    def __init__(self, config: Config):
        intents = discord.Intents.default()
        # 沒 @ bot 的訊息也要讀（記錄「我想畫…」），需要在 Developer Portal 打開 Message Content Intent
        intents.message_content = True
        super().__init__(intents=intents, allowed_mentions=NO_PINGS)
        self.config = config
        self.tz = config.tz
        self.store = SqliteStore(config.db_path)
        seed_profile(self.store, config.key)
        seed_rules(self.store, config.key)
        self.core = Assistant(self.store, self.tz, owner_id=config.owner_id,
                              home_channel_id=config.reminder_channel_id)
        self.core.migrate()
        if config.key != "jvs":
            self.core.says_fallback = ""        # Stark 的預設圖只給賈維斯
        self._tasks: set = set()         # 背景的天氣查詢
        self._monitoring = False         # 天氣變化檢查還在跑就不重複開
        self._purging: set[int] = set()  # 正在刪訊息的頻道
        self.peers: dict = {}            # 同一支程式裡的其他 bot（代號 → bot），轉介用

    def now(self) -> datetime:
        return datetime.now(self.tz)

    async def setup_hook(self):
        self.add_dynamic_items(CoreButton)
        self._setup_commands()
        self.tick.start()
        self.tally_loop.start()

    async def close(self):
        """資料庫留著：設定網頁還要用，整支程式結束時才關（__main__）。"""
        self.tick.cancel()
        self.tally_loop.cancel()
        await super().close()

    async def on_ready(self):
        log.info("%s 已登入：%s，服務頻道：%s", self.config.name, self.user, self.config.channel_ids)
        # / 指令註冊到每個伺服器（全域註冊要等很久才生效）
        for guild in self.guilds:
            try:
                self.tree.copy_global_to(guild=guild)
                await self.tree.sync(guild=guild)
            except discord.HTTPException as e:
                log.warning("/ 指令註冊失敗（%s）：%s。重新邀請 bot 時要勾 applications.commands", guild.name, e)

    # ---------- / 指令 ----------
    def _setup_commands(self):
        self.tree = app_commands.CommandTree(self)
        if not self.config.slash:
            if self.store.settings().get("persona") == "gallery":          # 雪豹：右鍵選單把圖加進圖庫
                @self.tree.context_menu(name=f"加到{self.config.name}圖庫")
                async def add_menu(interaction: discord.Interaction, message: discord.Message):
                    await self._add_to_gallery(interaction, message)
            else:
                self._setup_says(self.config.key, self.config.key.capitalize(), puppet=True)   # 蔣寶：/jbao says、/jbao 說
            return

        @self.tree.command(name="說明", description="看賈維斯會做什麼")
        async def help_cmd(interaction: discord.Interaction):
            await self._slash(interaction, "help")

        @self.tree.command(name="設定", description="打開設定網頁")
        async def settings_cmd(interaction: discord.Interaction):
            await self._slash(interaction, "settings")

        @self.tree.command(name="提醒", description="看和修改你的提醒")
        async def reminders_cmd(interaction: discord.Interaction):
            await self._slash(interaction, "reminders")

        self._setup_says("stark", "Stark")

        @self.tree.command(name="清除", description="刪掉這個頻道的訊息（只有主人能用，會先問）")
        @app_commands.describe(範圍="例如：全部、近7天、今天、近2小時、最近50則")
        async def purge_cmd(interaction: discord.Interaction, 範圍: str):
            await self._slash(interaction, "purge", 範圍)

        @self.tree.command(name="天氣", description="看天氣（只有你看得到）")
        @app_commands.describe(地點="例如：台中、明天、台中明天（不填就看你所在地）")
        async def weather_cmd(interaction: discord.Interaction, 地點: str = ""):
            await self._slash(interaction, "weather", 地點)

    async def _add_to_gallery(self, interaction: discord.Interaction, message: discord.Message):
        """那則訊息裡的圖（附件、貼的圖片連結）全部加進圖庫；同一張圖不重複收。"""
        if interaction.user.id != self.config.owner_id and not self.store.settings()["gallery_anyone"]:
            return await interaction.response.send_message("只有主人可以加圖。", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        sources = [a for a in message.attachments
                   if (a.content_type or "").startswith("image/") or re.search(r"\.(png|jpe?g|gif|webp)$", a.filename, re.I)]
        urls = [u for e in message.embeds for u in (e.image.url if e.image else None,
                                                    e.thumbnail.url if e.thumbnail and not e.image else None) if u]
        added = dup = bad = 0
        root = images.folder(self.config.db_path)

        async def keep(data: bytes):
            nonlocal added, dup, bad
            try:
                images.add_unique(self.core, root, "pics", data)
                added += 1
            except ValueError as e:
                dup, bad = (dup + 1, bad) if str(e) == "已經有了" else (dup, bad + 1)
        for a in sources:
            if a.size > images.MAX_BYTES:
                bad += 1
                continue
            await keep(await a.read())
        if urls:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
                for u in urls:
                    try:
                        async with session.get(u) as r:
                            data = await r.content.read(images.MAX_BYTES + 1) if r.status == 200 else b""
                    except (aiohttp.ClientError, asyncio.TimeoutError):
                        data = b""
                    if data and len(data) <= images.MAX_BYTES:
                        await keep(data)
                    else:
                        bad += 1
        if not (added or dup or bad):
            return await interaction.followup.send("這則訊息裡沒有圖。", ephemeral=True)
        total = len(self.core.images("pics"))
        parts = [f"加進{self.config.name}圖庫 {added} 張，現在共 {total} 張。" if added else "沒有加新的圖。"]
        if dup:
            parts.append(f"{dup} 張已經在圖庫裡了。")
        if bad:
            parts.append(f"{bad} 張加不了：超過 8MB 或不是 png／jpg／gif／webp。")
        await interaction.followup.send("".join(parts), ephemeral=True)

    def _setup_says(self, cmd: str, who: str, puppet: bool = False):
        """/<cmd> says 和右鍵選單「<who> says」：用 says 圖庫的圖回覆某則訊息。puppet：多一個 /<cmd> 說。"""
        group = app_commands.Group(name=cmd, description=f"{who} 語錄")

        if puppet:
            @group.command(name="開票", description="開票回報：在這個頻道開始或停止（每 10 分鐘報一次）")
            @app_commands.describe(動作="開始、停止，或現在報一次")
            @app_commands.choices(動作=[app_commands.Choice(name="開始", value="start"),
                                       app_commands.Choice(name="停止", value="stop"),
                                       app_commands.Choice(name="現在報一次", value="now")])
            async def tally_cmd(interaction: discord.Interaction, 動作: app_commands.Choice[str]):
                await self._tally_cmd(interaction, 動作.value)

            @group.command(name="shut", description=f"讓{self.config.name}在這個頻道不准自己講話（再打一次就恢復）")
            async def shut_cmd(interaction: discord.Interaction):
                await self._shut(interaction)

            @group.command(name="說", description=f"讓{self.config.name}在這個頻道講一句話（別人看不到是誰叫的）")
            @app_commands.describe(內容="要講的話", 回覆="要回覆的訊息連結（選填）", 圖片="附一張圖（選填）")
            async def puppet_cmd(interaction: discord.Interaction, 內容: str, 回覆: str = "",
                                 圖片: discord.Attachment | None = None):
                await self._puppet(interaction, 內容, 回覆, 圖片)

        @group.command(name="says", description=f"{self.config.name}拿 {who} 的圖回覆某則訊息")
        @app_commands.describe(圖片="換一張圖（不放就用 says 圖庫的）",
                               訊息="要回的訊息連結（不填就" + ("直接貼、不回覆人）" if puppet else "回頻道裡最新一則別人的訊息）"),
                               文字="順便說一句")
        async def says_cmd(interaction: discord.Interaction, 圖片: discord.Attachment | None = None,
                           訊息: str = "", 文字: str = ""):
            await self._stark(interaction, None, 圖片, 訊息, 文字, reply_latest=not puppet)
        self.tree.add_command(group)

        @self.tree.context_menu(name=f"{who} says")
        async def says_menu(interaction: discord.Interaction, message: discord.Message):
            await self._stark(interaction, message)

    # ---------- 期間限定：開票回報 ----------
    async def _tally_cmd(self, interaction: discord.Interaction, action: str):
        if interaction.user.id != self.config.owner_id:
            return await interaction.response.send_message("只有主人可以設定開票回報。", ephemeral=True)
        if action == "stop":
            self.store.save_settings({"tally_channel": ""})
            return await interaction.response.send_message("開票回報停了。", ephemeral=True)
        self.store.save_settings({"tally_channel": str(interaction.channel_id)})
        self.store.set_meta("tally_last", 0)            # 馬上報第一次
        self.store.set_meta("tally_done", None)
        await interaction.response.send_message(
            "好，在這個頻道回報開票，每 %s 分鐘一次。" % self.store.settings()["tally_minutes"], ephemeral=True)
        await self._tally_tick(force=True)

    @tasks.loop(seconds=60)
    async def tally_loop(self):
        try:
            await self._tally_tick()
        except Exception:
            log.exception("開票回報失敗")

    async def _tally_fetch(self, wanted: list[str]) -> tuple[dict, dict]:
        """抓中選會（公視）和 Yahoo 的開票資料；30 秒內重複問就用剛抓的（很多人一起喊「更新」不會一直抓）。"""
        s = self.store.settings()
        key = (tuple(wanted), s["tally_url"], s.get("tally_yahoo", ""))
        cached = getattr(self, "_tally_cache", None)
        if cached and cached[0] == key and time_mod.monotonic() - cached[1] < 30:
            return cached[2]
        charts = {k: v for k, v in tally.yahoo_charts(s.get("tally_yahoo", "")).items()
                  if any(k.startswith(w) or w.startswith(k) for w in wanted)}
        headers = {"User-Agent": "Mozilla/5.0 (jvs bot)"}
        data, yahoo = {}, {}
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
            async def get(url, as_json=False):
                async with session.get(url, headers=headers) as r:
                    return await (r.json(content_type=None) if as_json else r.text())
            try:                                        # 中選會（公視）：有開票率
                data = await get(s["tally_url"], as_json=True)
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
                log.warning("公視開票資料抓不到：%s", e)
            for county, chart in charts.items():        # Yahoo：只有前幾名的票數，常常比中選會快
                try:
                    version = tally.dw_version(await get(f"https://datawrapper.dwcdn.net/{chart}/"))
                    if version:
                        yahoo[county] = tally.parse_yahoo(await get(f"https://datawrapper.dwcdn.net/{chart}/{version}/dataset.csv"))
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
                    log.warning("Yahoo %s 開票資料抓不到：%s", county, e)
        if data or yahoo:
            self._tally_cache = (key, time_mod.monotonic(), (data, yahoo))
        return data, yahoo

    async def _tally_tick(self, force: bool = False):
        s = self.store.settings()
        channel_id = str(s.get("tally_channel") or "").strip()
        if not channel_id.isdigit() or not self.is_ready():
            return
        now = int(self.now().timestamp())
        if not force and now - int(self.store.get_meta("tally_last") or 0) < int(s["tally_minutes"]) * 60:
            return
        wanted = tally.counties(s["tally_counties"])
        data, yahoo = await self._tally_fetch(wanted)
        if not data and not yahoo:
            log.warning("開票資料都抓不到（下一分鐘再試）")
            return
        self.store.set_meta("tally_last", now)
        channel = await self._channel(int(channel_id))
        msg = await channel.send(tally.report(data, wanted, self.tz, yahoo), allowed_mentions=NO_PINGS)
        remember_depth(msg.id, NO_CHAIN_DEPTH)          # 回報內容不觸發任何 bot
        if tally.finished(tally.pick(data, wanted)):
            self.store.save_settings({"tally_channel": ""})   # 全部開完：報完最後一次就停
            log.info("開票全部開完，回報停止")

    async def _tally_answer(self, a: TallyAsk, source: discord.Message | None):
        """有人叫蔣寶「開票／更新」：在那則訊息底下回一則最新開票（有講縣市就只回那幾個）。"""
        wanted = a.counties or tally.counties(self.store.settings()["tally_counties"])
        data, yahoo = await self._tally_fetch(wanted)
        text = tally.report(data, wanted, self.tz, yahoo) if (data or yahoo) else "開票資料現在抓不到，等一下再試。"
        if source is not None:
            msg = await source.reply(text, mention_author=False, allowed_mentions=NO_PINGS)
        else:
            msg = await (await self._channel(a.channel_id)).send(text, allowed_mentions=NO_PINGS)
        remember_depth(msg.id, NO_CHAIN_DEPTH)

    async def _shut(self, interaction: discord.Interaction):
        """/jbao shut：這個頻道裡不准自己講話（隨機插話、不用叫的自訂回覆、自己接自己）；叫它還是會回。"""
        if interaction.user.id != self.config.owner_id:
            return await interaction.response.send_message("只有主人可以用。", ephemeral=True)
        name = self.config.name
        if self.core.toggle_mute(interaction.channel_id or 0):
            text = f"🤐 {name}在這個頻道閉嘴了：不會自己插話、不會被關鍵字觸發，叫他還是會回。再打一次 /{self.config.key} shut 就恢復。"
        else:
            text = f"🗣️ {name}在這個頻道可以自己講話了。"
        await interaction.response.send_message(text, ephemeral=True)

    async def _puppet(self, interaction: discord.Interaction, text: str, link: str = "",
                      upload: discord.Attachment | None = None):
        """/jbao 說：先只回叫的人一句確認（別人看不到），再用一般訊息講出來，頻道裡看不到是誰叫的。"""
        if interaction.user.id != self.config.owner_id and not self.store.settings()["puppet_anyone"]:
            return await interaction.response.send_message("只有主人可以用。", ephemeral=True)
        if upload and not (upload.content_type or "").startswith("image/"):
            return await interaction.response.send_message("要放圖片喔。", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        channel, target = interaction.channel, None
        if link.strip():
            ids = re.findall(r"\d{15,}", link)
            try:
                ch = await self._channel(int(ids[-2])) if len(ids) >= 2 else channel
                target = await ch.fetch_message(int(ids[-1])) if ids else None
            except (discord.HTTPException, ValueError):
                target = None
            if target is None:
                return await interaction.followup.send("找不到要回覆的那則訊息。", ephemeral=True)
        kwargs = {"allowed_mentions": NO_PINGS}
        if upload:
            kwargs["file"] = discord.File(io.BytesIO(await upload.read()), filename=upload.filename)
        body = self.emo(text[:2000], getattr(channel, "guild", None)) or None
        try:
            msg = await (target.reply(body, mention_author=False, **kwargs) if target else channel.send(body, **kwargs))
        except discord.HTTPException as e:
            return await interaction.followup.send(f"送不出去：{e}", ephemeral=True)
        remember_depth(msg.id, 1)          # 跟蔣寶自己講的一樣：賈維斯、自訂回覆照樣會被觸發
        await interaction.followup.send("👌", ephemeral=True)

    async def _stark(self, interaction: discord.Interaction, target: discord.Message | None,
                     upload: discord.Attachment | None = None, link: str = "", text: str = "",
                     reply_latest: bool = True, default_image: bool = True):
        """右鍵選單直接拿到那則訊息；/xxx says 用連結找。沒給連結：reply_latest 就回頻道裡最新一則別人的訊息，
        不然（蔣寶）直接貼、不回覆人。"""
        if upload and not (upload.content_type or "").startswith("image/"):
            await interaction.response.send_message("要放圖片喔。", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)     # 找訊息、下載圖可能超過 3 秒
        channel = interaction.channel
        if target is None and link.strip():
            ids = re.findall(r"\d{15,}", link)
            try:
                ch = await self._channel(int(ids[-2])) if len(ids) >= 2 else channel
                target = await ch.fetch_message(int(ids[-1])) if ids else None
            except (discord.HTTPException, ValueError):
                target = None
        plain = target is None and not link.strip() and not reply_latest
        if target is None and not link.strip() and channel is not None and reply_latest:
            async for m in channel.history(limit=30):
                if m.author.id not in (interaction.user.id, self.user.id) and m.type == discord.MessageType.default:
                    target = m
                    break
        actions = self.core.slash("stark", to_user(interaction.user), self.now(),
                                  target.channel.id if target else interaction.channel_id or 0, text,
                                  target_id=target.id if target else (0 if plain else None),
                                  gallery_image=default_image, has_upload=upload is not None)
        for a in actions:
            if a.ephemeral:
                await interaction.followup.send(self.emo(a.text, interaction.guild), ephemeral=True)
                continue
            file = discord.File(io.BytesIO(await upload.read()), filename=upload.filename) if upload else None
            if file is None and (p := images.path_of(images.folder(self.config.db_path), self.core.resolve_image(a.image))):
                file = discord.File(p)
            kwargs = {"file": file} if file else {}
            if plain:
                msg = await channel.send(self.emo(a.text, getattr(channel, "guild", None)) or None,
                                         allowed_mentions=NO_PINGS, **kwargs)
            else:
                msg = await target.reply(self.emo(a.text, target.guild) or None, mention_author=False,
                                         allowed_mentions=NO_PINGS, **kwargs)
            remember_depth(msg.id, 1)

    async def _slash(self, interaction: discord.Interaction, name: str, arg: str = ""):
        actions = self.core.slash(name, to_user(interaction.user), self.now(), interaction.channel_id or 0, arg,
                                  self.config.public_url)
        nw = next((a for a in actions if isinstance(a, NeedWeather)), None)
        if nw:
            await interaction.response.defer(ephemeral=True, thinking=True)
            s = self.store.settings()
            try:
                b = await weather.fetch_with_retry(
                    lambda: weather.fetch_bundle(self.config.cwa_api_key, nw.county, nw.town, self.tz,
                                                 need_week=nw.need_week),
                    int(s["weather_retries"]), float(s["weather_retry_wait"]))
                actions = self.core.weather_result(nw, b, self.now())
            except weather.WeatherError as e:
                actions = self.core.weather_error(nw, str(e))
            for a in actions:
                kwargs = {"embed": make_embed(a.embed)} if a.embed else {}
                await interaction.followup.send(self.emo(a.text, interaction.guild) or None, ephemeral=True, **kwargs)
            return
        for a in actions:
            view = make_view(a.buttons)
            kwargs = {"view": view} if view else {}
            await interaction.response.send_message(self.emo(a.text, interaction.guild), ephemeral=True, **kwargs)

    # ---------- 收訊息 ----------
    def _listens_in(self, channel_id: int) -> bool:
        return channel_id in self.config.channel_ids or self.store.settings()["all_channels"]

    async def take_over(self, message: discord.Message, text: str):
        """別的 bot（蔣寶）把這則訊息交過來：當作有人直接叫賈維斯講 text，照平常流程回覆原本那個人。"""
        if not self.is_ready() or not self._listens_in(message.channel.id):
            return
        try:
            # 交過來的訊息物件綁的是蔣寶的連線，用它回覆會變成蔣寶在講話；用賈維斯自己的連線重抓一次
            message = await (await self._channel(message.channel.id)).fetch_message(message.id)
        except discord.HTTPException:
            log.warning("%s 讀不到要接手的訊息（要有讀取訊息歷史的權限）", self.config.name)
            return
        incoming = Incoming(
            author=to_user(message.author), text=text, channel_id=message.channel.id, message_id=message.id,
            mention_user_ids=[u.id for u in message.mentions if not u.bot],
            mention_role_ids=[r.id for r in message.role_mentions if not r.is_bot_managed()],
            mentioned=True)
        try:
            await self.run_actions(self.core.handle(incoming, self.now()), source=message)
        except Exception:
            log.exception("接手訊息失敗：%s", text)

    async def say_home(self, text: str, ping_owner: bool = True):
        """在自己的提醒頻道講一句（別的 bot 請它代為通知主人用）。"""
        owner = self.config.owner_id
        await self._send(Send(self.config.reminder_channel_id,
                              f"<@{owner}> {text}" if ping_owner and owner else text, ping=ping_owner), None)

    async def _handoff(self, a: Handoff, source: discord.Message | None):
        peer = self.peers.get(a.to)
        if peer is not None and source is not None:
            await peer.take_over(source, a.text)

    async def _rename(self, a: Rename, source: discord.Message | None):
        guild = source.guild if source is not None else getattr(await self._channel(a.channel_id), "guild", None)
        if guild is None:
            return
        if a.user_id is None:
            try:
                await guild.me.edit(nick=a.nick)
            except discord.Forbidden:
                log.warning("%s 沒有「更改暱稱」權限，改不了暱稱", self.config.name)
            return
        try:
            member = guild.get_member(a.user_id) or await guild.fetch_member(a.user_id)
            await member.edit(nick=a.nick)
        except discord.Forbidden:
            log.warning("%s 改不了 %s 的暱稱：要有「管理暱稱」權限，而且 %s 的身分組要排在對方上面（伺服器擁有者改不了）",
                        self.config.name, a.user_id, self.config.name)
        except discord.HTTPException as e:
            log.warning("改暱稱失敗：%s", e)

    def _peer_mention(self, text: str | None) -> str | None:
        """說法裡的 {jvs} → @賈維斯（賈維斯沒在跑就寫名字）。"""
        if not text or "{jvs}" not in text:
            return text
        peer = self.peers.get("jvs")
        return text.replace("{jvs}", f"<@{peer.user.id}>" if peer is not None and peer.user else "賈維斯")

    def _is_peer(self, user) -> bool:
        return any(p.user is not None and p.user.id == user.id for p in self.peers.values())

    async def on_message(self, message: discord.Message):
        if message.author.bot:
            # 只聽自己和同一支程式裡的其他 bot；看這則是第幾層決定要不要接
            mine = message.author.id == getattr(self.user, "id", None)
            if not mine and not self._is_peer(message.author):
                return
            await asyncio.sleep(PEER_WAIT)
            s = self.store.settings()
            limit = int(s["self_loop"]) if mine else (1 if s["listen_bots"] else 0)
            depth = DEPTH.get(message.id, 1)
            if depth > limit:
                return
            CUR_DEPTH.set(depth)
        if not self._listens_in(message.channel.id):
            return
        # 回覆 bot 的訊息也算在跟 bot 講話（回覆時文字裡不會有 @，但 Discord 會帶上「回覆的是哪則」）
        replied = None if message.author.bot else await self._replied_bot_message_id(message)   # bot 回 bot 不算在叫
        mentioned = self.user in message.mentions or any(self._is_my_role(r) for r in message.role_mentions) \
            or replied is not None
        if not mentioned and not message.content:
            return      # 沒開 Message Content Intent 時拿不到內容
        incoming = Incoming(
            author=to_user(message.author), text=message.content, channel_id=message.channel.id,
            message_id=message.id,
            mention_user_ids=[u.id for u in message.mentions if u.id != self.user.id and not u.bot],
            mention_role_ids=[r.id for r in message.role_mentions if not self._is_my_role(r)],
            reply_to_bot_message_id=replied,
            mentioned=mentioned,
            at=f"<@{self.user.id}>" in message.content or f"<@!{self.user.id}>" in message.content
            or any(self._is_my_role(r) for r in message.role_mentions),
            # 自己的某條規則回的話，不會再觸發同一條（不然「晚安」回「晚安…」會自己重播到上限）
            skip_rules=(FROM_RULE[message.id],) if message.author.id == self.user.id and message.id in FROM_RULE else (),
            from_bot=message.author.bot)
        try:
            await self.run_actions(self.core.handle(incoming, self.now()), source=message)
        except Exception:
            log.exception("處理訊息失敗：%s", message.content)
            await message.reply("😵 出了點問題，晚點再試一次。", mention_author=False)

    def _is_my_role(self, role: discord.Role) -> bool:
        return role.is_bot_managed() and role.tags is not None and role.tags.bot_id == self.user.id

    async def _replied_bot_message_id(self, message: discord.Message) -> int | None:
        ref = message.reference
        if not ref or not ref.message_id:
            return None
        msg = ref.resolved if isinstance(ref.resolved, discord.Message) else None
        if msg is None:
            try:
                msg = await message.channel.fetch_message(ref.message_id)
            except discord.HTTPException:
                return None
        return msg.id if msg.author.id == self.user.id else None

    # ---------- 執行 core 回傳的動作 ----------
    def emo(self, text: str | None, guild: discord.Guild | None = None) -> str | None:
        """把 :名字: 換成伺服器自訂表情；先找這個伺服器的，再找 bot 在的其他伺服器，找不到就原樣。"""
        if not text or ":" not in text:
            return text

        def sub(m):
            name = m.group(1)
            e = (guild and discord.utils.get(guild.emojis, name=name)) or discord.utils.get(self.emojis, name=name)
            return str(e) if e else unicode_emoji(name) or m.group(0)      # 再找 Discord 內建的（:milk: → 🥛）
        return EMOJI_RE.sub(sub, text)

    async def _react(self, a: React, source: discord.Message | None):
        msg = source if source is not None and source.id == a.message_id else \
            (await self._channel(a.channel_id)).get_partial_message(a.message_id)
        emoji = self.emo(a.emoji, getattr(source, "guild", None))
        if EMOJI_RE.fullmatch(emoji):
            log.warning("找不到表符 %s：名稱要跟伺服器裡的一樣", a.emoji)
            return
        await msg.add_reaction(emoji)

    async def _purge(self, a: Purge, interaction: discord.Interaction):
        """一批 100 則：兩週內的一次刪（bulk），更舊的只能一則一則刪（discord.py 會自己排隊等限速）。"""
        if a.channel_id in self._purging:
            return await interaction.followup.send("這個頻道已經在刪了。", ephemeral=True)
        self._purging.add(a.channel_id)
        ch = await self._channel(a.channel_id)
        confirm = interaction.message
        extra, before = [], None
        if confirm is not None and not confirm.flags.ephemeral:
            # 聊天叫的：從「叫它刪」那句往前算，確認訊息和那句最後另外刪
            ref = confirm.reference.message_id if confirm.reference else None
            before = discord.Object(ref or confirm.id)
            extra = [i for i in (confirm.id, ref) if i]
        progress = None
        try:
            progress = await interaction.followup.send("🧹 刪除中…", ephemeral=True, wait=True)
        except discord.HTTPException:
            pass
        after = datetime.fromtimestamp(a.after, timezone.utc) if a.after else None
        cutoff = discord.utils.utcnow() - timedelta(days=13, hours=23)
        total, batch, last_report = 0, [], 0

        async def flush():
            nonlocal total, batch, last_report
            young = [m for m in batch if m.created_at > cutoff]
            singles = [m for m in batch if m.created_at <= cutoff]
            if len(young) > 1:
                await ch.delete_messages(young)
            else:
                singles += young
            for m in singles:
                try:
                    await m.delete()
                except discord.NotFound:
                    pass
            total += len(batch)
            batch = []
            if progress and total - last_report >= 100:
                last_report = total
                try:
                    await progress.edit(content=f"🧹 刪除中…已刪 {total} 則")
                except discord.HTTPException:
                    pass
        try:
            async for m in ch.history(limit=None, before=before, after=after, oldest_first=False):
                if m.pinned or m.id in extra:
                    continue
                batch.append(m)
                if len(batch) >= 100 or (a.limit and total + len(batch) >= a.limit):
                    await flush()
                    if a.limit and total >= a.limit:
                        break
            if batch:
                await flush()
            for mid in extra:
                try:
                    await ch.get_partial_message(mid).delete()
                except discord.HTTPException:
                    pass
            done = f"🧹 刪好了，{a.label}共 {total} 則。"
        except discord.Forbidden:
            done = f"🧹 刪到一半沒權限了（已刪 {total} 則）。要給賈維斯「管理訊息」權限。"
        except discord.HTTPException as e:
            log.exception("刪訊息失敗")
            done = f"🧹 刪到一半出錯了（已刪 {total} 則）：{e}"
        finally:
            self._purging.discard(a.channel_id)
        try:
            await progress.edit(content=done) if progress else await interaction.followup.send(done, ephemeral=True)
        except discord.HTTPException:
            await ch.send(done, delete_after=15)       # 超過 15 分鐘，按鈕那邊已經不能回了

    async def _channel(self, channel_id: int):
        return self.get_channel(channel_id) or await self.fetch_channel(channel_id)

    async def run_actions(self, actions: list, source: discord.Message | None = None):
        for a in actions:
            try:
                if isinstance(a, Send):
                    await self._send(a, source)
                elif isinstance(a, Edit):
                    ch = await self._channel(a.channel_id)
                    msg = await ch.fetch_message(a.message_id)
                    content = f"~~{msg.content}~~" if a.strike else msg.content
                    if a.append:
                        content = f"{content}\n{self.emo(a.append, msg.guild)}"
                    await msg.edit(content=content, view=None if a.clear_buttons else discord.utils.MISSING)
                elif isinstance(a, NeedWeather):
                    await self._weather(a, source)
                elif isinstance(a, React):
                    await self._react(a, source)
                elif isinstance(a, Rename):
                    await self._rename(a, source)
                elif isinstance(a, Handoff):
                    await self._handoff(a, source)
                elif isinstance(a, TallyAsk):
                    await self._tally_answer(a, source)
                elif isinstance(a, PeerSay):
                    peer = self.peers.get(a.to)
                    if peer is not None and peer.is_ready():
                        await peer.say_home(a.text, a.ping_owner)
            except discord.HTTPException:
                log.exception("動作失敗：%s", a)

    async def _send(self, a: Send, source: discord.Message | None):
        mentions = PINGS if a.ping else NO_PINGS
        view = make_view(a.buttons)
        kwargs = {"allowed_mentions": mentions}
        if view:
            kwargs["view"] = view
        if a.embed:
            kwargs["embed"] = make_embed(a.embed)
        if a.image:
            if p := images.path_of(images.folder(self.config.db_path), self.core.resolve_image(a.image)):
                kwargs["file"] = discord.File(p)
            else:
                log.warning("圖片檔不見了：%s（到設定網頁的圖片頁重新上傳）", a.image)
        if source is not None and a.reply_to == source.id:
            msg = await source.reply(self.emo(self._peer_mention(a.text), source.guild) or None, mention_author=False,
                                     **kwargs)
        else:
            channel = await self._channel(a.channel_id)
            text = self.emo(self._peer_mention(a.text), getattr(channel, "guild", None)) or None
            if a.reply_to:
                kwargs["reference"] = discord.MessageReference(message_id=a.reply_to, channel_id=channel.id,
                                                               fail_if_not_exists=False)
            msg = await channel.send(text, **kwargs)
        remember_depth(msg.id, NO_CHAIN_DEPTH if "{jvs}" in (a.text or "") else CUR_DEPTH.get() + 1, a.rule_id)
        if a.reminder_id:
            self.core.sent(a.reminder_id, msg.id, msg.channel.id)

    async def _weather(self, a: NeedWeather, source: discord.Message | None, raise_errors: bool = False):
        """抓天氣：失敗先連試幾次，都失敗等幾分鐘再一輪（在背景跑，不會卡住提醒）。"""
        if a.purpose == "monitor":
            if self._monitoring:
                return
            self._monitoring = True
        s = self.store.settings()

        async def fetch():
            return await weather.fetch_bundle(self.config.cwa_api_key, a.county, a.town, self.tz,
                                              need_current=a.need_current, need_week=a.need_week)

        async def on_wait(err):
            log.warning("天氣第一輪重試失敗（%s），%s 分鐘後再試", err, s["weather_retry_wait"])
            for act in self.core.weather_wait(a):
                await self._send(act, source)

        async def job():
            try:
                b = await weather.fetch_with_retry(fetch, int(s["weather_retries"]), float(s["weather_retry_wait"]),
                                                   on_wait=on_wait)
                if b.errors:
                    log.warning("天氣部分資料沒抓到：%s", b.errors)
                actions = self.core.weather_result(a, b, self.now())
            except weather.WeatherError as e:
                if raise_errors:
                    raise
                log.warning("天氣查詢失敗：%s", e)
                actions = self.core.weather_error(a, str(e))
            finally:
                if a.purpose == "monitor":
                    self._monitoring = False
            for act in actions:
                if isinstance(act, Send):
                    await self._send(act, source)

        if raise_errors:
            await job()             # 設定網頁的「貼一次天氣」要等結果
        else:
            task = asyncio.create_task(job())
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def post_weather_now(self):
        """設定網頁的「貼一次天氣」。"""
        county, town = self.core.location(self.config.owner_id, self.store.settings())
        await self._weather(NeedWeather(county, None, purpose="daily", town=town, mode="today"), None,
                            raise_errors=True)

    # ---------- 按鈕 ----------
    async def on_press(self, interaction: discord.Interaction, custom_id: str):
        res = self.core.press(custom_id, to_user(interaction.user), self.now(), interaction.channel_id)
        if res.edit_menu:
            return await self.open_edit_menu(interaction)
        if res.content is not None:                  # 整則換掉（吃什麼的下一題）
            view = make_view(res.buttons)
            return await interaction.response.edit_message(content=self.emo(res.content, interaction.guild),
                                                           view=view)
        if res.ephemeral:
            view = make_view(res.ephemeral_buttons)
            return await interaction.response.send_message(self.emo(res.ephemeral, interaction.guild), ephemeral=True,
                                                           **({"view": view} if view else {}))
        content = interaction.message.content
        if res.strike:
            content = f"~~{content}~~"
        if res.append:
            content = f"{content}\n{self.emo(res.append, interaction.guild)}"
        await interaction.response.edit_message(content=content, view=None)
        purges = [a for a in res.actions if isinstance(a, Purge)]
        if purges:
            asyncio.create_task(self._purge(purges[0], interaction))
        if res.actions:
            await self.run_actions([a for a in res.actions if not isinstance(a, Purge)])

    # ---------- 編輯提醒：下拉選單 → 改時間／改內容／取消 ----------
    async def open_edit_menu(self, interaction: discord.Interaction):
        rems = self.core.editable(interaction.user.id)
        if not rems:
            return await interaction.response.send_message("目前沒有提醒。", ephemeral=True)
        await interaction.response.send_message("選一個來改：", view=EditMenu(self, rems), ephemeral=True)

    # ---------- 排程 ----------
    @tasks.loop(seconds=15)
    async def tick(self):
        try:
            await self.run_actions(self.core.tick(self.now(), default_channel_id=self.config.reminder_channel_id))
        except Exception:
            log.exception("排程執行失敗")

    @tick.before_loop
    async def _before_tick(self):
        await self.wait_until_ready()
