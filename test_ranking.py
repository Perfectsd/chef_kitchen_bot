import unittest

from ranking import (Post, board_items, compute_gain, hall_of_fame_due, hot_list,
                     build_board, build_card, top_for_period)

H = 3600
D = 86400
NOW = 1_800_000_000


def post(i, votes, age, gain=0, title=None):
    p = Post(i, title or f"post {i}", "user", NOW - age, votes, ["Meme"], f"https://x/{i}")
    p.gain = gain
    return p


class GainTests(unittest.TestCase):
    def test_new_post_all_votes_are_gain(self):
        self.assertEqual(compute_gain([], 7, NOW - 2 * H, NOW), 7)

    def test_uses_snapshot_from_6h_ago(self):
        snaps = [(NOW - 10 * H, 3), (NOW - 7 * H, 5), (NOW - 1 * H, 9)]
        self.assertEqual(compute_gain(snaps, 12, NOW - 2 * D, NOW), 7)

    def test_bot_just_started_uses_oldest_snapshot(self):
        snaps = [(NOW - 1 * H, 4)]
        self.assertEqual(compute_gain(snaps, 6, NOW - 3 * D, NOW), 2)

    def test_never_negative(self):
        self.assertEqual(compute_gain([(NOW - 8 * H, 10)], 8, NOW - D, NOW), 0)


class TopTests(unittest.TestCase):
    def test_periods_filter_by_age(self):
        posts = [post(1, 5, 2 * H), post(2, 50, 3 * D), post(3, 99, 40 * D), post(4, 500, 2 * 365 * D)]
        self.assertEqual([p.thread_id for p in top_for_period(posts, "day", NOW, 10)], [1])
        self.assertEqual([p.thread_id for p in top_for_period(posts, "week", NOW, 10)], [2, 1])
        self.assertEqual([p.thread_id for p in top_for_period(posts, "month", NOW, 10)], [2, 1])
        self.assertEqual([p.thread_id for p in top_for_period(posts, "year", NOW, 10)], [3, 2, 1])
        self.assertEqual([p.thread_id for p in top_for_period(posts, "all", NOW, 10)], [4, 3, 2, 1])

    def test_zero_vote_posts_not_in_top(self):
        self.assertEqual(top_for_period([post(1, 0, H)], "all", NOW, 10), [])

    def test_size_limit(self):
        posts = [post(i, i + 1, H) for i in range(20)]
        self.assertEqual(len(top_for_period(posts, "day", NOW, 10)), 10)


class HotTests(unittest.TestCase):
    def test_new_post_beats_old_post_with_same_votes(self):
        self.assertEqual(hot_list([post(1, 10, 2 * D), post(2, 10, H)], NOW, 10)[0].thread_id, 2)

    def test_old_post_gaining_traction_climbs(self):
        quiet_new = post(1, 3, 3 * H, gain=3)
        old_hot = post(2, 40, 30 * H, gain=35)
        self.assertEqual(hot_list([quiet_new, old_hot], NOW, 10)[0].thread_id, 2)

    def test_posts_older_than_week_not_hot(self):
        self.assertEqual(hot_list([post(1, 999, 8 * D)], NOW, 10), [])

    def test_no_duplicates(self):
        posts = [post(1, 5, H), post(2, 3, H)]
        ids = [p.thread_id for p in board_items("hot", posts, NOW, 10)]
        self.assertEqual(len(ids), len(set(ids)))


class CardTests(unittest.TestCase):
    def test_best_post_at_the_bottom_then_header(self):
        posts = [post(1, 9, H, title="best"), post(2, 5, H, title="second")]
        pages = build_board("day", posts)
        self.assertEqual(len(pages), 3)
        # top to bottom: #2, #1, info header
        self.assertEqual(pages[0]["title"], "second")
        self.assertEqual(pages[1]["title"], "best")
        self.assertEqual(pages[2]["title"], "Top วันนี้ (24 ชม.)")
        self.assertTrue(pages[1]["author"].startswith("#1 · 9 reactions"))
        self.assertTrue(pages[0]["author"].startswith("#2 · 5 reactions"))
        self.assertEqual(pages[1]["url"], "https://x/1")
        self.assertEqual(pages[1]["author_url"], "https://x/1")

    def test_same_input_same_output(self):
        posts = [post(1, 5, H)]
        self.assertEqual(build_board("day", posts), build_board("day", posts))

    def test_empty_board_is_header_only(self):
        pages = build_board("week", [])
        self.assertEqual(len(pages), 1)
        self.assertIn("posts", pages[0]["description"])

    def test_card_has_big_picture_text_and_footer(self):
        p = post(1, 7, H, title="cat")
        p.image = "https://cdn/x.png"
        p.media_kind = "image"
        p.content = "line one\n\n\n\nline two"
        p.comments = 3
        c = build_card("week", 1, p)
        self.assertEqual(c["image"], "https://cdn/x.png")
        self.assertEqual(c["description"], "line one\n\nline two")
        self.assertEqual(c["author"], "#1 · 7 reactions · 3 comments · Meme")
        self.assertEqual(c["footer"], "โดย user")

    def test_video_card_says_click_to_watch(self):
        p = post(1, 2, H)
        p.media_kind = "video"
        p.image = "https://media/x.mp4?format=jpeg"
        self.assertIn("วิดีโอ", build_card("day", 1, p)["description"])

    def test_hot_card_shows_gain(self):
        self.assertIn("+4 ใน 6 ชม.", build_card("hot", 1, post(1, 6, H, gain=4))["author"])

    def test_long_text_is_cut_and_fits_discord(self):
        p = post(1, 5, H, title="t" * 400)
        p.content = "x" * 5000
        p.author = "a" * 200
        p.tags = ["Discussion", "Deadlock", "Question", "Fanart", "Meme"]
        c = build_card("all", 1, p)
        self.assertLessEqual(len(c["title"]), 256)
        self.assertLessEqual(len(c["description"]), 4096)
        self.assertLessEqual(len(c["footer"]), 2048)
        self.assertLessEqual(len(c["author"]), 256)
        total = sum(len(c[k]) for k in ("title", "description", "footer", "author"))
        self.assertLess(total, 6000)

    def test_all_cards_same_color(self):
        cards = build_board("all", [post(i, 10 - i, H) for i in range(5)])[:-1]
        self.assertEqual(len({c["color"] for c in cards}), 1)


class HallOfFameTests(unittest.TestCase):
    def test_only_once(self):
        posts = [post(1, 5, H), post(2, 9, H), post(3, 2, H)]
        self.assertEqual([p.thread_id for p in hall_of_fame_due(posts, {2}, 5)], [1])


if __name__ == "__main__":
    unittest.main()
