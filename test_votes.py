"""Vote counting: every reaction counts, one vote per person, bots ignored."""
import asyncio
import types
import unittest

import bot


def user(uid, is_bot=False):
    return types.SimpleNamespace(id=uid, bot=is_bot)


class FakeReaction:
    def __init__(self, emoji, users):
        self.emoji = emoji
        self._users = users
        self.count = len(users)

    def users(self, limit=None):
        async def gen():
            for u in self._users:
                yield u
        return gen()


def msg(*reactions):
    return types.SimpleNamespace(id=1, reactions=list(reactions))


class VoteTests(unittest.TestCase):
    def setUp(self):
        self.b = object.__new__(bot.RankBot)
        self.old = dict(bot.CFG)

    def tearDown(self):
        bot.CFG.clear()
        bot.CFG.update(self.old)

    def count(self, m):
        return asyncio.run(self.b.count_votes(m))

    def test_any_emoji_counts(self):
        bot.CFG["count_all_reactions"] = True
        m = msg(FakeReaction("❤️", [user(1), user(2)]),
                FakeReaction("\U0001f602", [user(3)]))
        self.assertEqual(self.count(m), 3)

    def test_same_person_many_emojis_is_one_vote(self):
        bot.CFG["count_all_reactions"] = True
        m = msg(FakeReaction("⬆️", [user(1), user(2)]),
                FakeReaction("❤️", [user(1)]),
                FakeReaction("\U0001f525", [user(1), user(2)]))
        self.assertEqual(self.count(m), 2)

    def test_bots_do_not_count(self):
        bot.CFG["count_all_reactions"] = True
        m = msg(FakeReaction("❤️", [user(1), user(99, is_bot=True)]))
        self.assertEqual(self.count(m), 1)

    def test_up_arrow_only_mode(self):
        bot.CFG["count_all_reactions"] = False
        m = msg(FakeReaction("⬆️", [user(1), user(2)]),
                FakeReaction("❤️", [user(3)]))
        self.assertEqual(self.count(m), 2)

    def test_no_reactions(self):
        bot.CFG["count_all_reactions"] = True
        self.assertEqual(self.count(msg()), 0)


if __name__ == "__main__":
    unittest.main()
