"""Resource regressions that must not change the bot's user-facing features."""
import asyncio
import io
import threading
import unittest
from unittest.mock import AsyncMock, Mock, patch

from cogs import chat, music


class ChatTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_ask_and_mentions_share_text_transport(self):
        cog = chat.AIChat(Mock())
        session = Mock(close=AsyncMock())
        response = Mock(status=200, json=AsyncMock(return_value={
            "candidates": [{"content": {"parts": [
                {"text": "private thought", "thought": True}, {"text": "a"}, {"text": "b"}
            ]}}]
        }))
        session.post.return_value = AsyncMock()
        session.post.return_value.__aenter__.return_value = response
        with patch.object(chat, "GEMINI_API_KEY", "unit-test"), patch.object(
            chat.aiohttp, "ClientSession", return_value=session
        ) as factory:
            self.assertEqual(await cog.generate_response("question"), "ab")
            self.assertEqual(await cog.generate_response("question"), "ab")
            factory.assert_called_once()
            args, kwargs = session.post.call_args
            self.assertNotIn("unit-test", args[0])
            self.assertEqual(kwargs["headers"]["x-goog-api-key"], "unit-test")
            self.assertEqual(kwargs["json"]["contents"][0]["parts"], [{"text": "question"}])
            response.json.return_value = {"promptFeedback": {"blockReason": "SAFETY"}}
            self.assertIn("沒有", await cog.generate_response("question"))
            response.status = 429
            self.assertIn("429", await cog.generate_response("question"))
            await cog.cog_unload()
            session.close.assert_awaited_once()

    async def test_no_key_needs_no_session(self):
        cog = chat.AIChat(Mock())
        with patch.object(chat, "GEMINI_API_KEY", ""):
            self.assertIn("未設定", await cog.generate_response("question"))
            self.assertIsNone(cog.session)
            await cog.cog_unload()


class LookupBudgetTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_waiter_does_not_allow_another_running_extraction(self):
        cog = music.Music(Mock())
        entered, unblock = threading.Event(), threading.Event()
        order = []

        def lookup(query, *_):
            order.append("start " + query)
            if query == "one":
                entered.set()
                if not unblock.wait(5):
                    raise TimeoutError("test did not release lookup")
            order.append("end " + query)
            return query

        try:
            with patch.object(cog, "_extract_track_sync", side_effect=lookup):
                first = asyncio.create_task(cog._lookup("one", 1, 1, 0))
                self.assertTrue(await asyncio.to_thread(entered.wait, 2))
                first.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await first
                second = asyncio.create_task(cog._lookup("two", 2, 2, 0))
                await asyncio.sleep(0)
                unblock.set()
                self.assertEqual(await asyncio.wait_for(second, 2), "two")
                self.assertEqual(order, ["start one", "end one", "start two", "end two"])
        finally:
            unblock.set()
            await cog.cog_unload()

    def test_ffmpeg_log_read_is_bounded(self):
        class Log(io.BytesIO):
            def read(self, size=-1):
                assert 0 < size <= 16000
                return super().read(size)

        log = Log(b"x" * 100000 + b": test tail")
        tail = music.YTDLPipeAudio._read_log(log)
        self.assertEqual(len(tail), 4000)
        self.assertTrue(tail.endswith(": test tail"))
