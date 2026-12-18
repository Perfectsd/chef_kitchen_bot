"""Finding the forum and boards, even after the category is renamed."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

import discord

import bot


def chan(cls, name):
    ch = MagicMock(spec=cls)
    ch.name = name
    return ch


def category(name, forum="posts", boards=True):
    chans = [chan(discord.ForumChannel, forum)]
    if boards:
        chans += [chan(discord.TextChannel, n) for n in bot.CFG["boards"].values()]
    cat = SimpleNamespace(name=name, channels=chans)
    for ch in chans:
        ch.category = cat
    return cat


def guild(*cats):
    forums = [c for cat in cats for c in cat.channels if isinstance(c, discord.ForumChannel)]
    return SimpleNamespace(categories=list(cats), forums=forums)


def find(g):
    return bot.RankBot.find_setup(None, g)


class FindSetup(unittest.TestCase):
    def test_original_name(self):
        cat = category(bot.CFG["category_name"])
        forum, boards, _ = find(guild(cat))
        self.assertIs(forum, cat.channels[0])
        self.assertEqual(set(boards), set(bot.CFG["boards"]))

    def test_renamed_category(self):
        cat = category('reddit "chefnice" ปลอม')
        forum, boards, _ = find(guild(cat))
        self.assertIs(forum, cat.channels[0])
        self.assertEqual(set(boards), set(bot.CFG["boards"]))

    def test_two_forums_picks_the_one_with_boards(self):
        other, real = category("other", boards=False), category("renamed")
        self.assertIs(find(guild(other, real))[0], real.channels[0])

    def test_no_forum(self):
        self.assertIsNone(find(guild(category("x", forum="something"))))

    def test_forum_outside_any_category(self):
        f = chan(discord.ForumChannel, "posts")
        f.category = None
        self.assertIsNone(find(SimpleNamespace(categories=[], forums=[f])))


if __name__ == "__main__":
    unittest.main()
