import asyncio
import base64
import json
import os
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

import aiohttp
from yarl import URL

from .protocol import message_types


class RustError(Exception):
    """An error that can be displayed in Discord."""


def env(name):
    return os.getenv(name, "").strip()


def env_id(name):
    value = env(name)
    return int(value) if value.isascii() and value.isdecimal() and len(value) <= 20 else 0


def timestamp(value):
    if isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if moment.tzinfo is not None:
                return int(moment.timestamp())
        except (ValueError, OverflowError, OSError):
            pass
    return None


@dataclass(frozen=True)
class PublicServer:
    id: str
    attrs: dict

    @classmethod
    def from_record(cls, record):
        return cls(str(record["id"]), record["attributes"])

    @property
    def name(self):
        return self.attrs.get("name") or "Rust 伺服器"

    @property
    def url(self):
        return f"https://www.battlemetrics.com/servers/rust/{self.id}"

    @property
    def details(self):
        return self.attrs.get("details") or {}

    @property
    def wipe(self):
        return timestamp(self.details.get("rust_last_wipe"))


class BattleMetrics:
    def __init__(self, session):
        self.session = session
        self.requests = asyncio.Semaphore(4)

    async def get(self, path, params=None):
        token = env("RUST_BATTLEMETRICS_TOKEN")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            async with self.requests, self.session.get(
                f"https://api.battlemetrics.com/servers{path}", params=params, headers=headers
            ) as response:
                if response.status == 404:
                    raise RustError("BattleMetrics 找不到這個伺服器。")
                if response.status in {401, 403}:
                    raise RustError("BattleMetrics 拒絕查詢，請檢查 API 存取權限或 Bot 的出口 IP。")
                if response.status == 429:
                    raise RustError("BattleMetrics 查詢過於頻繁，請稍後再試。")
                response.raise_for_status()
                return (await response.json())["data"]
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError, TypeError):
            raise RustError("目前無法取得 BattleMetrics 資料，請稍後再試。") from None

    async def search(self, name):
        rows = await self.get("", {
            "filter[game]": "rust", "filter[search]": name, "sort": "-players", "page[size]": "5",
        })
        return [PublicServer.from_record(row) for row in rows]

    async def server(self, server_id):
        row = await self.get(f"/{server_id}")
        try:
            info = PublicServer.from_record(row)
            game = row["relationships"]["game"]["data"]["id"]
        except (KeyError, TypeError):
            raise RustError("BattleMetrics 回傳無法讀取的伺服器資料。") from None
        if game != "rust":
            raise RustError("這個 BattleMetrics ID 不屬於 Rust 伺服器。")
        return info


@asynccontextmanager
async def socket(session, url, service, **options):
    try:
        connection = await asyncio.wait_for(
            session.ws_connect(url, heartbeat=25, timeout=aiohttp.ClientWSTimeout(ws_close=3), **options), 10
        )
        async with connection:
            yield connection
    except aiohttp.WSServerHandshakeError as error:
        if error.status in {401, 403, 404}:
            raise RustError(f"{service} 拒絕連線，請確認伺服器設定與憑證。") from None
        raise RustError(f"{service} 連線失敗（HTTP {error.status}）。") from None
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError):
        raise RustError(f"{service} 連線或讀取失敗，請確認主機可連線後再試。") from None


def ws_url(value):
    url = URL(value)
    if (url.scheme not in {"ws", "wss"} or not url.host or url.user is not None
            or url.password is not None or url.query or url.fragment):
        raise ValueError("WebSocket URL")
    return url


@dataclass(frozen=True)
class CompanionCredentials:
    steam_id: int
    player_token: int = field(repr=False)
    direct_url: URL | None = field(default=None, repr=False)
    server_id: UUID | None = None
    auth_token: str = field(default="", repr=False)

    def endpoint(self):
        if self.server_id:
            url = URL(f"wss://companion-rust.facepunch.com/socket/{self.server_id}").with_query(
                v=str(int(time.time() * 1000))
            )
            token = base64.urlsafe_b64encode(self.auth_token.encode()).decode().rstrip("=")
            return url, {"protocols": ("rustplus.auth.v1", token), "origin": "https://app.playrust.com"}
        return self.direct_url, {}


