"""Progress storage and statistics. Every number shown to users comes from their own records."""
from datetime import date, timedelta

from ..models.database import get_db

# Leitner boxes: days until an item is due again after a correct answer.
REVIEW_INTERVALS = (0, 1, 3, 7, 16, 35)


def record_attempt(user_id: int, item_id: str, meta: dict, correct: bool, day: str) -> None:
    db = get_db()
    db.execute(
        "INSERT INTO attempts (user_id, item_id, lesson_id, module, topic, correct, day) VALUES (?,?,?,?,?,?,?)",
        (user_id, item_id, meta["lesson_id"], meta["module"], meta["topic"], int(correct), day),
    )
    row = db.execute("SELECT box FROM reviews WHERE user_id=? AND item_id=?", (user_id, item_id)).fetchone()
    box = min((row["box"] if row else 0) + 1, len(REVIEW_INTERVALS) - 1) if correct else 0
    due = (date.fromisoformat(day) + timedelta(days=REVIEW_INTERVALS[box])).isoformat()
    db.execute(
        "INSERT INTO reviews (user_id, item_id, box, due) VALUES (?,?,?,?) "
        "ON CONFLICT(user_id, item_id) DO UPDATE SET box=excluded.box, due=excluded.due",
        (user_id, item_id, box, due),
    )
    if correct and meta["lesson_id"]:
        solved = {r["item_id"] for r in db.execute(
            "SELECT item_id FROM attempts WHERE user_id=? AND lesson_id=? AND correct=1", (user_id, meta["lesson_id"]))}
        if len(solved) == meta["items"]:
            db.execute("INSERT OR IGNORE INTO completions (user_id, lesson_id) VALUES (?,?)", (user_id, meta["lesson_id"]))
    db.commit()


def add_time(user_id: int, seconds: int, day: str) -> None:
    db = get_db()
    db.execute(
        "INSERT INTO activity (user_id, day, seconds) VALUES (?,?,?) "
        "ON CONFLICT(user_id, day) DO UPDATE SET seconds = seconds + excluded.seconds",
        (user_id, day, seconds),
    )
    db.commit()


def streak(days: set[str], today: str) -> int:
    """Consecutive training days ending today (or yesterday, if today is not done yet)."""
    current = date.fromisoformat(today)
    if today not in days:
        current -= timedelta(days=1)
    count = 0
    while current.isoformat() in days:
        count, current = count + 1, current - timedelta(days=1)
    return count


def overview(user_id: int, today: str, content) -> dict:
    db = get_db()

    def rows(sql: str, *args):
        return [dict(r) for r in db.execute(sql, (user_id, *args))]

    attempts = rows("SELECT item_id, lesson_id, module, topic, correct, day FROM attempts WHERE user_id=? ORDER BY id")
    activity = {r["day"]: r["seconds"] for r in rows("SELECT day, seconds FROM activity WHERE user_id=?")}
    completed = [r["lesson_id"] for r in rows("SELECT lesson_id FROM completions WHERE user_id=?")
                 if r["lesson_id"] in content.lessons]
    recent = [r["lesson_id"] for r in rows(
        "SELECT lesson_id FROM recent WHERE user_id=? ORDER BY viewed_at DESC LIMIT 4")]

    topics: dict[tuple, list[int]] = {}
    latest: dict[str, int] = {}
    for a in attempts:
        topics.setdefault((a["module"], a["topic"]), []).append(a["correct"])
        latest[a["item_id"]] = a["correct"]
    topic_stats = [
        {"module": m, "topic": t, "attempts": len(v), "accuracy": round(100 * sum(v) / len(v))}
        for (m, t), v in topics.items()
    ]
    weak = sorted((t for t in topic_stats if t["attempts"] >= 3 and t["accuracy"] < 70),
                  key=lambda t: t["accuracy"])

    modules = {}
    for module in ("openings", "middlegame", "endgame"):
        ids = [l["id"] for l in content.lessons.values() if l["module"] == module]
        modules[module] = {"done": len(set(ids) & set(completed)), "total": len(ids)}

    active_days = {d for d, s in activity.items() if s > 0} | {a["day"] for a in attempts}
    start = date.fromisoformat(today)
    week = [(start - timedelta(days=i)).isoformat() for i in range(13, -1, -1)]
    total_correct = sum(a["correct"] for a in attempts)

    stats = {
        "completed": completed,
        "recent": [i for i in recent if i in content.lessons],
        "modules": modules,
        "attempts": len(attempts),
        "accuracy": round(100 * total_correct / len(attempts)) if attempts else None,
        "totalSeconds": sum(activity.values()),
        "todaySeconds": activity.get(today, 0),
        "streak": streak(active_days, today),
        "history": [{"day": d, "seconds": activity.get(d, 0)} for d in week],
        "topics": topic_stats,
        "weak": weak,
        "incorrect": [i for i, ok in reversed(latest.items()) if not ok and content.resolve_item(i)][:20],
        "attempted": {i: ok for i, ok in latest.items()},
        "due": [r["item_id"] for r in rows(
            "SELECT item_id FROM reviews WHERE user_id=? AND due<=? ORDER BY due", today)
            if content.resolve_item(r["item_id"])],
        "bookmarks": [r["lesson_id"] for r in rows("SELECT lesson_id FROM bookmarks WHERE user_id=?")],
    }
    stats["recommended"] = recommend(user_id, stats, content)
    stats["achievements"] = achievements(stats, latest, content)
    return stats


def recommend(user_id: int, stats: dict, content) -> list[dict]:
    """Weak topics first, then unfinished lessons at the learner's level."""
    level = get_db().execute("SELECT level FROM users WHERE id=?", (user_id,)).fetchone()["level"]
    weak = {t["topic"] for t in stats["weak"]}
    levels = ["beginner", "intermediate", "advanced"]

    def rank(lesson):
        distance = levels.index(lesson["level"]) - levels.index(level)
        return (lesson["category"] not in weak, distance < 0, abs(distance))

    pending = [l for l in content.lessons.values() if l["id"] not in stats["completed"]]
    return [{"id": l["id"], "reason": "Weak area" if l["category"] in weak else "Next at your level"
             if l["level"] == level else "Up next"} for l in sorted(pending, key=rank)[:4]]


def achievements(stats: dict, latest: dict, content) -> list[dict]:
    pool = {p["id"] for p in content.tactics_pool()}
    solved = sum(1 for i, ok in latest.items() if ok and i in pool)
    rules = (
        ("First lesson", "Complete one lesson", len(stats["completed"]), 1),
        ("Student", "Complete 10 lessons", len(stats["completed"]), 10),
        ("Tactician", "Solve 10 different puzzles", solved, 10),
        ("Habit", "Train 3 days in a row", stats["streak"], 3),
        ("Dedicated", "Train 7 days in a row", stats["streak"], 7),
        ("Scholar", "Train for 5 hours", stats["totalSeconds"] // 3600, 5),
    )
    return [{"title": t, "goal": g, "value": min(v, n), "target": n, "earned": v >= n} for t, g, v, n in rules]
