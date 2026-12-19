"""Chef's Kitchen fake-reddit bot.

Reads votes (reactions) on every post in the forum. Each ranking channel
(hot, top-today, ... top-all-time) holds a header message plus one card per
post (#1 at the top). The bot edits those same messages in place and only the
ones that changed, so there are never duplicates.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import sqlite3
import sys
import time

import discord
from discord.ext import tasks

from honeypot import DELETE_SECONDS, DM_TEXT, is_exempt, log_text
from ranking import (Post, board_items, build_board, compute_gain,
                     hall_of_fame_due)

BASE = os.path.dirname(os.path.abspath(__file__))

# Thai text in the console window (Windows defaults to cp1252).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.StreamHandler(sys.stdout),
              logging.FileHandler(os.path.join(BASE, "bot.log"), encoding="utf-8")],
)
log = logging.getLogger("chefbot")


def load_env() -> None:
    path = os.path.join(BASE, ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


with open(os.path.join(BASE, "config.json"), encoding="utf-8") as f:
    CFG = json.load(f)

SNAPSHOT_KEEP = 48 * 3600


def _norm(s: str) -> str:
    return s.replace("️", "").strip().lower()


def emoji_matches(emoji) -> bool:
    target = _norm(CFG["vote_emoji"])
    if isinstance(emoji, str):
        return _norm(emoji) == target
    # Custom emoji: allow its name, its id, or the full <:name:id> text in config.
    return target in (_norm(getattr(emoji, "name", "") or ""),
                      str(getattr(emoji, "id", "")), _norm(str(emoji)))


def _frame(url: str, fmt: str) -> str:
    """Discord's media proxy turns a video (or animated GIF) into its first frame
    when asked for ?format=jpeg / png."""
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}format={fmt}"


def find_media(msg: discord.Message) -> tuple[str | None, str, str]:
    """Picture for a post's card. Returns (picture, kind, play_url).

    - image: the image itself
    - GIF upload: its first frame
    - video upload: its first frame
    - Tenor / Giphy / YouTube / other links: the preview picture Discord made
    play_url is always "" now (bare links above cards looked bad).
    """
    for a in msg.attachments:
        ctype = (a.content_type or "").lower()
        if ctype == "image/gif":
            return _frame(a.proxy_url, "png"), "gif", ""
        if ctype.startswith("image/"):
            return a.url, "image", ""
        if ctype.startswith("video/"):
            return _frame(a.proxy_url, "jpeg"), "video", ""
    for e in msg.embeds:
        thumb = getattr(e.thumbnail, "url", None)
        image = getattr(e.image, "url", None)
        if e.type == "gifv":
            # Tenor/Giphy: the thumbnail is a still of the GIF.
            pic = thumb or image
            if pic:
                return pic, "gif", ""
        if e.type == "video":
            pic = thumb or image
            if pic:
                return pic, "video", ""
    for e in msg.embeds:
        pic = getattr(e.image, "url", None) or getattr(e.thumbnail, "url", None)
        if pic:
            return pic, "link", ""
    return None, "", ""


def page_to_embed(page: dict, stamp: bool = False) -> discord.Embed:
    embed = discord.Embed(title=page.get("title") or None, url=page.get("url") or None,
                          description=page.get("description") or None,
                          color=page.get("color"))
    if page.get("author"):
        # The "#1 · 11 reactions" line is a link to the post too.
        embed.set_author(name=page["author"], url=page.get("author_url") or None)
    if page.get("image"):
        embed.set_image(url=page["image"])
    if page.get("footer"):
        embed.set_footer(text=page["footer"])
    if stamp:
        embed.timestamp = discord.utils.utcnow()
    return embed


class Store:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS posts (
                thread_id INTEGER PRIMARY KEY, forum_id INTEGER, title TEXT,
                author TEXT, created_ts REAL, votes INTEGER, tags TEXT,
                url TEXT, image TEXT, deleted INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS snapshots (
                thread_id INTEGER, ts REAL, votes INTEGER);
            CREATE INDEX IF NOT EXISTS snap_idx ON snapshots(thread_id, ts);
            CREATE TABLE IF NOT EXISTS board_pages (
                channel_id INTEGER PRIMARY KEY, message_ids TEXT, hash TEXT);
            CREATE TABLE IF NOT EXISTS hof (
                thread_id INTEGER PRIMARY KEY, message_id INTEGER);
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
        """)
        # Columns added later (older saved data won't have them yet).
        for col, kind in (("content", "TEXT"), ("media_kind", "TEXT"), ("comments", "INTEGER"),
                          ("play_url", "TEXT")):
            try:
                self.db.execute(f"ALTER TABLE posts ADD COLUMN {col} {kind}")
            except sqlite3.OperationalError:
                pass
        self.db.commit()

    def get_meta(self, key: str, default: str = "") -> str:
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_meta(self, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, value))
        self.db.commit()

    def upsert_post(self, forum_id: int, p: Post, now: float) -> None:
        self.db.execute("""
            INSERT INTO posts (thread_id, forum_id, title, author, created_ts, votes, tags, url,
                               image, deleted, content, media_kind, comments, play_url)
            VALUES (?,?,?,?,?,?,?,?,?,0,?,?,?,?)
            ON CONFLICT(thread_id) DO UPDATE SET title=excluded.title, author=excluded.author,
                votes=excluded.votes, tags=excluded.tags, url=excluded.url,
                image=excluded.image, deleted=0, content=excluded.content,
                media_kind=excluded.media_kind, comments=excluded.comments,
                play_url=excluded.play_url
        """, (p.thread_id, forum_id, p.title, p.author, p.created_ts, p.votes,
              json.dumps(p.tags, ensure_ascii=False), p.url, p.image,
              p.content, p.media_kind, p.comments, p.play_url))
        self.db.execute("INSERT INTO snapshots VALUES (?,?,?)", (p.thread_id, now, p.votes))

    def mark_deleted(self, thread_id: int) -> None:
        self.db.execute("UPDATE posts SET deleted=1 WHERE thread_id=?", (thread_id,))
        self.db.commit()

    def load_posts(self, forum_id: int, now: float) -> list[Post]:
        rows = self.db.execute("""
            SELECT thread_id, title, author, created_ts, votes, tags, url, image,
                   content, media_kind, comments, play_url
            FROM posts WHERE forum_id=? AND deleted=0""", (forum_id,)).fetchall()
        posts = []
        for (tid, title, author, created, votes, tags, url, image,
             content, media_kind, comments, play_url) in rows:
            snaps = self.db.execute(
                "SELECT ts, votes FROM snapshots WHERE thread_id=?", (tid,)).fetchall()
            p = Post(tid, title, author, created, votes, json.loads(tags or "[]"), url, image,
                     content=content or "", media_kind=media_kind or "", comments=comments or 0,
                     play_url=play_url or "")
            p.gain = compute_gain(snaps, votes, created, now)
            posts.append(p)
        return posts

    def prune(self, now: float) -> None:
        self.db.execute("DELETE FROM snapshots WHERE ts < ?", (now - SNAPSHOT_KEEP,))
        self.db.commit()

    def board(self, channel_id: int) -> tuple[list[int], list[str]]:
        """Message ids in the channel (top to bottom) and a hash of what each one shows."""
        row = self.db.execute(
            "SELECT message_ids, hash FROM board_pages WHERE channel_id=?", (channel_id,)).fetchone()
        if not row:
            return [], []
        try:
            hashes = json.loads(row[1])
        except (TypeError, ValueError):
            hashes = []
        if not isinstance(hashes, list):
            hashes = []  # saved by an older version: re-draw everything once
        return json.loads(row[0]), hashes

    def save_board(self, channel_id: int, message_ids: list[int], hashes: list[str]) -> None:
        self.db.execute("INSERT OR REPLACE INTO board_pages VALUES (?,?,?)",
                        (channel_id, json.dumps(message_ids), json.dumps(hashes)))
        self.db.commit()

    def hof_ids(self) -> set[int]:
        return {r[0] for r in self.db.execute("SELECT thread_id FROM hof")}

    def add_hof(self, thread_id: int, message_id: int) -> None:
        self.db.execute("INSERT OR IGNORE INTO hof VALUES (?,?)", (thread_id, message_id))
        self.db.commit()


