"""Optional accounts. Registering keeps the guest's existing progress."""
import re
import time

from flask import Blueprint, abort, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from ..models.database import get_db
from ..services.content_service import LEVELS
from .common import current_user, json_body

bp = Blueprint("auth", __name__, url_prefix="/api")
_failures: dict[str, list[float]] = {}
MAX_FAILURES, WINDOW_SECONDS = 8, 300


def _public(user) -> dict:
    return {"username": user["username"], "level": user["level"], "dailyGoal": user["daily_goal_minutes"]}


def _credentials() -> tuple[str, str]:
    data = json_body()
    username, password = str(data.get("username", "")).strip(), str(data.get("password", ""))
    if not re.fullmatch(r"[A-Za-z0-9_]{3,24}", username):
        abort(400, "Username: 3-24 letters, numbers or underscores.")
    if not 8 <= len(password) <= 128:
        abort(400, "Password must be 8-128 characters.")
    return username, password


@bp.get("/me")
def me():
    return jsonify(_public(current_user()))


@bp.put("/me")
def update_me():
    data, user, db = json_body(), current_user(), get_db()
    level = data.get("level", user["level"])
    goal = data.get("dailyGoal", user["daily_goal_minutes"])
    if level not in LEVELS or type(goal) is not int or not 1 <= goal <= 240:
        abort(400, "Invalid level or daily goal.")
    db.execute("UPDATE users SET level=?, daily_goal_minutes=? WHERE id=?", (level, goal, user["id"]))
    db.commit()
    return jsonify(_public(current_user()))


@bp.post("/register")
def register():
    username, password = _credentials()
    user, db = current_user(), get_db()
    if user["username"]:
        abort(400, "You are already signed in.")
    if db.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
        abort(409, "That username is taken.")
    db.execute("UPDATE users SET username=?, password_hash=? WHERE id=?",
               (username, generate_password_hash(password), user["id"]))
    db.commit()
    return jsonify(_public(current_user())), 201


@bp.post("/login")
def login():
    key, now = request.remote_addr or "?", time.time()
    recent = [t for t in _failures.get(key, []) if now - t < WINDOW_SECONDS]
    if len(recent) >= MAX_FAILURES:
        abort(429, "Too many attempts. Try again in a few minutes.")
    username, password = _credentials()
    user = get_db().execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if not user or not check_password_hash(user["password_hash"], password):
        _failures[key] = recent + [now]
        abort(401, "Wrong username or password.")
    session.clear()
    session.permanent = True
    session["uid"] = user["id"]
    return jsonify(_public(user))


@bp.post("/logout")
def logout():
    json_body()
    session.clear()
    return "", 204
