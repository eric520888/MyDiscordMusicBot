"""Offline startup check, run from the repository root. Never connects to Discord."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def rss_mib():
    if sys.platform == "linux":
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1]) / 1024, 1)
    if sys.platform == "win32":
        size = subprocess.check_output([
            "powershell.exe", "-NoProfile", "-Command",
            f"(Get-Process -Id {os.getpid()}).WorkingSet64",
        ])
        return round(int(size.strip()) / (1024 ** 2), 1)
    return None


async def check():
    started = time.monotonic()
    from main import bot

    async with bot:
        for cog in sorted((ROOT / "cogs").glob("*.py")):
            await bot.load_extension(f"cogs.{cog.stem}")
        if "yt_dlp" in sys.modules or "google.generativeai" in sys.modules:
            raise RuntimeError("Heavy media or AI dependencies loaded on the idle path")
        report = {
            "cogs": sorted(bot.cogs),
            "prefix": sorted(c.qualified_name for c in bot.walk_commands()),
            "slash": sorted(c.qualified_name for c in bot.tree.walk_commands()),
            "load_seconds": round(time.monotonic() - started, 2),
            "rss_mib": rss_mib(),
        }
        print(json.dumps(report, ensure_ascii=True))


if __name__ == "__main__":
    asyncio.run(check())
