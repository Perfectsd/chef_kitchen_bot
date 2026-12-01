"""Pure ranking logic for the fake-reddit boards (no Discord code here, so it can be tested)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

# "Hot" = votes gained in this window (gaining traction right now),
# plus a small bonus that fades with age (so new posts get seen too).
GAIN_WINDOW = 6 * 3600
# Hacker-News style fade: bonus = votes / (age_hours + 2) ** GRAVITY
GRAVITY = 1.5
# Only posts made in the last 7 days can be "hot".
HOT_MAX_AGE = 7 * 86400

PERIODS: dict[str, int | None] = {
    "day": 86400,
    "week": 7 * 86400,
    "month": 30 * 86400,
    "year": 365 * 86400,
    "all": None,
}

BOARD_TITLES = {
    "hot": "Hot — โพสต์ที่กำลังมาแรง",
    "day": "Top วันนี้ (24 ชม.)",
    "week": "Top สัปดาห์นี้ (7 วัน)",
    "month": "Top เดือนนี้ (30 วัน)",
    "year": "Top ปีนี้ (365 วัน)",
    "all": "Top ตลอดกาล",
}

EMPTY_TEXT = "ยังไม่มีโพสต์ในช่วงนี้ ไปโพสต์ในห้อง posts แล้วโหวตกันเลย"


@dataclass
class Post:
    thread_id: int
    title: str
    author: str
    created_ts: float
    votes: int
    tags: list[str] = field(default_factory=list)
    url: str = ""
    image: str | None = None
    gain: int = 0  # votes gained in the last GAIN_WINDOW


def compute_gain(snapshots: list[tuple[float, int]], votes_now: int,
                 created_ts: float, now: float, window: int = GAIN_WINDOW) -> int:
    """Votes gained in the last `window` seconds.

    snapshots: (timestamp, votes) pairs from earlier scans, any order.
    """
    cutoff = now - window
    if created_ts >= cutoff:
        # Post is newer than the window: every vote is a new vote.
        return max(votes_now, 0)
    older = [s for s in snapshots if s[0] <= cutoff]
    if older:
        base = max(older, key=lambda s: s[0])[1]
    elif snapshots:
        # Bot has not been running long enough; use the oldest thing we know.
        base = min(snapshots, key=lambda s: s[0])[1]
    else:
        return 0
    return max(votes_now - base, 0)


def hot_score(p: Post, now: float) -> float:
    age_hours = max(now - p.created_ts, 0) / 3600
    return p.gain + p.votes / math.pow(age_hours + 2, GRAVITY)


def hot_list(posts: list[Post], now: float, size: int) -> list[Post]:
    pool = [p for p in posts if now - p.created_ts <= HOT_MAX_AGE]
    # Tie (e.g. no votes yet): newer post first.
    pool.sort(key=lambda p: (hot_score(p, now), p.created_ts), reverse=True)
    return pool[:size]


def top_for_period(posts: list[Post], period: str, now: float, size: int) -> list[Post]:
    span = PERIODS[period]
    pool = [p for p in posts
            if p.votes > 0 and (span is None or now - p.created_ts <= span)]
    # Most votes first; on a tie the newer post wins.
    pool.sort(key=lambda p: (-p.votes, -p.created_ts))
    return pool[:size]


def board_items(key: str, posts: list[Post], now: float, size: int) -> list[Post]:
    if key == "hot":
        return hot_list(posts, now, size)
    return top_for_period(posts, key, now, size)


def _clean(text: str, limit: int = 80) -> str:
    text = " ".join(text.split())
    for ch in "\\*_~`|>":
        text = text.replace(ch, "\\" + ch)
    text = text.replace("[", "(").replace("]", ")")
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text or "(ไม่มีชื่อ)"


# Discord allows 4096 characters in an embed description; keep a safety margin.
PAGE_CHAR_LIMIT = 3900


def render_lines(key: str, items: list[Post]) -> list[str]:
    """One text block per post, already numbered (#1 = best)."""
    lines = []
    for i, p in enumerate(items, 1):
        meta = f"{p.votes} โหวต"
        if key == "hot" and p.gain > 0:
            meta += f" (+{p.gain} ใน 6 ชม.)"
        meta += f" · {_clean(p.author, 32)}"
        if p.tags:
            meta += " · " + ", ".join(_clean(t, 20) for t in p.tags)
        lines.append(f"**{i}.** [{_clean(p.title)}]({p.url})\n{meta}")
    return lines


PAGE_MAX_ITEMS = 25  # neat pages: 1–25, 26–50, ...


def render_pages(key: str, items: list[Post], limit: int = PAGE_CHAR_LIMIT,
                 max_items: int = PAGE_MAX_ITEMS) -> list[tuple[str, str]]:
    """Split a board into (title, description) pages that each fit one embed.

    Same input -> same output (used to skip edits when nothing changed).
    """
    base = BOARD_TITLES[key]
    if not items:
        return [(base, EMPTY_TEXT)]
    chunks: list[tuple[int, int, list[str]]] = []  # (first rank, last rank, blocks)
    cur: list[str] = []
    cur_len = 0
    start = 1
    for rank, block in enumerate(render_lines(key, items), 1):
        add = len(block) + (2 if cur else 0)
        if cur and (cur_len + add > limit or len(cur) >= max_items):
            chunks.append((start, rank - 1, cur))
            cur, cur_len, start = [], 0, rank
            add = len(block)
        cur.append(block)
        cur_len += add
    chunks.append((start, len(items), cur))
    if len(chunks) == 1:
        return [(base, "\n\n".join(chunks[0][2]))]
    return [(f"{base} · อันดับ {a}–{b}", "\n\n".join(blocks)) for a, b, blocks in chunks]


def render_board(key: str, items: list[Post]) -> str:
    """All pages joined (handy for tests and logs)."""
    return "\n\n".join(desc for _, desc in render_pages(key, items))


def hall_of_fame_due(posts: list[Post], already: set[int], threshold: int) -> list[Post]:
    """Posts that just reached the vote threshold and were never posted to hall-of-fame."""
    due = [p for p in posts if p.votes >= threshold and p.thread_id not in already]
    due.sort(key=lambda p: p.created_ts)
    return due
