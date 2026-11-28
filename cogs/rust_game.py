import asyncio
import io
import logging
import math
import re
import sqlite3

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from .rust_tools.clients import BattleMetrics, Companion, RustError, WebRcon, env_id
from .rust_tools.profiles import RustPlusConfigError, load_profiles
from .rust_tools.watches import WipeWatches


log = logging.getLogger(__name__)
NO_MENTIONS = discord.AllowedMentions.none()
EVENT_NAMES = {4: "CH47 運輸直升機", 5: "貨輪", 6: "上鎖補給箱", 8: "巡邏直升機", 9: "旅行商人"}
DEVICE_NAMES = {1: "智慧開關", 2: "智慧警報", 3: "儲存監視器"}


def plain(value, limit=120):
    text = discord.utils.escape_mentions(discord.utils.escape_markdown(" ".join(str(value).split())))
    return text[:limit]


def server_id_from(value):
    match = re.fullmatch(r"(?:https://(?:www\.)?battlemetrics\.com/servers/rust/)?([1-9][0-9]{0,19})/?",
                         value.strip())
    if not match:
        raise RustError("請輸入 BattleMetrics 的伺服器 ID 或 Rust 伺服器網址。")
    return match[1]


def device_id_from(value):
    if not re.fullmatch(r"[1-9][0-9]{0,19}", value.strip()) or int(value) >= 2**64:
        raise RustError("請輸入配對通知中的數字 entityId。")
    return int(value)


def discord_time(value):
    return f"<t:{value}:f>（<t:{value}:R>）" if value else "資料來源未提供"


def game_time(hour):
    minutes = round(hour * 60) % 1440 if math.isfinite(hour) else 0
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def display_list(lines, empty="目前沒有資料。", title="Rust"):
    body = "\n".join(lines) if lines else empty
    return discord.Embed(title=title, description=body[:3900], color=0xCE422B)


