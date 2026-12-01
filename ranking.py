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
    image: str | None = None      # big picture for the card (image, video frame, or link preview)
    gain: int = 0  # votes gained in the last GAIN_WINDOW
    content: str = ""             # text of the post
    media_kind: str = ""          # "image", "video", "link" or ""
    comments: int = 0             # replies in the post
    play_url: str = ""            # video / GIF / YouTube link Discord can play under the card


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
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text or "(ไม่มีชื่อ)"


def _preview(text: str, limit: int = 350) -> str:
    """Post text for a card: keep line breaks (max 2 in a row), cut long text."""
    lines = [ln.rstrip() for ln in (text or "").strip().splitlines()]
    out: list[str] = []
    blank = 0
    for ln in lines:
        blank = blank + 1 if not ln else 0
        if blank <= 1:
            out.append(ln)
    text = "\n".join(out).strip()
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


CARD_COLOR = 0xE8590C  # every card the same color (no gold/silver/bronze)
VIDEO_NOTE = "[วิดีโอ] กดชื่อโพสต์เพื่อดูคลิป"


def build_card(key: str, rank: int, p: Post) -> dict:
    """One card (Discord embed) for one post. Plain data so it can be tested and hashed.

    Top line (clickable): "#1 · 11 reactions · 2 comments · Meme, Fanart"
    """
    head = f"#{rank} · {p.votes} reactions"
    if key == "hot" and p.gain > 0:
        head += f" (+{p.gain} ใน 6 ชม.)"
    head += f" · {p.comments} comments"
    if p.tags:
        head += " · " + ", ".join(_clean(t, 20) for t in p.tags)
    parts = []
    text = _preview(p.content)
    if text:
        parts.append(text)
    if p.media_kind == "video":
        parts.append(VIDEO_NOTE)
    return {
        "author": _clean(head, 250),
        "author_url": p.url,
        "title": _clean(p.title, 250),
        "url": p.url,
        "description": "\n\n".join(parts),
        "image": p.image,
        "color": CARD_COLOR,
        "footer": f"โดย {_clean(p.author, 60)}",
    }


def build_header(key: str, items: list[Post], update_minutes: int, forum: str) -> dict:
    """The board's info message (sits at the very bottom, under #1)."""
    desc = EMPTY_TEXT if not items else (
        f"{len(items)} อันดับ · #1 อยู่ล่างสุด เลื่อนขึ้นเพื่อดูอันดับถัดไป · "
        f"กดชื่อโพสต์เพื่อเปิดโพสต์จริง")
    return {
        "title": BOARD_TITLES[key],
        "description": desc,
        "color": CARD_COLOR,
        "footer": f"เช็กทุก {update_minutes} นาที · รีแอคในห้อง {forum} · อัปเดตล่าสุด",
    }


def build_board(key: str, items: list[Post], update_minutes: int = 10,
                forum: str = "posts") -> list[dict]:
    """Messages for one board channel in the order they appear, TOP to BOTTOM.

    Discord opens a channel at the bottom, so the best post sits at the bottom:
    #N ... #3, #2, #1, then the info header. Scrolling up shows lower ranks.
    """
    cards = [build_card(key, rank, p) for rank, p in enumerate(items, 1)]
    return list(reversed(cards)) + [build_header(key, items, update_minutes, forum)]


def hall_of_fame_due(posts: list[Post], already: set[int], threshold: int) -> list[Post]:
    """Posts that just reached the vote threshold and were never posted to hall-of-fame."""
    due = [p for p in posts if p.votes >= threshold and p.thread_id not in already]
    due.sort(key=lambda p: p.created_ts)
    return due