class Companion:
    def __init__(self, session, credentials):
        self.session = session
        self.credentials = credentials
        self.requests = asyncio.Semaphore(2)

    @asynccontextmanager
    async def connect(self):
        url, options = self.credentials.endpoint()
        try:
            request, envelope = message_types()
        except (ImportError, AttributeError):
            raise RustError("Rust+ 需要 protobuf 4.22 或更新版本。") from None
        async with socket(self.session, url, "Rust+", max_msg_size=32 * 1024 * 1024, **options) as connection:
            yield CompanionConnection(connection, request, envelope,
                                      self.credentials.steam_id, self.credentials.player_token)

    async def query(self, field, **options):
        async with self.requests, self.connect() as connection:
            return await connection.request(field, **options)


class CompanionConnection:
    def __init__(self, socket, request_type, envelope_type, steam_id, player_token):
        self.socket = socket
        self.request_type = request_type
        self.envelope_type = envelope_type
        self.steam_id = steam_id
        self.player_token = player_token
        self.sequence = 0

    async def messages(self):
        from google.protobuf.message import DecodeError

        async for frame in self.socket:
            if frame.type == aiohttp.WSMsgType.BINARY:
                try:
                    yield self.envelope_type.FromString(frame.data)
                except DecodeError:
                    raise RustError("Rust+ 回傳無法讀取的資料。") from None
            elif frame.type == aiohttp.WSMsgType.ERROR:
                break
        raise RustError("Rust+ 已中斷連線。")

    async def request(self, field, *, entity_id=0, value=None, on_broadcast=None):
        self.sequence += 1
        request = self.request_type(seq=self.sequence, player_id=self.steam_id,
                                    player_token=self.player_token, entity_id=entity_id)
        command = getattr(request, field)
        if field in {"send", "clan_send"}:
            command.message = value
        elif field == "switch":
            command.value = value
        command.SetInParent()
        await self.socket.send_bytes(request.SerializeToString())
        return await asyncio.wait_for(self.response(field, on_broadcast), 12)

    async def response(self, field, on_broadcast):
        expected = "success" if field in {"send", "clan_send", "switch"} else field
        async for envelope in self.messages():
            if envelope.HasField("broadcast") and on_broadcast:
                await on_broadcast(envelope.broadcast)
            if not envelope.HasField("response") or envelope.response.seq != self.sequence:
                continue
            reply = envelope.response
            if reply.HasField("error"):
                reason = reply.error.message
                if reason in {"access_denied", "not_found", "rate_limit", "no_team", "no_clan", "not_paired"}:
                    raise RustError(f"Rust+ 拒絕請求（{reason}）。")
                raise RustError("Rust+ 拒絕請求，請確認遊戲內權限、配對或裝置是否仍有效。")
            if reply.HasField(expected):
                return getattr(reply, expected)
            if expected == "success":
                # Some server builds acknowledge writes with only the sequence number.
                return None
            raise RustError("Rust+ 回覆缺少所需資料。")


class WebRcon:
    commands = {"info": "serverinfo", "players": "playerlist"}

    def __init__(self, session):
        self.session = session

    async def query(self, operation):
        try:
            endpoint = ws_url(env("RUST_RCON_URL"))
            password = env("RUST_RCON_PASSWORD")
            if not password or any(char in password for char in "/?#%\\") or password in {".", ".."}:
                raise ValueError("RCON password")
            endpoint = endpoint.with_path(f"{endpoint.path.rstrip('/')}/{password}")
        except ValueError:
            raise RustError("WebRCON 尚未設定或環境變數有誤。") from None
        async with socket(self.session, endpoint, "WebRCON") as connection:
            await connection.send_json({"Identifier": 1, "Message": self.commands[operation], "Name": "WebRcon"})
            try:
                return await asyncio.wait_for(self.response(connection), 10)
            except (ValueError, TypeError):
                raise RustError("WebRCON 回傳無法讀取的資料。") from None

    @staticmethod
    async def response(connection):
        async for frame in connection:
            if frame.type != aiohttp.WSMsgType.TEXT:
                continue
            reply = json.loads(frame.data)
            if isinstance(reply, dict) and reply.get("Identifier") == 1:
                data = json.loads(reply.get("Message"))
                if isinstance(data, (dict, list)):
                    return data
                break
        raise RustError("WebRCON 沒有回傳有效查詢結果。")