class Rust(commands.Cog):
    rust = app_commands.Group(name="rust", description="Rust 伺服器、Wipe 與遊戲連動")
    plus = app_commands.Group(name="plus", description="Rust+ 隊伍、地圖與智慧裝置", parent=rust)
    rcon = app_commands.Group(name="rcon", description="查詢自架 Rust 伺服器", parent=rust)

    def __init__(self, bot):
        self.bot = bot
        self.watches = WipeWatches()
        self.watch_lock = asyncio.Lock()
        self.jobs = []

    async def cog_load(self):
        trace = aiohttp.TraceConfig()

        async def reject_redirect(_session, _context, _params):
            raise aiohttp.ClientError("Unexpected redirect")

        trace.on_request_redirect.append(reject_redirect)
        self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10), trace_configs=[trace])
        self.public = BattleMetrics(self.session)
        self.admin = WebRcon(self.session)
        self.jobs.append(asyncio.create_task(self.watch_wipes()))
        try:
            profiles = load_profiles()
        except RustPlusConfigError as error:
            log.warning("Rust+ 設定有誤（%s）", error)
            profiles = ()
        self.companions = {profile: Companion(self.session, profile.credentials) for profile in profiles}
        for profile, client in self.companions.items():
            if profile.chat_channel_id or profile.alert_channel_id:
                self.jobs.append(asyncio.create_task(self.relay_plus(profile, client)))

    async def cog_unload(self):
        for job in self.jobs:
            job.cancel()
        await asyncio.gather(*self.jobs, return_exceptions=True)
        await self.session.close()

    async def cog_app_command_error(self, interaction, error):
        cause = getattr(error, "original", error)
        if isinstance(cause, RustError):
            message = str(cause)
        elif isinstance(cause, app_commands.MissingPermissions):
            message = "你需要「管理伺服器」權限才能管理 Wipe 訂閱。"
        elif isinstance(cause, app_commands.NoPrivateMessage):
            message = "請在 Discord 伺服器內使用這個指令。"
        elif isinstance(cause, app_commands.CommandOnCooldown):
            message = f"請在 {math.ceil(cause.retry_after)} 秒後再試。"
        elif isinstance(cause, (OSError, sqlite3.Error)):
            message = "目前無法讀寫 Rust 訂閱資料，請由 Bot 管理者檢查資料目錄。"
        else:
            log.error("Rust command failed: %s (%s)", interaction.command.qualified_name, type(cause).__name__)
            message = "Rust 指令執行失敗，請稍後再試。"
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True, allowed_mentions=NO_MENTIONS)
        else:
            await interaction.response.send_message(message, ephemeral=True, allowed_mentions=NO_MENTIONS)

    async def begin_rcon(self, interaction):
        allowed_guild = env_id("RUST_GUILD_ID")
        if not allowed_guild:
            raise RustError("Bot 管理者尚未設定 Rust 連動的 Discord 伺服器。")
        if interaction.guild_id != allowed_guild or not isinstance(interaction.user, discord.Member):
            raise RustError("這個指令只能在已設定的 Discord 伺服器使用。")
        if not interaction.user.guild_permissions.administrator:
            raise RustError("你沒有使用這個 Rust 指令的權限。")
        await interaction.response.defer(ephemeral=True, thinking=True)

    def available_plus_profiles(self, interaction):
        if not isinstance(interaction.user, discord.Member):
            return []
        return sorted(
            (profile for profile in self.companions
             if profile.guild_id == interaction.guild_id and profile.allows(interaction.user)),
            key=lambda profile: profile.name,
        )

    async def autocomplete_plus_profile(self, interaction: discord.Interaction, current: str):
        query = current.strip().casefold()
        return [app_commands.Choice(name=profile.name, value=profile.name)
                for profile in self.available_plus_profiles(interaction) if query in profile.name][:25]

    async def begin_plus(self, interaction, name):
        profiles = self.available_plus_profiles(interaction)
        if name is not None:
            name = name.strip().casefold()
            profile = next((candidate for candidate in profiles if candidate.name == name), None)
            if profile is None:
                raise RustError("你目前無法使用這組 Rust+ 配對。可用 `/rust plus profiles` 查詢。")
        elif len(profiles) == 1:
            profile = profiles[0]
        elif profiles:
            raise RustError("你有多組 Rust+ 配對，請在 `profile` 選項指定帳號。")
        else:
            raise RustError("這個 Discord 伺服器目前沒有你能使用的 Rust+ 配對。")
        await interaction.response.defer(ephemeral=True, thinking=True)
        return profile, self.companions[profile]

    @rust.command(name="search", description="依名稱搜尋公開 Rust 伺服器")
    @app_commands.checks.cooldown(3, 20)
    async def search(self, interaction: discord.Interaction, name: app_commands.Range[str, 1, 100]):
        name = name.strip()
        if not name:
            raise RustError("請輸入伺服器名稱或關鍵字。")
        await interaction.response.defer(thinking=True)
        servers = await self.public.search(name)
        lines = [f"[{plain(server.name)}]({server.url}) · {server.attrs.get('players', '?')}/"
                 f"{server.attrs.get('maxPlayers', '?')} 人 · ID `{server.id}`" for server in servers]
        await interaction.followup.send(embed=display_list(lines, "找不到符合的伺服器。", "Rust 伺服器搜尋"))

    @rust.command(name="status", description="查看公開伺服器的線上狀態、人數、地圖與 Wipe")
    @app_commands.describe(server="BattleMetrics 伺服器 ID 或 Rust 網址")
    @app_commands.checks.cooldown(3, 20)
    async def status(self, interaction: discord.Interaction, server: app_commands.Range[str, 1, 150]):
        server_id = server_id_from(server)
        await interaction.response.defer(thinking=True)
        info = await self.public.server(server_id)
        attrs = info.attrs
        status = {"online": "線上", "offline": "離線", "dead": "長期離線"}.get(attrs.get("status"), "未知")
        embed = discord.Embed(title=plain(info.name, 250), url=info.url, color=0xCE422B)
        embed.add_field(name="狀態", value=status)
        embed.add_field(name="玩家", value=f"{attrs.get('players', '?')}/{attrs.get('maxPlayers', '?')}")
        embed.add_field(name="地圖", value=plain(info.details.get("map") or "資料來源未提供"))
        embed.add_field(name="最近一次 Wipe", value=discord_time(info.wipe), inline=False)
        if attrs.get("ip") and attrs.get("port"):
            ip = str(attrs['ip'])
            address = f"[{ip}]" if ":" in ip else ip
            embed.add_field(name="遊戲內 F1 連線", value=f"`client.connect {address}:{attrs['port']}`", inline=False)
        await interaction.followup.send(embed=embed)

    @rust.command(name="watch", description="把公開伺服器的下次 Wipe 通知送到指定頻道")
    @app_commands.describe(server="BattleMetrics 伺服器 ID 或 Rust 網址", channel="接收通知的文字頻道")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def watch(self, interaction: discord.Interaction, server: app_commands.Range[str, 1, 150],
                    channel: discord.TextChannel):
        if interaction.guild is None:
            raise app_commands.NoPrivateMessage()
        server_id = server_id_from(server)
        permissions = channel.permissions_for(interaction.guild.me)
        if not (permissions.view_channel and permissions.send_messages):
            raise RustError("Bot 需要能查看通知頻道並傳送訊息。")
        await interaction.response.defer(ephemeral=True, thinking=True)
        info = await self.public.server(server_id)
        async with self.watch_lock:
            self.watches.add(interaction.guild_id, info.id, channel.id, info.wipe)
        await interaction.followup.send(f"已訂閱 **{plain(info.name)}** 的 Wipe 通知。\n接收頻道 {channel.mention}",
                                        allowed_mentions=NO_MENTIONS, ephemeral=True)

    @rust.command(name="unwatch", description="停止一個 Rust 伺服器的 Wipe 通知")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def unwatch(self, interaction: discord.Interaction, server: app_commands.Range[str, 1, 150]):
        server_id = server_id_from(server)
        await interaction.response.defer(ephemeral=True, thinking=True)
        async with self.watch_lock:
            removed = self.watches.remove(interaction.guild_id, server_id)
        await interaction.followup.send("已停止通知。" if removed else "這個伺服器目前沒有訂閱。", ephemeral=True)

    @rust.command(name="watches", description="列出目前 Discord 伺服器的 Rust Wipe 訂閱")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def list_watches(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        rows = self.watches.for_guild(interaction.guild_id)
        lines = [f"[伺服器 {sid}](https://www.battlemetrics.com/servers/rust/{sid}) → <#{channel}>"
                 for sid, channel in rows]
        await interaction.followup.send(embed=display_list(lines, "目前沒有 Wipe 訂閱。", "Rust Wipe 訂閱"), ephemeral=True)

    async def watch_wipes(self):
        await self.bot.wait_until_ready()
        while True:
            try:
                await self.poll_wipes()
            except (OSError, sqlite3.Error) as error:
                log.warning("Cannot read or update Rust wipe watches (%s)", type(error).__name__)
            await asyncio.sleep(300)

    async def poll_wipes(self):
        by_server = {}
        for guild, server_id in self.watches.all():
            if self.bot.get_guild(guild):
                by_server.setdefault(server_id, []).append(guild)
        for server_id, guilds in by_server.items():
            try:
                info = await self.public.server(server_id)
            except RustError as error:
                log.warning("Rust wipe query %s: %s", server_id, error)
                continue
            if not info.wipe:
                continue
            async with self.watch_lock:
                for guild_id in guilds:
                    await self.notify_wipe(guild_id, info)

    async def notify_wipe(self, guild_id, info):
        row = self.watches.current(guild_id, info.id)
        if row is None:
            return
        channel_id, previous = row
        if previous is None:
            self.watches.acknowledge(guild_id, info.id, info.wipe)
        elif info.wipe > previous:
            channel = self.bot.get_channel(channel_id)
            if isinstance(channel, discord.TextChannel) and channel.guild.id == guild_id:
                try:
                    await channel.send(f"**Rust Wipe** · {plain(info.name)}\n{discord_time(info.wipe)}\n{info.url}",
                                       allowed_mentions=NO_MENTIONS)
                except discord.HTTPException as error:
                    log.warning("Rust wipe notification failed for channel %s (%s)", channel_id, error.status)
                else:
                    self.watches.acknowledge(guild_id, info.id, info.wipe)

    @plus.command(name="profiles", description="列出你能使用的 Rust+ 配對")
    async def plus_profiles(self, interaction: discord.Interaction):
        lines = [f"`{profile.name}`" for profile in self.available_plus_profiles(interaction)]
        embed = display_list(lines, "這個 Discord 伺服器目前沒有你能使用的 Rust+ 配對。", "Rust+ 可用配對")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @plus.command(name="status", description="查看已配對伺服器的線上人數、排隊與遊戲時間")
    @app_commands.autocomplete(profile=autocomplete_plus_profile)
    async def plus_status(self, interaction: discord.Interaction, profile: str | None = None):
        account, client = await self.begin_plus(interaction, profile)
        async with client.requests, client.connect() as connection:
            info = await connection.request("info")
            time = await connection.request("time")
        lines = [f"玩家 **{info.players}/{info.capacity}** · 排隊 **{info.queued}**",
                 f"地圖 {plain(info.map_name)} · 大小 {info.size}",
                 f"遊戲內 **{game_time(time.hour)}** · 日出 {game_time(time.sunrise)} · 日落 {game_time(time.sunset)}",
                 f"最近 Wipe {discord_time(info.wipe)}"]
        embed = display_list(lines, title=plain(info.name, 250) or "Rust+")
        embed.set_footer(text=f"配對帳號 {account.name}")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @plus.command(name="team", description="查看隊友在線狀態與遊戲地圖座標")
    @app_commands.autocomplete(profile=autocomplete_plus_profile)
    async def team(self, interaction: discord.Interaction, profile: str | None = None):
        _, client = await self.begin_plus(interaction, profile)
        team = await client.query("team")
        lines = []
        for member in team.members:
            state = "離線"
            if member.online:
                state = f"在線 · X {member.x:.0f}, Y {member.y:.0f}" if member.alive else "在線 · 已死亡"
            leader = "（隊長）" if member.steam_id == team.leader else ""
            lines.append(f"**{plain(member.name)}**{leader} · {state}")
        await interaction.followup.send(embed=display_list(lines, "隊伍目前沒有成員資料。", "Rust+ 隊伍"), ephemeral=True)

    @plus.command(name="chat", description="查看最近的隊伍或部族聊天")
    @app_commands.autocomplete(profile=autocomplete_plus_profile)
    async def chat(self, interaction: discord.Interaction, clan: bool = False, profile: str | None = None):
        _, client = await self.begin_plus(interaction, profile)
        chat = await client.query("clan_chat" if clan else "chat")
        lines = [f"**{plain(line.name, 60)}** · {plain(line.message, 250)}"
                 for line in sorted(chat.messages, key=lambda item: item.time)[-10:]]
        await interaction.followup.send(embed=display_list(lines, "目前沒有聊天訊息。", "Rust+ 聊天紀錄"), ephemeral=True)

    @plus.command(name="send", description="用配對的 Steam 帳號傳送隊伍或部族訊息")
    @app_commands.checks.cooldown(3, 15)
    @app_commands.autocomplete(profile=autocomplete_plus_profile)
    async def send(self, interaction: discord.Interaction, message: app_commands.Range[str, 1, 120],
                   clan: bool = False, profile: str | None = None):
        account, client = await self.begin_plus(interaction, profile)
        message = " ".join(message.split())
        if not message:
            raise RustError("請輸入要傳送的訊息。")
        await client.query("clan_send" if clan else "send", value=message)
        target = "部族" if clan else "隊伍"
        await interaction.followup.send(f"已用 `{account.name}` 送到 Rust {target}聊天。", ephemeral=True)

    @plus.command(name="map", description="取得已配對伺服器的地圖底圖")
    @app_commands.checks.cooldown(1, 15)
    @app_commands.autocomplete(profile=autocomplete_plus_profile)
    async def map_image(self, interaction: discord.Interaction, profile: str | None = None):
        _, client = await self.begin_plus(interaction, profile)
        game_map = await client.query("map")
        if not game_map.image.startswith(b"\xff\xd8"):
            raise RustError("Rust+ 沒有提供可用的 JPG 地圖。")
        if len(game_map.image) > interaction.guild.filesize_limit:
            raise RustError("地圖圖片超出這個 Discord 伺服器的附件上限。")
        await interaction.followup.send(file=discord.File(io.BytesIO(game_map.image), filename="rust-map.jpg"), ephemeral=True)

    @plus.command(name="events", description="查看貨輪、直升機、上鎖箱與旅行商人的座標")
    @app_commands.autocomplete(profile=autocomplete_plus_profile)
    async def events(self, interaction: discord.Interaction, profile: str | None = None):
        _, client = await self.begin_plus(interaction, profile)
        markers = await client.query("markers")
        lines = [f"**{EVENT_NAMES[marker.type]}** · X {marker.x:.0f}, Y {marker.y:.0f}"
                 for marker in markers.items if marker.type in EVENT_NAMES]
        await interaction.followup.send(embed=display_list(lines, "目前沒有回報中的事件標記。", "Rust+ 地圖事件"), ephemeral=True)

    @plus.command(name="vendors", description="依名稱搜尋自動販賣機並查看座標及庫存")
    @app_commands.autocomplete(profile=autocomplete_plus_profile)
    async def vendors(self, interaction: discord.Interaction, name: app_commands.Range[str, 1, 80] = "",
                      profile: str | None = None):
        _, client = await self.begin_plus(interaction, profile)
        markers = await client.query("markers")
        shops = [marker for marker in markers.items if marker.type == 3 and name.strip().casefold() in marker.name.casefold()]
        lines = []
        for shop in shops[:8]:
            status = "售罄" if shop.sold_out else f"{sum(order.stock > 0 for order in shop.orders)} 種報價有庫存"
            lines.append(f"**{plain(shop.name or '販賣機')}** · X {shop.x:.0f}, Y {shop.y:.0f} · {status}")
            for order in shop.orders[:3]:
                blueprint = "（藍圖）" if order.blueprint else ""
                currency_blueprint = "（藍圖）" if order.currency_blueprint else ""
                lines.append(f"  物品 `{order.item_id}`{blueprint} ×{order.quantity} · "
                             f"價格 `{order.currency_id}`{currency_blueprint} ×{order.cost} · 庫存 {order.stock}")
        await interaction.followup.send(embed=display_list(lines, "目前找不到符合的販賣機。", "Rust+ 販賣機"), ephemeral=True)

    @plus.command(name="device", description="查看智慧開關、警報、儲物箱或 TC 維護狀態")
    @app_commands.autocomplete(profile=autocomplete_plus_profile)
    async def device(self, interaction: discord.Interaction, entity_id: app_commands.Range[str, 1, 20],
                     profile: str | None = None):
        entity_id = device_id_from(entity_id)
        _, client = await self.begin_plus(interaction, profile)
        device = await client.query("device", entity_id=entity_id)
        label = DEVICE_NAMES.get(device.type, "智慧裝置")
        state = device.state
        if device.type == 3:
            lines = [f"監視器內有 {len(state.items)} 組物品資料"]
            if state.protected:
                lines.append(f"TC 維護到期 {discord_time(state.expiry)}")
            lines += [f"物品 `{item.item_id}`{'（藍圖）' if item.blueprint else ''} ×{item.count}"
                      for item in state.items[:25]]
        else:
            lines = ["訊號開啟" if state.value else "訊號關閉"]
        await interaction.followup.send(embed=display_list(lines, title=f"Rust+ {label}"), ephemeral=True)

    @plus.command(name="switch", description="切換已配對的智慧開關")
    @app_commands.checks.cooldown(2, 10)
    @app_commands.autocomplete(profile=autocomplete_plus_profile)
    async def switch(self, interaction: discord.Interaction, entity_id: app_commands.Range[str, 1, 20], on: bool,
                     profile: str | None = None):
        entity_id = device_id_from(entity_id)
        account, client = await self.begin_plus(interaction, profile)
        async with client.requests, client.connect() as connection:
            device = await connection.request("device", entity_id=entity_id)
            if device.type != 1:
                raise RustError("這個裝置無法以智慧開關操作。")
            await connection.request("switch", entity_id=entity_id, value=on)
        state = "開啟" if on else "關閉"
        await interaction.followup.send(f"已用 `{account.name}` {state}智慧開關。", ephemeral=True)

    def private_channel(self, guild_id, channel_id):
        channel = self.bot.get_channel(channel_id) if channel_id else None
        if isinstance(channel, discord.TextChannel) and channel.guild.id == guild_id:
            if not channel.permissions_for(channel.guild.default_role).view_channel:
                return channel
        return None

    async def relay_plus(self, profile, client):
        await self.bot.wait_until_ready()
        delay = 5
        while True:
            started = asyncio.get_running_loop().time()
            try:
                await self.listen_plus(profile, client)
            except RustError as error:
                log.warning("Rust+ notifications (%s/%s) reconnecting: %s", profile.guild_id, profile.name, error)
            if asyncio.get_running_loop().time() - started > 120:
                delay = 5
            await asyncio.sleep(delay)
            delay = min(delay * 2, 120)

    async def listen_plus(self, profile, client):
        chat = self.private_channel(profile.guild_id, profile.chat_channel_id)
        alerts = self.private_channel(profile.guild_id, profile.alert_channel_id)
        if not chat and not alerts:
            raise RustError("Rust+ 通知需要設定目標 Discord 的私人頻道。")
        alarms = dict(profile.alarms) if alerts else {}
        account = f" · `{profile.name}`" if not profile.legacy else ""

        async with client.connect() as connection:
            watched = {}

            async def broadcast(event):
                if chat and event.HasField("team_chat"):
                    line = event.team_chat.line
                    await self.relay_message(profile.guild_id, profile.chat_channel_id,
                                             f"**Rust 隊伍**{account} · **{plain(line.name)}** · {plain(line.message, 500)}")
                if event.HasField("device") and event.device.id in watched and event.device.HasField("state"):
                    device = event.device
                    was_active = watched[device.id]
                    watched[device.id] = device.state.value
                    if device.state.value and not was_active:
                        await self.relay_message(profile.guild_id, profile.alert_channel_id,
                                                 f"🚨 **Rust+ 智慧警報**{account} · {plain(alarms[device.id])}")

            await connection.request("info")
            if chat:
                try:
                    await connection.request("team", on_broadcast=broadcast)
                except RustError as error:
                    log.warning("Rust+ team subscription: %s", error)
            for entity_id in alarms:
                try:
                    device = await connection.request("device", entity_id=entity_id, on_broadcast=broadcast)
                    if device.type == 2:
                        watched[entity_id] = device.state.value
                except RustError as error:
                    log.warning("Rust+ alarm %s: %s", entity_id, error)
            async for envelope in connection.messages():
                if envelope.HasField("broadcast"):
                    await broadcast(envelope.broadcast)

    async def relay_message(self, guild_id, channel_id, message):
        channel = self.private_channel(guild_id, channel_id)
        if channel:
            try:
                await channel.send(message, allowed_mentions=NO_MENTIONS)
            except discord.HTTPException as error:
                log.warning("Rust+ notification failed for channel %s (%s)", channel.id, error.status)

    @rcon.command(name="info", description="查看自架伺服器的玩家、排隊、FPS 與實體數")
    async def rcon_info(self, interaction: discord.Interaction):
        await self.begin_rcon(interaction)
        info = await self.admin.query("info")
        if not isinstance(info, dict):
            raise RustError("WebRCON 回傳的伺服器資訊格式有誤。")
        metrics = {"Players": "線上玩家", "MaxPlayers": "玩家上限", "Queued": "排隊人數", "Joining": "連線中",
                   "Framerate": "伺服器 FPS", "EntityCount": "實體數"}
        lines = [f"{label} · **{plain(info[key])}**" for key, label in metrics.items() if key in info]
        await interaction.followup.send(embed=display_list(lines, title=plain(info.get("Hostname") or "Rust WebRCON")),
                                        ephemeral=True)

    @rcon.command(name="players", description="查看自架伺服器目前的玩家名單與延遲")
    async def rcon_players(self, interaction: discord.Interaction):
        await self.begin_rcon(interaction)
        players = await self.admin.query("players")
        if not isinstance(players, list):
            raise RustError("WebRCON 回傳的玩家名單格式有誤。")
        lines = [f"**{plain(player.get('DisplayName') or '未知玩家', 65)}** · {plain(player.get('Ping', '?'), 15)} ms"
                 for player in players[:30] if isinstance(player, dict)]
        await interaction.followup.send(embed=display_list(lines, "目前沒有在線玩家。", f"Rust 玩家 · {len(players)} 人"),
                                        ephemeral=True)


async def setup(bot):
    await bot.add_cog(Rust(bot))
