import unittest

from ranking import (Post, board_items, compute_gain, hall_of_fame_due, hot_list,
                     render_board, top_for_period)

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


class RenderTests(unittest.TestCase):
    def test_same_input_same_text(self):
        posts = [post(1, 5, H)]
        self.assertEqual(render_board("day", posts), render_board("day", posts))

    def test_link_brackets_are_safe(self):
        text = render_board("day", [post(1, 5, H, title="a [b] *c*")])
        self.assertIn("[a (b) \\*c\\*](https://x/1)", text)

    def test_empty_board(self):
        self.assertIn("posts", render_board("week", []))

    def test_fits_embed_limit(self):
        posts = [post(i, 100, H, title="x" * 300) for i in range(10)]
        self.assertLess(len(render_board("all", posts)), 4096)


class HallOfFameTests(unittest.TestCase):
    def test_only_once(self):
        posts = [post(1, 5, H), post(2, 9, H), post(3, 2, H)]
        self.assertEqual([p.thread_id for p in hall_of_fame_due(posts, {2}, 5)], [1])


if __name__ == "__main__":
    unittest.main()
