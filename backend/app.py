"""Application factory. Run with: python -m backend.app"""
from flask import Flask, jsonify, send_from_directory
from werkzeug.exceptions import HTTPException

from .config import DATA_DIR, FRONTEND_DIR, load_config
from .models.database import close_db, init_db
from .routes import auth_routes, content_routes, progress_routes
from .services.content_service import ContentService

# 'wasm-unsafe-eval' lets the Stockfish WebAssembly engine compile.
CSP = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data:; worker-src 'self'; object-src 'none'; frame-ancestors 'none'")


def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config.update(load_config(overrides))
    init_db(app.config["DATABASE_PATH"])
    app.extensions["content"] = ContentService(DATA_DIR)
    app.teardown_appcontext(close_db)
    for module in (content_routes, progress_routes, auth_routes):
        app.register_blueprint(module.bp)

    @app.get("/")
    def index():
        return send_from_directory(FRONTEND_DIR, "index.html")

    @app.get("/<path:filename>")
    def static_files(filename):
        mimetype = "text/javascript" if filename.endswith((".js", ".mjs")) else (
            "application/wasm" if filename.endswith(".wasm") else None)
        return send_from_directory(FRONTEND_DIR, filename, mimetype=mimetype)

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=error.description), error.code

    @app.after_request
    def security_headers(response):
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000)
