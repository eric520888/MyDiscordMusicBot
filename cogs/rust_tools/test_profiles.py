import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch

import discord
from discord.ext import commands

from ..rust_game import Rust
from .clients import RustError
from .profiles import RustPlusConfigError, RustPlusProfile, load_profiles
from .protocol import message_types


def pairing(name, **overrides):
    return {"name": name, "guild_id": "100", "user_ids": ["10"], "steam_id": "76561198000000001",
            "player_token": "-123", "url": "ws://example.test:28082", **overrides}


def interaction(user_id, guild_id=100, *, roles=(), administrator=False):
    user = Mock(spec=discord.Member, id=user_id)
    user.guild_permissions = discord.Permissions(administrator=administrator)
    user.get_role.side_effect = lambda role_id: object() if role_id in roles else None
    return SimpleNamespace(user=user, guild_id=guild_id, response=AsyncMock(), followup=AsyncMock())


class RustPlusConfigTests(TestCase):
    def test_legacy_defaults_to_admins_and_configured_role(self):
        config = {"RUST_GUILD_ID": "100", "RUST_PLUS_ROLE_ID": "5", "RUST_PLUS_STEAM_ID": "76561198000000001",
                  "RUST_PLUS_PLAYER_TOKEN": "-123", "RUST_PLUS_URL": "ws://example.test:28082"}
        with patch.dict("os.environ", config, clear=True):
            profile, = load_profiles()
        self.assertEqual(profile.name, "default")
        self.assertTrue(profile.allows(interaction(10, administrator=True).user))
        self.assertTrue(profile.allows(interaction(10, roles=(5,)).user))
        self.assertFalse(profile.allows(interaction(10).user))

    def test_configuration_errors_redact_input_and_reject_duplicate_names(self):
        entries = [pairing("main"), pairing("Main")]
        with patch.dict("os.environ", {"RUST_PLUS_PROFILES": json.dumps(entries)}, clear=True):
            with self.assertRaisesRegex(RustPlusConfigError, "第 2 組.*重複"):
                load_profiles()
        entries[1]["player_token"] = "SECRET-INVALID-TOKEN"
        with patch.dict("os.environ", {"RUST_PLUS_PROFILES": json.dumps(entries)}, clear=True):
            with self.assertRaisesRegex(RustPlusConfigError, "第 2 組.*player_token") as result:
                load_profiles()
            self.assertNotIn(entries[1]["player_token"], str(result.exception))


class RustPlusAccountTests(IsolatedAsyncioTestCase):
    async def test_registered_commands_use_only_authorized_profiles(self):
        entries = [pairing("main"), pairing("alt", user_ids=["11"], role_ids=["5"],
                                           steam_id="76561198000000002", player_token="321"),
                   pairing("main", guild_id="200")]
        with patch.dict("os.environ", {"RUST_PLUS_PROFILES": json.dumps(entries)}, clear=True):
            bot = commands.Bot(command_prefix="!", intents=discord.Intents.none(), help_command=None)
            async with bot:
                await bot.load_extension("cogs.rust_game")
                cog = bot.get_cog("Rust")
                group = bot.tree.get_command("rust").get_command("plus")
                cmd = group.get_command("send")
                self.assertTrue(next(option for option in cmd.parameters if option.name == "profile").autocomplete)

                main = interaction(10, administrator=True)
                self.assertEqual([choice.value for choice in await cog.autocomplete_plus_profile(main, "")], ["main"])
                with self.assertRaises(RustError):
                    await cog.begin_plus(main, "alt")
                self.assertEqual(await cog.autocomplete_plus_profile(interaction(10, 300), ""), [])
                account, primary_client = await cog.begin_plus(main, None)
                self.assertEqual((account.name, primary_client.credentials.steam_id), ("main", 76561198000000001))

                both = interaction(10, roles=(5,))
                with self.assertRaises(RustError):
                    await cog.begin_plus(both, None)
                account, alt_client = await cog.begin_plus(both, "alt")
                self.assertEqual((account.name, alt_client.credentials.steam_id, alt_client.credentials.player_token),
                                 ("alt", 76561198000000002, 321))
                with patch.object(alt_client, "query", new_callable=AsyncMock) as send_alt:
                    with patch.object(primary_client, "query", new_callable=AsyncMock) as send_primary:
                        await cmd.callback(cog, both, "hello", True, "alt")
                    send_alt.assert_awaited_once_with("clan_send", value="hello")
                    send_primary.assert_not_called()
                self.assertTrue(both.followup.send.await_args.kwargs["ephemeral"])

    async def test_alarm_listeners_use_their_own_channels_with_the_same_entity_id(self):
        cog = Rust(Mock())
        cog.private_channel = Mock(return_value=object())
        cog.relay_message = AsyncMock()
        main = RustPlusProfile.from_record(pairing("main", alert_channel_id="90", alarms={"1": "main door"}))
        alt = RustPlusProfile.from_record(pairing("alt", alert_channel_id="91", alarms={"1": "alt door"}))

        async def events():
            _, envelope_type = message_types()
            envelope = envelope_type()
            envelope.broadcast.device.id = 1
            envelope.broadcast.device.state.value = True
            yield envelope

        @asynccontextmanager
        async def connect():
            response = SimpleNamespace(type=2, state=SimpleNamespace(value=False))
            yield SimpleNamespace(request=AsyncMock(return_value=response), messages=events)

        await asyncio.gather(cog.listen_plus(main, SimpleNamespace(connect=connect)),
                             cog.listen_plus(alt, SimpleNamespace(connect=connect)))
        messages = {(guild, channel): content for (guild, channel, content), _ in cog.relay_message.await_args_list}
        self.assertEqual(set(messages), {(100, 90), (100, 91)})
        self.assertIn("main door", messages[100, 90])
        self.assertIn("alt door", messages[100, 91])

    async def test_notification_channels_are_private_and_in_the_selected_guild(self):
        bot = Mock()
        cog = Rust(bot)
        channel = Mock(spec=discord.TextChannel, guild=SimpleNamespace(id=100, default_role=object()))
        channel.send = AsyncMock()
        channel.permissions_for.return_value = discord.Permissions(view_channel=False)
        bot.get_channel.return_value = channel
        await cog.relay_message(200, 90, "wrong guild")
        await cog.relay_message(100, 90, "private")
        channel.permissions_for.return_value = discord.Permissions(view_channel=True)
        await cog.relay_message(100, 90, "public")
        channel.send.assert_awaited_once()
        self.assertEqual(channel.send.await_args.args, ("private",))
