import asyncio
import aiohttp
from discord.ext import commands
import os

GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')
MODEL_NAME = "gemini-2.5-flash"

class AIChat(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.session = None

    async def cog_unload(self):
        if self.session is not None:
            await self.session.close()

    async def generate_response(self, prompt):
        if not GEMINI_API_KEY:
            return "腦袋空空 (未設定 API Key)"
        if self.session is None:
            self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120))
        try:
            async with self.session.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL_NAME}:generateContent",
                headers={"x-goog-api-key": GEMINI_API_KEY},
                json={"contents": [{"role": "user", "parts": [{"text": prompt}]}]},
                allow_redirects=False,
            ) as response:
                if response.status != 200:
                    return f"生成錯誤：Gemini 回覆 HTTP {response.status}。"
                data = await response.json()
            candidates = data.get("candidates") or []
            parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
            return "".join(p.get("text", "") for p in parts if not p.get("thought")) or "Gemini 沒有傳回可顯示的文字。"
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            return "生成錯誤：暫時無法取得 Gemini 回覆，請稍後再試。"

    # --- 1. 斜線指令版本 ---
    @commands.hybrid_command(name='ask', description='詢問 AI 機器人問題')
    async def ask(self, ctx, *, question: str):
        await ctx.defer() # 因為 AI 生成比較慢，先轉圈圈
        response = await self.generate_response(question)
        if len(response) > 2000:
            await ctx.send(response[:1997] + "...")
        else:
            await ctx.send(response)

    # --- 2. 傳統 Tag 觸發版本 ---
    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot: return
        if self.bot.user in message.mentions and not message.mention_everyone:
            async with message.channel.typing():
                clean_content = message.content.replace(f'<@!{self.bot.user.id}>', '').replace(f'<@{self.bot.user.id}>', '').strip()
                if not clean_content:
                    await message.channel.send("找我什麼事？")
                    return
                response = await self.generate_response(clean_content)
                if len(response) > 2000:
                    await message.channel.send(response[:2000])
                else:
                    await message.reply(response)

async def setup(bot):
    await bot.add_cog(AIChat(bot))