class RankBot(discord.Client):
    def __init__(self, once: bool = False, read_content: bool = True,
                 run_minutes: float = 0) -> None:
        intents = discord.Intents.default()
        # Needed to see a post's text, pictures and videos (turn on "Message
        # Content Intent" in the Discord Developer Portal).
        intents.message_content = read_content
        # Silent bot: always shows offline, never pings anyone.
        super().__init__(intents=intents,
                         status=discord.Status.invisible,
                         allowed_mentions=discord.AllowedMentions.none())
        self.once = once
        self.run_minutes = run_minutes
        self.ran_once = False
        self.store = Store(os.environ.get("STATE_PATH") or os.path.join(BASE, "state.db"))
        self.warned: set[int] = set()
        self.checked_boards: set[int] = set()  # boards checked for stray cards since start
        self.names: dict[int, str] = {}  # author id -> server nickname

    async def setup_hook(self) -> None:
        if not self.once:
            self.cycle.change_interval(minutes=CFG["update_minutes"])
            self.cycle.start()
        if self.run_minutes:
            self.loop.create_task(self._stop_after(self.run_minutes))

    async def _stop_after(self, minutes: float) -> None:
        await asyncio.sleep(minutes * 60)
        log.info("ครบ %s นาที ปิดบอท (GitHub จะเปิดรอบใหม่ต่อ)", minutes)
        await self.close()

    async def on_ready(self) -> None:
        if self.once and self.ran_once:
            return
        perms = discord.Permissions(view_channel=True, send_messages=True, embed_links=True,
                                    read_message_history=True)
        url = discord.utils.oauth_url(self.user.id, permissions=perms, scopes=("bot",))
        log.info("Logged in as %s%s", self.user, " (run-once mode)" if self.once else "")
        log.info("ลิงก์เชิญบอทเข้าเซิร์ฟเวอร์ (Invite link): %s", url)
        if not self.guilds:
            log.warning("บอทยังไม่อยู่ในเซิร์ฟเวอร์ไหนเลย เปิดลิงก์ด้านบนเพื่อเชิญบอท")
        if self.once:
            self.ran_once = True
            try:
                await self.run_cycle()
            finally:
                await self.close()

    async def on_raw_thread_delete(self, payload: discord.RawThreadDeleteEvent) -> None:
        self.store.mark_deleted(payload.thread_id)

    # ---------- honeypot (trap channel) ----------
    def _channel(self, guild: discord.Guild, name: str):
        want = _norm(name or "")
        return next((c for c in guild.text_channels if _norm(c.name) == want), None) if want else None

    async def on_message(self, msg: discord.Message) -> None:
        trap = CFG.get("honeypot_channel")
        if not trap or msg.guild is None or msg.author.bot:
            return
        if _norm(getattr(msg.channel, "name", "")) != _norm(trap):
            return
        member = msg.author if isinstance(msg.author, discord.Member) else None
        if member is None:
            return
        perms = msg.channel.permissions_for(member)
        if is_exempt(is_bot=member.bot, is_owner=member.id == msg.guild.owner_id,
                     can_manage_messages=perms.manage_messages, is_admin=perms.administrator,
                     role_names=[r.name for r in member.roles],
                     safe_roles=CFG.get("honeypot_safe_roles", [])):
            return
        await self.spring_trap(msg, member)

    async def spring_trap(self, msg: discord.Message, member: discord.Member) -> None:
        guild = msg.guild
        reason = "Honeypot: posted in the trap channel (likely a hacked account / spam bot)"
        try:
            await member.send(DM_TEXT.format(guild=guild.name))
        except discord.HTTPException:
            pass  # DMs closed: nothing to do
        ok = True
        action = "softban (เตะ + ลบข้อความ 24 ชม.)"
        try:
            await guild.ban(member, reason=reason, delete_message_seconds=DELETE_SECONDS)
            if CFG.get("honeypot_action", "softban") == "softban":
                await guild.unban(member, reason="Honeypot softban: unban so they can rejoin later")
            else:
                action = "ban (แบนถาวร + ลบข้อความ 24 ชม.)"
        except discord.HTTPException as e:
            ok = False
            log.warning("Honeypot: จัดการ %s ไม่ได้: %s", member, e)
            try:
                await msg.delete()
            except discord.HTTPException:
                pass
        age = None
        if member.created_at:
            age = (discord.utils.utcnow() - member.created_at).days
        log.info("Honeypot: %s %s (%s)", action, member, "ok" if ok else "failed")
        log_ch = self._channel(guild, CFG.get("mod_log_channel", ""))
        if log_ch is not None:
            try:
                await log_ch.send(log_text(str(member), member.id, age, msg.content, action, ok),
                                  silent=True)
            except discord.HTTPException:
                pass

    # ---------- finding the channels ----------
    def find_setup(self, guild: discord.Guild):
        # Start from the forum, not the category name, so the category can be
        # renamed freely. category_name only decides if two forums share a name.
        want_forum = _norm(CFG["forum_channel"])
        want_cat = _norm(CFG.get("category_name", ""))
        forums = [f for f in guild.forums
                  if _norm(f.name) == want_forum and f.category is not None]
        if not forums:
            return None
        board_names = {_norm(n) for n in CFG["boards"].values()}
        forum = max(forums, key=lambda f: (
            _norm(f.category.name) == want_cat,
            sum(_norm(ch.name) in board_names for ch in f.category.channels)))
        by_name = {_norm(ch.name): ch for ch in forum.category.channels}
        boards = {}
        for key, name in CFG["boards"].items():
            ch = by_name.get(_norm(name))
            if isinstance(ch, discord.TextChannel):
                boards[key] = ch
        hof = by_name.get(_norm(CFG.get("hall_of_fame_channel", "")))
        if not isinstance(hof, discord.TextChannel) or not CFG.get("hall_of_fame_enabled", True):
            hof = None
        return forum, boards, hof

    # ---------- reading votes ----------
    async def author_name(self, guild: discord.Guild, author) -> str:
        """Server nickname, looked up once per start.

        Discord only sometimes includes the nickname with a message. Without this
        the name flips between two versions and cards are rewritten for nothing.
        """
        if author.id in self.names:
            return self.names[author.id]
        name = author.display_name
        if not isinstance(author, discord.Member):
            try:
                name = (await guild.fetch_member(author.id)).display_name
            except discord.NotFound:
                pass  # left the server: keep the normal name
            except discord.HTTPException:
                return name  # try again next time
        self.names[author.id] = name
        return name

    async def read_post(self, thread: discord.Thread) -> Post | None:
        try:
            msg = thread.starter_message or await thread.fetch_message(thread.id)
        except discord.NotFound:
            self.store.mark_deleted(thread.id)
            return None
        except discord.HTTPException as e:
            log.warning("อ่านโพสต์ %s ไม่ได้: %s", thread.id, e)
            return None
        votes = await self.count_votes(msg)
        image, kind, play = find_media(msg)
        return Post(
            thread_id=thread.id, title=thread.name,
            author=await self.author_name(thread.guild, msg.author),
            created_ts=(thread.created_at or msg.created_at).timestamp(), votes=votes,
            tags=[t.name for t in thread.applied_tags], url=thread.jump_url, image=image,
            content=msg.content or "", media_kind=kind, play_url=play,
            comments=max((thread.message_count or 0), 0))

    async def count_votes(self, msg: discord.Message) -> int:
        """Votes on a post.

        count_all_reactions = true: every person who reacted with ANY emoji is
        one vote (reacting with 3 emojis still counts once). Bots don't count.
        Otherwise only the vote_emoji counts.
        """
        if not CFG.get("count_all_reactions", False):
            return sum(r.count for r in msg.reactions if emoji_matches(r.emoji))
        voters: set[int] = set()
        try:
            for r in msg.reactions:
                async for user in r.users(limit=None):
                    if not user.bot:
                        voters.add(user.id)
        except discord.HTTPException as e:
            log.warning("อ่านคนกดรีแอคโพสต์ %s ไม่ได้ (%s) ใช้จำนวนรวมแทน", msg.id, e)
            return max((r.count for r in msg.reactions), default=0)
        return len(voters)

    async def scan_forum(self, forum: discord.ForumChannel, include_archived: bool, now: float) -> int:
        threads = {t.id: t for t in forum.threads}
        if include_archived:
            try:
                async for t in forum.archived_threads(limit=None):
                    threads.setdefault(t.id, t)
            except discord.HTTPException as e:
                log.warning("อ่านโพสต์เก่าไม่ได้: %s", e)
        count = 0
        for t in threads.values():
            p = await self.read_post(t)
            if p is not None:
                self.store.upsert_post(forum.id, p, now)
                count += 1
        self.store.db.commit()
        return count

    # ---------- writing boards ----------
    def can_post(self, ch: discord.TextChannel) -> bool:
        perms = ch.permissions_for(ch.guild.me)
        ok = perms.send_messages and perms.embed_links and perms.read_message_history
        if not ok and ch.id not in self.warned:
            self.warned.add(ch.id)
            log.warning("บอทไม่มีสิทธิ์พิมพ์ในห้อง #%s (ต้องเปิด Send Messages, Embed Links, "
                        "Read Message History ให้บอท)", ch.name)
        if ok:
            self.warned.discard(ch.id)
        return ok

    async def publish(self, ch: discord.TextChannel, key: str, items: list[Post]) -> None:
        """Header + one card per post. Only messages that changed are edited."""
        if not self.can_post(ch):
            return
        pages = build_board(key, items, CFG["update_minutes"], CFG["forum_channel"])
        hashes = [hashlib.sha1(json.dumps(pg, ensure_ascii=False, sort_keys=True)
                               .encode("utf-8")).hexdigest() for pg in pages]
        old_ids, old_hashes = self.store.board(ch.id)
        if ch.id not in self.checked_boards:
            await self.remove_strays(ch, old_ids)
            self.checked_boards.add(ch.id)
        if old_ids and old_hashes == hashes:
            return  # nothing changed
        # If writing stops halfway, new cards may not be in the saved list: check again.
        self.checked_boards.discard(ch.id)
        try:
            ids = await self._write_pages(ch, pages, hashes, old_ids, old_hashes)
        except discord.NotFound:
            # One of our messages was deleted: re-use what is left in the channel.
            own = [m.id async for m in ch.history(limit=None, oldest_first=True)
                   if m.author.id == self.user.id]
            ids = await self._write_pages(ch, pages, hashes, own, [])
        self.store.save_board(ch.id, ids, hashes)
        self.checked_boards.add(ch.id)

    async def remove_strays(self, ch: discord.TextChannel, saved_ids: list[int]) -> None:
        """Delete our own cards that are not in the saved list.

        If GitHub's machine dies before the data is saved, the next run does not
        know the newest cards and would post them a second time.
        """
        if not saved_ids:
            return  # nothing saved: _write_pages re-uses every old message instead
        keep = set(saved_ids)
        strays = [m.id async for m in ch.history(limit=None)
                  if m.author.id == self.user.id and m.id not in keep]
        for mid in strays:
            try:
                await ch.get_partial_message(mid).delete()
            except discord.NotFound:
                pass
        if strays:
            log.info("ลบการ์ดซ้ำ %d ใบใน #%s", len(strays), ch.name)

    async def _write_pages(self, ch: discord.TextChannel, pages: list[dict], hashes: list[str],
                           old_ids: list[int], old_hashes: list[str]) -> list[int]:
        if not old_ids:
            # Saved data lost: re-use our old messages in this channel (no duplicates).
            old_ids = [m.id async for m in ch.history(limit=None, oldest_first=True)
                       if m.author.id == self.user.id]
            old_hashes = []
        ids: list[int] = []
        last = len(pages) - 1
        for i, (page, digest) in enumerate(zip(pages, hashes)):
            unchanged = i < len(old_ids) and i < len(old_hashes) and old_hashes[i] == digest
            # The info header (last message) shows "last updated": refresh it on any change.
            if unchanged and i != last:
                ids.append(old_ids[i])
                continue
            embed = page_to_embed(page, stamp=(i == last))
            if i < len(old_ids):
                await ch.get_partial_message(old_ids[i]).edit(
                    content=page.get("content") or None, embed=embed)
                ids.append(old_ids[i])
            else:
                ids.append((await ch.send(content=page.get("content") or None,
                                          embed=embed, silent=True)).id)
        for extra in old_ids[len(pages):]:
            try:
                await ch.get_partial_message(extra).delete()
            except discord.HTTPException:
                pass
        return ids

    async def rebuild_hof(self, ch: discord.TextChannel) -> None:
        """Saved data was lost: read hall-of-fame itself so no post is sent twice."""
        found = 0
        async for m in ch.history(limit=None):
            if m.author.id != self.user.id:
                continue
            for e in m.embeds:
                try:
                    thread_id = int((e.url or "").rstrip("/").split("/")[-1])
                except ValueError:
                    continue
                self.store.add_hof(thread_id, m.id)
                found += 1
        self.store.set_meta(f"hof_rebuilt_{ch.id}", "1")
        log.info("อ่าน hall-of-fame เดิมได้ %d โพสต์", found)

    async def post_hall_of_fame(self, ch: discord.TextChannel, posts: list[Post]) -> None:
        if not self.can_post(ch):
            return
        if not self.store.get_meta(f"hof_rebuilt_{ch.id}"):
            await self.rebuild_hof(ch)
        for p in hall_of_fame_due(posts, self.store.hof_ids(), CFG["hall_of_fame_votes"]):
            desc = f"{p.votes} โหวต · โดย {discord.utils.escape_markdown(p.author)}"
            if p.tags:
                desc += " · " + ", ".join(p.tags)
            embed = discord.Embed(title=p.title[:256], url=p.url, description=desc, color=0xF5B700)
            if p.image:
                embed.set_image(url=p.image)
            m = await ch.send(embed=embed, silent=True)
            self.store.add_hof(p.thread_id, m.id)

    # ---------- main loop ----------
    @tasks.loop(minutes=5)
    async def cycle(self) -> None:
        await self.run_cycle()

    async def run_cycle(self) -> None:
        now = time.time()
        last_archive_scan = float(self.store.get_meta("last_archive_scan", "0"))
        include_archived = now - last_archive_scan >= CFG["archived_scan_minutes"] * 60
        for guild in self.guilds:
            setup = self.find_setup(guild)
            if setup is None:
                log.warning("หาไม่เจอ: ฟอรัม '%s' (ต้องอยู่ในหมวด) ในเซิร์ฟเวอร์ %s",
                            CFG["forum_channel"], guild.name)
                continue
            forum, boards, hof = setup
            try:
                n = await self.scan_forum(forum, include_archived, now)
                posts = self.store.load_posts(forum.id, now)
                for key, ch in boards.items():
                    size = CFG.get("board_size_overrides", {}).get(key, CFG["board_size"])
                    await self.publish(ch, key, board_items(key, posts, now, size))
                if hof is not None:
                    await self.post_hall_of_fame(hof, posts)
                log.info("%s: อ่าน %d โพสต์ อัปเดต %d ห้อง", guild.name, n, len(boards))
            except Exception:
                log.exception("รอบนี้มีปัญหา จะลองใหม่รอบหน้า")
        if include_archived:
            self.store.set_meta("last_archive_scan", str(now))
        self.store.prune(now)

    @cycle.before_loop
    async def before_cycle(self) -> None:
        await self.wait_until_ready()


def main() -> None:
    load_env()
    token = os.environ.get("DISCORD_TOKEN", "").strip()
    if not token:
        print("ยังไม่ได้ใส่ token: เปิดไฟล์ .env แล้ววาง token หลัง DISCORD_TOKEN=")
        sys.exit(1)
    # --once: log in, update everything one time, then exit.
    # --minutes N: stay connected for N minutes (boards every update_minutes,
    #   honeypot in real time), then exit. Used by GitHub Actions.
    once = "--once" in sys.argv
    minutes = 0.0
    if "--minutes" in sys.argv:
        minutes = float(sys.argv[sys.argv.index("--minutes") + 1])
    try:
        RankBot(once=once, run_minutes=minutes).run(token, log_handler=None)
    except discord.PrivilegedIntentsRequired:
        log.warning("ยังไม่ได้เปิด Message Content Intent: การ์ดจะไม่มีรูป/ข้อความ "
                    "(เปิดได้ที่ Developer Portal > Bot > Message Content Intent)")
        RankBot(once=once, read_content=False, run_minutes=minutes).run(token, log_handler=None)


if __name__ == "__main__":
    main()
