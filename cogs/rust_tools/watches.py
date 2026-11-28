import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .clients import RustError, env


class WipeWatches:
    def __init__(self):
        self.path = Path(env("RUST_STATE_DB") or "secrets/rust-watches.sqlite3")
        self.initialized = False

    @contextmanager
    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            if not self.initialized:
                db.execute("""CREATE TABLE IF NOT EXISTS wipe_watches (
                    guild_id INTEGER, server_id TEXT, channel_id INTEGER, last_wipe INTEGER,
                    PRIMARY KEY (guild_id, server_id)
                )""")
                self.initialized = True
            yield db

    def add(self, guild_id, server_id, channel_id, last_wipe):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            ids = db.execute("SELECT server_id FROM wipe_watches WHERE guild_id = ?", (guild_id,))
            server_ids = {row[0] for row in ids}
            if len(server_ids) >= 10 and server_id not in server_ids:
                raise RustError("這個 Discord 伺服器已訂閱 10 個 Rust 伺服器。")
            db.execute("""INSERT INTO wipe_watches VALUES (?, ?, ?, ?)
                ON CONFLICT (guild_id, server_id) DO UPDATE SET channel_id = excluded.channel_id
            """, (guild_id, server_id, channel_id, last_wipe))

    def remove(self, guild_id, server_id):
        with self.connect() as db:
            return bool(db.execute("DELETE FROM wipe_watches WHERE guild_id = ? AND server_id = ?",
                                   (guild_id, server_id)).rowcount)

    def for_guild(self, guild_id):
        with self.connect() as db:
            return db.execute("""SELECT server_id, channel_id FROM wipe_watches
                WHERE guild_id = ? ORDER BY server_id""", (guild_id,)).fetchall()

    def all(self):
        with self.connect() as db:
            return db.execute("SELECT guild_id, server_id FROM wipe_watches").fetchall()

    def current(self, guild_id, server_id):
        with self.connect() as db:
            return db.execute("SELECT channel_id, last_wipe FROM wipe_watches WHERE guild_id = ? AND server_id = ?",
                              (guild_id, server_id)).fetchone()

    def acknowledge(self, guild_id, server_id, wipe):
        with self.connect() as db:
            db.execute("UPDATE wipe_watches SET last_wipe = ? WHERE guild_id = ? AND server_id = ?",
                       (wipe, guild_id, server_id))
