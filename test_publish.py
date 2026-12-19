"""Checks the bot keeps one set of messages per channel: header + one card per
post, edits only what changed, never duplicates."""
import asyncio
import time
import types
import unittest

import bot
from ranking import Post

BOT_ID = 99


class FakeMsg:
    def __init__(self, ch, mid, embed):
        self.ch, self.id, self.embed = ch, mid, embed
        self.author = types.SimpleNamespace(id=BOT_ID)


class FakePartial:
    def __init__(self, ch, mid):
        self.ch, self.id = ch, mid

    def _find(self):
        for m in self.ch.messages:
            if m.id == self.id:
                return m
        raise bot.discord.NotFound(types.SimpleNamespace(status=404, reason="x"), "gone")

    async def edit(self, content=None, embed=None):
        m = self._find()
        m.embed = embed
        m.content = content
        self.ch.edits += 1

    async def delete(self):
        self.ch.messages.remove(self._find())
        self.ch.deletes += 1


class FakeChannel:
    def __init__(self):
        self.id = 777
        self.name = "top-all-time"
        self.messages: list[FakeMsg] = []
        self.next_id = 1
        self.sends = self.edits = self.deletes = 0

    async def send(self, content=None, embed=None, silent=False):
        assert silent, "bot messages must be silent"
        m = FakeMsg(self, self.next_id, embed)
        m.content = content
        self.next_id += 1
        self.messages.append(m)
        self.sends += 1
        return m

    def get_partial_message(self, mid):
        return FakePartial(self, mid)

    def history(self, limit=None, oldest_first=False):
        async def gen():
            for m in list(self.messages):
                yield m
        return gen()


def make_bot():
    b = object.__new__(bot.RankBot)
    b.store = bot.Store(":memory:")
    b.warned = set()
    b.checked_boards = set()
    b.names = {}
    b.can_post = lambda ch: True
    return b


def posts(n, votes_offset=0):
    now = time.time()
    out = []
    for i in range(n):
        p = Post(i, f"post {i}", "u", now - 3600, 1000 - i + votes_offset, ["Meme"],
                 f"https://discord.com/channels/1/{i}")
        p.image = f"https://cdn/{i}.png"
        p.content = f"text {i}"
        out.append(p)
    return out


