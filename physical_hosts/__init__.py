"""PegaProx HTTP adapter. No SSH access or arbitrary target entry."""

import time, json, os, tempfile, fcntl, logging
from pathlib import Path
from flask import request, jsonify, Response
from pegaprox.api.plugins import register_plugin_route
from pegaprox.models.permissions import ROLE_ADMIN
from . import core as c

ROOT, STATE = c.ROOT, c.STATE


def overview():
    now = int(time.time())
    db = c.connect(STATE / "data/history.db")
    try:
        hosts = []
        for key, h in c.fleet(ROOT, STATE).items():
            d = (
                c.latest(db, key, now)
                if h["enabled"]
                else dict(state="Disabled", at=None)
            )
            hosts.append(
                {
                    k: h[k]
                    for k in (
                        "name",
                        "address",
                        "id",
                        "model",
                        "enabled",
                        "maintenance",
                        "limits",
                    )
                }
                | d
                | dict(alerts=c.alerts(h, d))
            )
        return jsonify(hosts=hosts, now=now)
    finally:
        if db:
            db.close()


def history():
    key = request.args.get("id", "")
    if key not in c.fleet(ROOT, STATE):
        return jsonify(error="Unknown host"), 404
    db = c.connect(STATE / "data/history.db")
    points = []
    try:
        if db:
            hours = {"1": 1, "24": 24, "168": 168}.get(request.args.get("hours"), 24)
            for at, raw in db.execute(
                "SELECT at,data FROM samples WHERE host=? AND at>=? ORDER BY at",
                (key, int(time.time()) - hours * 3600),
            ):
                data = json.loads(raw)
                points.append(
                    {
                        "at": at,
                        **{
                            k: data.get(k)
                            for k in (
                                "cpu",
                                "memory",
                                "free",
                                "temp",
                                "rxRate",
                                "txRate",
                            )
                        },
                    }
                )
        return jsonify(points=points)
    finally:
        if db:
            db.close()


def configure():
    if (
        request.headers.get("X-Physical-Hosts") != "1"
        or request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
        or request.mimetype != "application/json"
    ):
        return jsonify(error="Same-origin JSON required"), 403
    if not request.content_length or request.content_length > 4096:
        return jsonify(error="Invalid size"), 413
    folder = STATE / "ui"
    path = folder / "settings.json"
    try:
        payload = request.get_json()
        key = payload["id"]
        new = c.settings(payload["settings"])
        with (folder / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if key not in c.fleet(ROOT, STATE):
                raise ValueError()
            prefs = json.loads(path.read_text()) if path.exists() else {}
            prefs[key] = new
            with tempfile.NamedTemporaryFile("w", dir=folder, delete=False) as tmp:
                json.dump(prefs, tmp)
                tmp.flush()
                os.fchmod(tmp.fileno(), 0o640)
                os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        logging.info(
            "physical_hosts configuration changed host=%s enabled=%s maintenance=%s",
            key,
            new["enabled"],
            new["maintenance"],
        )
        return jsonify(saved=True)
    except (TypeError, KeyError, ValueError):
        return jsonify(error="Invalid settings or unknown host"), 400


def ui():
    page = Path(__file__).with_name("dashboard.html").read_text()
    return Response(
        page,
        mimetype="text/html",
        headers={
            "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'"
        },
    )


def guard(handler, method="GET"):
    def wrapped():
        session = getattr(request, "session", None) or {}
        if (
            session.get("role") != ROLE_ADMIN
            or session.get("effective_role", ROLE_ADMIN) != ROLE_ADMIN
        ):
            return jsonify(error="Admin only"), 403
        if request.method != method:
            return jsonify(error="Method not allowed"), 405
        response = handler()
        if isinstance(response, Response):
            response.headers["Cache-Control"] = "private, no-store"
        return response

    return wrapped


def register(app):
    for path, fn in [
        ("ui", ui),
        ("hosts", overview),
        ("history", history),
        ("configure", configure),
    ]:
        register_plugin_route(
            "physical_hosts", path, guard(fn, "POST" if path == "configure" else "GET")
        )
