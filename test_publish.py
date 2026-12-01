"""Checks the bot keeps one set of messages per channel (edits, never duplicates)."""
import asyncio
import time
import types
import unittest

import bot
from ranking import Post

BOT_ID = 99


class FakeMsg:
    def __init__(self, ch, mid):
        self.ch, self.id = ch, mid
        self.author = types.SimpleNamespace(id=BOT_ID)
        self.embed = None

    async def edit(self, content=None, embed=None):
        self.ch.edits += 1
        self.embed = embed

    async def delete(self):
        self.ch.messages.remove(self)
        self.ch.deletes += 1


class FakeChannel:
    def __init__(self):
        self.id = 777
        self.name = "top-all-time"
        self.messages: list[FakeMsg] = []
        self.next_id = 1
        self.sends = self.edits = self.deletes = 0

    async def send(self, embed=None, silent=False):
        assert silent, "bot messages must be silent"
        m = FakeMsg(self, self.next_id)
        self.next_id += 1
        m.embed = embed
        self.messages.append(m)
        self.sends += 1
        return m

    async def fetch_message(self, mid):
        for m in self.messages:
            if m.id == mid:
                return m
        raise bot.discord.NotFound(types.SimpleNamespace(status=404, reason="x"), "gone")

    def history(self, limit=None, oldest_first=False):
        async def gen():
            for m in list(self.messages):
                yield m
        return gen()


def make_bot():
    b = object.__new__(bot.RankBot)
    b.store = bot.Store(":memory:")
    b.warned = set()
    b.can_post = lambda ch: True
    return b


def posts(n, votes_offset=0):
    now = time.time()
    return [Post(i, "t" * 80, "u" * 30, now - 3600, 1000 - i + votes_offset,
                 ["Discussion"], f"https://discord.com/channels/123456789012345678/{i:018d}")
            for i in range(n)]


class PublishTests(unittest.TestCase):
    def setUp(self):
        bot.RankBot.user = property(lambda s: types.SimpleNamespace(id=BOT_ID))

    def run_pub(self, b, ch, items):
        asyncio.run(b.publish(ch, "all", items))

    def test_first_run_sends_pages_in_order(self):
        b, ch = make_bot(), FakeChannel()
        self.run_pub(b, ch, posts(100))
        self.assertGreater(ch.sends, 1)
        self.assertIn("อันดับ 1–", ch.messages[0].embed.title)
        self.assertTrue(ch.messages[-1].embed.title.endswith("–100"))

    def test_second_run_edits_never_duplicates(self):
        b, ch = make_bot(), FakeChannel()
        self.run_pub(b, ch, posts(100))
        first = ch.sends
        self.run_pub(b, ch, posts(100, votes_offset=5))  # votes changed
        self.assertEqual(ch.sends, first)
        self.assertEqual(len(ch.messages), first)
        self.assertGreater(ch.edits, 0)

    def test_nothing_changed_no_edit(self):
        b, ch = make_bot(), FakeChannel()
        items = posts(30)
        self.run_pub(b, ch, items)
        self.run_pub(b, ch, items)
        self.assertEqual(ch.edits, 0)

    def test_fewer_posts_deletes_extra_pages(self):
        b, ch = make_bot(), FakeChannel()
        self.run_pub(b, ch, posts(100))
        self.run_pub(b, ch, posts(3))
        self.assertEqual(len(ch.messages), 1)

    def test_lost_saved_data_reuses_old_messages(self):
        b, ch = make_bot(), FakeChannel()
        self.run_pub(b, ch, posts(100))
        count = len(ch.messages)
        b2 = make_bot()  # fresh database, same channel
        self.run_pub(b2, ch, posts(100, votes_offset=1))
        self.assertEqual(len(ch.messages), count)


if __name__ == "__main__":
    unittest.main()
