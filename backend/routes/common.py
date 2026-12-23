"""Shared request helpers: guest sessions, input validation."""
from datetime import date, datetime, timedelta, timezone

from flask import abort, current_app, request, session

from ..models.database import get_db


def current_user():
    """Row for this visitor; a guest row is created on first use."""
    db = get_db()
    user = None
    if "uid" in session:
        user = db.execute("SELECT * FROM users WHERE id=?", (session["uid"],)).fetchone()
    if user is None:
        cursor = db.execute("INSERT INTO users DEFAULT VALUES")
        db.commit()
        session.permanent = True
        session["uid"] = cursor.lastrowid
        user = db.execute("SELECT * FROM users WHERE id=?", (cursor.lastrowid,)).fetchone()
    return user


def json_body() -> dict:
    # Requiring JSON also blocks cross-site form posts.
    data = request.get_json(silent=True) if request.is_json else None
    if not isinstance(data, dict):
        abort(400, "Expected a JSON object.")
    return data


def valid_day(value) -> str:
    """The learner's local date; it may differ from UTC by one day."""
    try:
        day = date.fromisoformat(str(value))
    except ValueError:
        abort(400, "Invalid day.")
    if abs(day - datetime.now(timezone.utc).date()) > timedelta(days=1):
        abort(400, "Day is out of range.")
    return day.isoformat()


def content():
    return current_app.extensions["content"]
