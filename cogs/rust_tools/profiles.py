import json
import re
from dataclasses import dataclass, field
from uuid import UUID

from .clients import CompanionCredentials, env, env_id, ws_url


class RustPlusConfigError(ValueError):
    """Configuration error whose text excludes credentials and input values."""


def number(value, field_name, minimum=1, maximum=2**64 - 1):
    if not re.fullmatch(r"-?[0-9]{1,20}", str(value)):
        raise RustPlusConfigError(field_name)
    parsed = int(value)
    if not minimum <= parsed <= maximum:
        raise RustPlusConfigError(field_name)
    return parsed


def text_setting(record, name):
    value = record.get(name, "")
    if not isinstance(value, str):
        raise RustPlusConfigError(name)
    return value.strip()


def access_ids(record, name):
    values = record.get(name, [])
    if not isinstance(values, list):
        raise RustPlusConfigError(name)
    return frozenset(number(value, name) for value in values)


def alarm_settings(record):
    alarms = record.get("alarms", {})
    if not isinstance(alarms, dict) or len(alarms) > 10:
        raise RustPlusConfigError("alarms（最多 10 個）")
    return tuple((number(key, "alarms 的 entityId"), text_setting(alarms, key) or key) for key in alarms)


def credentials_from(record):
    steam_id = number(record.get("steam_id"), "steam_id")
    token = number(record.get("player_token"), "player_token", -(2**31), 2**31 - 1)
    if token == 0:
        raise RustPlusConfigError("player_token")

    server_id = text_setting(record, "server_id")
    auth_token = text_setting(record, "auth_token")
    if server_id or auth_token:
        if not auth_token:
            raise RustPlusConfigError("auth_token")
        try:
            relay_id = UUID(server_id)
        except ValueError:
            raise RustPlusConfigError("server_id") from None
        return CompanionCredentials(steam_id, token, server_id=relay_id, auth_token=auth_token)

    try:
        direct_url = ws_url(text_setting(record, "url"))
    except ValueError:
        raise RustPlusConfigError("url") from None
    return CompanionCredentials(steam_id, token, direct_url=direct_url)


@dataclass(frozen=True)
class RustPlusProfile:
    name: str
    guild_id: int
    credentials: CompanionCredentials = field(repr=False)
    user_ids: frozenset[int] = frozenset()
    role_ids: frozenset[int] = frozenset()
    chat_channel_id: int | None = None
    alert_channel_id: int | None = None
    alarms: tuple[tuple[int, str], ...] = ()
    legacy: bool = False

    def allows(self, member):
        return ((self.legacy and member.guild_permissions.administrator)
                or member.id in self.user_ids
                or any(member.get_role(role_id) is not None for role_id in self.role_ids))

    @classmethod
    def from_record(cls, record):
        if not isinstance(record, dict):
            raise RustPlusConfigError("配對設定必須是物件")
        name = text_setting(record, "name").casefold()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", name):
            raise RustPlusConfigError("name")
        guild_id = number(record.get("guild_id"), "guild_id")
        user_ids = access_ids(record, "user_ids")
        role_ids = access_ids(record, "role_ids")
        if guild_id in role_ids or not (user_ids or role_ids):
            raise RustPlusConfigError("user_ids / role_ids（須指定使用者或身分組，且排除 @everyone）")

        chat = record.get("chat_channel_id")
        alerts = record.get("alert_channel_id")
        return cls(name, guild_id, credentials_from(record), user_ids, role_ids,
                   None if chat is None else number(chat, "chat_channel_id"),
                   None if alerts is None else number(alerts, "alert_channel_id"),
                   alarm_settings(record))


def legacy_profile():
    credentials = {
        "steam_id": env("RUST_PLUS_STEAM_ID"),
        "player_token": env("RUST_PLUS_PLAYER_TOKEN"),
        "server_id": env("RUST_PLUS_SERVER_ID"),
        "auth_token": env("RUST_PLUS_AUTH_TOKEN"),
        "url": env("RUST_PLUS_URL"),
    }
    if not any(credentials.values()):
        return ()

    guild_id = number(env("RUST_GUILD_ID"), "RUST_GUILD_ID")
    role = env_id("RUST_PLUS_ROLE_ID")
    alert_channel_id = env_id("RUST_PLUS_ALERT_CHANNEL_ID") or None
    alarms = {}
    if alert_channel_id:
        for setting in env("RUST_PLUS_ALARM_IDS").split(",")[:10]:
            key, _, label = setting.partition(":")
            if key.strip():
                alarms[key.strip()] = label.strip()
    return (RustPlusProfile(
        "default", guild_id, credentials_from(credentials),
        role_ids=frozenset({role}) if role and role != guild_id else frozenset(),
        chat_channel_id=env_id("RUST_PLUS_CHAT_CHANNEL_ID") or None,
        alert_channel_id=alert_channel_id,
        alarms=alarm_settings({"alarms": alarms}), legacy=True,
    ),)


def load_profiles():
    setting = env("RUST_PLUS_PROFILES")
    if not setting:
        return legacy_profile()

    try:
        records = json.loads(setting)
    except (ValueError, RecursionError):
        raise RustPlusConfigError("RUST_PLUS_PROFILES 必須是 JSON 陣列") from None
    if not isinstance(records, list):
        raise RustPlusConfigError("RUST_PLUS_PROFILES 必須是 JSON 陣列")

    profiles = {}
    for index, record in enumerate(records, start=1):
        try:
            profile = RustPlusProfile.from_record(record)
        except RustPlusConfigError as error:
            raise RustPlusConfigError(f"第 {index} 組設定有誤（{error}）") from None
        key = (profile.guild_id, profile.name)
        if key in profiles:
            raise RustPlusConfigError(f"第 {index} 組設定與同一 Discord 伺服器中的配對名稱重複")
        profiles[key] = profile
    return tuple(profiles.values())