class PublishTests(unittest.TestCase):
    def setUp(self):
        bot.RankBot.user = property(lambda s: types.SimpleNamespace(id=BOT_ID))

    def run_pub(self, b, ch, items):
        asyncio.run(b.publish(ch, "all", items))

    def titles(self, ch):
        return [m.embed.title for m in ch.messages]

    def test_first_run_best_at_bottom_then_header(self):
        b, ch = make_bot(), FakeChannel()
        self.run_pub(b, ch, posts(5))
        self.assertEqual(ch.sends, 6)
        self.assertEqual(self.titles(ch)[:-1], [f"post {i}" for i in reversed(range(5))])
        self.assertEqual(ch.messages[-2].embed.image.url, "https://cdn/0.png")
        self.assertTrue(ch.messages[-2].embed.author.name.startswith("#1 · "))
        self.assertEqual(ch.messages[-2].embed.author.url, "https://discord.com/channels/1/0")
        self.assertIsNotNone(ch.messages[-1].embed.timestamp)

    def test_nothing_changed_no_edit(self):
        b, ch = make_bot(), FakeChannel()
        items = posts(5)
        self.run_pub(b, ch, items)
        self.run_pub(b, ch, items)
        self.assertEqual(ch.edits, 0)

    def test_one_vote_change_edits_only_that_card_and_header(self):
        b, ch = make_bot(), FakeChannel()
        items = posts(5)
        self.run_pub(b, ch, items)
        items[3].votes += 1  # still rank 4, only its card text changes
        self.run_pub(b, ch, items)
        self.assertEqual(ch.edits, 2)
        self.assertEqual(ch.sends, 6)

    def test_reorder_swaps_cards_without_new_messages(self):
        b, ch = make_bot(), FakeChannel()
        items = posts(5)
        self.run_pub(b, ch, items)
        swapped = [items[1], items[0]] + items[2:]
        self.run_pub(b, ch, swapped)
        self.assertEqual(ch.sends, 6)
        self.assertEqual(self.titles(ch)[-3:-1], ["post 0", "post 1"])

    def test_more_posts_adds_cards_at_bottom(self):
        b, ch = make_bot(), FakeChannel()
        self.run_pub(b, ch, posts(3))
        self.run_pub(b, ch, posts(5))
        self.assertEqual(len(ch.messages), 6)
        self.assertEqual(self.titles(ch)[0], "post 4")
        self.assertEqual(self.titles(ch)[-2], "post 0")

    def test_fewer_posts_deletes_extra_cards(self):
        b, ch = make_bot(), FakeChannel()
        self.run_pub(b, ch, posts(5))
        self.run_pub(b, ch, posts(2))
        self.assertEqual(len(ch.messages), 3)

    def test_lost_saved_data_reuses_old_messages(self):
        b, ch = make_bot(), FakeChannel()
        self.run_pub(b, ch, posts(5))
        b2 = make_bot()  # fresh database, same channel
        self.run_pub(b2, ch, posts(5, votes_offset=1))
        self.assertEqual(len(ch.messages), 6)
        self.assertEqual(ch.sends, 6)

    def test_deleted_card_is_recovered(self):
        b, ch = make_bot(), FakeChannel()
        self.run_pub(b, ch, posts(5))
        ch.messages.pop(2)  # someone deleted a card
        self.run_pub(b, ch, posts(5, votes_offset=1))
        self.assertEqual(len(ch.messages), 6)
        self.assertEqual(self.titles(ch)[:-1], [f"post {i}" for i in reversed(range(5))])

    def test_cards_have_no_message_text(self):
        b, ch = make_bot(), FakeChannel()
        self.run_pub(b, ch, posts(2))
        self.assertTrue(all(m.content is None for m in ch.messages))

    def test_old_format_board_is_redrawn(self):
        b, ch = make_bot(), FakeChannel()
        asyncio.run(ch.send(embed=bot.discord.Embed(title="old page"), silent=True))
        b.store.save_board(ch.id, [ch.messages[0].id], [])
        b.store.db.execute("UPDATE board_pages SET hash='abc123'")  # old single-hash format
        self.run_pub(b, ch, posts(3))
        self.assertEqual(len(ch.messages), 4)
        self.assertNotEqual(ch.messages[0].embed.title, "old page")

    def restarted(self, ids, hashes):
        """A bot that just started with this (maybe outdated) saved list."""
        b = make_bot()
        b.store.save_board(777, ids, hashes)
        return b

    def test_crash_before_saving_makes_no_duplicates(self):
        b, ch = make_bot(), FakeChannel()
        self.run_pub(b, ch, posts(3))
        saved = b.store.board(ch.id)
        self.run_pub(b, ch, posts(5))  # posts 2 new cards, then the machine dies
        self.run_pub(self.restarted(*saved), ch, posts(5))
        self.assertEqual(self.titles(ch)[:-1], [f"post {i}" for i in reversed(range(5))])
        self.assertEqual(len(ch.messages), 6)

    def test_existing_duplicates_are_removed_even_if_nothing_changed(self):
        b, ch = make_bot(), FakeChannel()
        self.run_pub(b, ch, posts(3))
        saved = b.store.board(ch.id)
        asyncio.run(ch.send(embed=ch.messages[-2].embed, silent=True))
        self.run_pub(self.restarted(*saved), ch, posts(3))
        self.assertEqual([m.id for m in ch.messages], saved[0])
        self.assertEqual(ch.edits, 0)

    def test_other_peoples_messages_are_never_deleted(self):
        b, ch = make_bot(), FakeChannel()
        self.run_pub(b, ch, posts(3))
        saved = b.store.board(ch.id)
        asyncio.run(ch.send(embed=bot.discord.Embed(title="hello"), silent=True))
        ch.messages[-1].author = types.SimpleNamespace(id=5)
        self.run_pub(self.restarted(*saved), ch, posts(3))
        self.assertIn("hello", self.titles(ch))

    def test_stopping_halfway_is_cleaned_next_time(self):
        b, ch = make_bot(), FakeChannel()
        self.run_pub(b, ch, posts(3))
        real = ch.send

        async def broken(**kw):
            if ch.sends >= 5:
                raise RuntimeError("connection lost")
            return await real(**kw)
        ch.send = broken
        with self.assertRaises(RuntimeError):
            self.run_pub(b, ch, posts(6))
        ch.send = real
        self.run_pub(b, ch, posts(6))
        self.assertEqual(self.titles(ch)[:-1], [f"post {i}" for i in reversed(range(6))])

    def test_author_name_is_the_nickname_and_asked_once(self):
        b, calls = make_bot(), []

        async def fetch_member(uid):
            calls.append(uid)
            return types.SimpleNamespace(display_name="nickname")
        guild = types.SimpleNamespace(fetch_member=fetch_member)
        user = types.SimpleNamespace(id=1, display_name="global name")
        for _ in range(2):
            self.assertEqual(asyncio.run(b.author_name(guild, user)), "nickname")
        self.assertEqual(calls, [1])


if __name__ == "__main__":
    unittest.main()
