from datetime import datetime, timezone

from flask import Blueprint, abort, jsonify, request

from ..models.database import get_db
from ..services import progress_service
from .common import content, current_user, json_body, valid_day

bp = Blueprint("progress", __name__, url_prefix="/api")


def _lesson_or_404(lesson_id: str) -> str:
    if lesson_id not in content().lessons:
        abort(404, "Lesson not found.")
    return lesson_id


@bp.get("/progress")
def progress():
    today = valid_day(request.args.get("today"))
    return jsonify(progress_service.overview(current_user()["id"], today, content()))


@bp.post("/attempts")
def attempts():
    data = json_body()
    item_id = str(data.get("itemId", ""))
    meta = content().resolve_item(item_id)
    if not meta or not isinstance(data.get("correct"), bool):
        abort(400, "Unknown item or missing result.")
    progress_service.record_attempt(current_user()["id"], item_id, meta, data["correct"], valid_day(data.get("day")))
    return "", 204


@bp.post("/time")
def time_spent():
    data = json_body()
    seconds = data.get("seconds")
    if type(seconds) is not int or not 0 < seconds <= 300:
        abort(400, "seconds must be between 1 and 300.")
    progress_service.add_time(current_user()["id"], seconds, valid_day(data.get("day")))
    return "", 204


@bp.put("/lessons/<lesson_id>/state")
def lesson_state(lesson_id):
    """Update any of: viewed, completed, bookmarked, note."""
    _lesson_or_404(lesson_id)
    data = json_body()
    uid, db = current_user()["id"], get_db()
    if data.get("viewed"):
        db.execute(
            "INSERT INTO recent (user_id, lesson_id, viewed_at) VALUES (?,?,?) "
            "ON CONFLICT(user_id, lesson_id) DO UPDATE SET viewed_at=excluded.viewed_at",
            (uid, lesson_id, datetime.now(timezone.utc).isoformat()),
        )
    for key, table in (("completed", "completions"), ("bookmarked", "bookmarks")):
        if key in data:
            if data[key]:
                db.execute(f"INSERT OR IGNORE INTO {table} (user_id, lesson_id) VALUES (?,?)", (uid, lesson_id))
            else:
                db.execute(f"DELETE FROM {table} WHERE user_id=? AND lesson_id=?", (uid, lesson_id))
    if "note" in data:
        note = str(data["note"])[:4000]
        db.execute(
            "INSERT INTO notes (user_id, lesson_id, body) VALUES (?,?,?) "
            "ON CONFLICT(user_id, lesson_id) DO UPDATE SET body=excluded.body",
            (uid, lesson_id, note),
        )
    db.commit()
    return "", 204


@bp.get("/lessons/<lesson_id>/state")
def get_lesson_state(lesson_id):
    _lesson_or_404(lesson_id)
    uid, db = current_user()["id"], get_db()

    def has(table):
        return db.execute(f"SELECT 1 FROM {table} WHERE user_id=? AND lesson_id=?", (uid, lesson_id)).fetchone()

    note = db.execute("SELECT body FROM notes WHERE user_id=? AND lesson_id=?", (uid, lesson_id)).fetchone()
    return jsonify(completed=bool(has("completions")), bookmarked=bool(has("bookmarks")),
                   note=note["body"] if note else "")
