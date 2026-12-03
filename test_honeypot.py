"""Honeypot: who gets caught, who never does, and that it softbans + logs."""
import asyncio
import types
import unittest

import bot
from honeypot import DELETE_SECONDS, is_exempt, log_text


class ExemptTests(unittest.TestCase):
    def ex(self, **kw):
        base = dict(is_bot=False, is_owner=False, can_manage_messages=False,
                    is_admin=False, role_names=["random dudes 😭"], safe_roles=["Mods", "Bots"])
        base.update(kw)
        return is_exempt(**base)

    def test_normal_member_is_caught(self):
        self.assertFalse(self.ex())

    def test_owner_mods_admins_bots_are_safe(self):
        self.assertTrue(self.ex(is_owner=True))
        self.assertTrue(self.ex(is_bot=True))
        self.assertTrue(self.ex(is_admin=True))
        self.assertTrue(self.ex(can_manage_messages=True))
        self.assertTrue(self.ex(role_names=["random dudes 😭", "mods"]))

    def test_log_text(self):
        t = log_text("spam#1", 42, 3, "free nitro https://x", "softban", True)
        self.assertIn("spam#1", t)
        self.assertIn("free nitro", t)
        self.assertIn("3 วัน", t)


class FakeGuild:
    def __init__(self):
        self.id, self.name, self.owner_id = 1, "Chef's Kitchen", 999
        self.calls = []
        self.text_channels = []

    async def ban(self, member, reason=None, delete_message_seconds=0):
        self.calls.append(("ban", member.id, delete_message_seconds))

    async def unban(self, member, reason=None):
        self.calls.append(("unban", member.id))


class FakeLog:
    name = "mod-log"

    def __init__(self):
        self.sent = []

    async def send(self, text, silent=False):
        assert silent
        self.sent.append(text)


class TrapTests(unittest.TestCase):
    def run_trap(self, member_roles=("random dudes 😭",), manage=False, owner=False):
        guild = FakeGuild()
        logch = FakeLog()
        guild.text_channels = [logch]
        perms = types.SimpleNamespace(manage_messages=manage, administrator=False)
        trap = types.SimpleNamespace(name="dont-type-here", permissions_for=lambda m: perms)
        dms = []

        uid = 999 if owner else 5
        role_objs = [types.SimpleNamespace(name=r) for r in member_roles]
        made = bot.discord.utils.utcnow()

        class Member(bot.discord.Member):
            id = uid
            bot = False
            roles = role_objs
            created_at = made

            def __str__(self):
                return f"user{uid}"

            async def send(self, text):
                dms.append(text)

        member = object.__new__(Member)
        msg = types.SimpleNamespace(guild=guild, channel=trap, author=member,
                                    content="FREE NITRO discord.gift/xyz")
        b = object.__new__(bot.RankBot)
        asyncio.run(b.on_message(msg))
        return guild, logch, dms

    def test_spammer_is_softbanned_and_logged(self):
        guild, logch, dms = self.run_trap()
        self.assertEqual(guild.calls, [("ban", 5, DELETE_SECONDS), ("unban", 5)])
        self.assertEqual(len(logch.sent), 1)
        self.assertIn("FREE NITRO", logch.sent[0])
        self.assertEqual(len(dms), 1)

    def test_mod_is_never_touched(self):
        guild, logch, _ = self.run_trap(member_roles=("Mods",))
        self.assertEqual(guild.calls, [])
        guild, _, _ = self.run_trap(manage=True)
        self.assertEqual(guild.calls, [])

    def test_owner_is_never_touched(self):
        guild, _, _ = self.run_trap(owner=True)
        self.assertEqual(guild.calls, [])


if __name__ == "__main__":
    unittest.main()
