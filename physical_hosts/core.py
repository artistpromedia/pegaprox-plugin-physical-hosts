"""Shared data contracts. No network or process access."""

import json, re, ipaddress, math, sqlite3
from pathlib import Path

ROOT = Path("/etc/physical-hosts")
STATE = Path("/var/lib/physical-hosts")
LIMITS = {"cpu": 90, "memory": 90, "free": 15, "temp": 80}


def check(condition):
    if not condition:
        raise ValueError("Invalid field")


def clean(s, n=120):
    check(isinstance(s, str) and 0 < len(s) <= n and s.isprintable() and s.strip())
    return s


def number(x, low=0, high=2**63 - 1):
    check(type(x) in (float, int) and low <= x <= high and math.isfinite(x))
    return x


def targets(path):
    rows = json.loads(path.read_text())
    check(type(rows) == list and len(rows) <= 64)
    out = {}
    for r in rows:
        check(type(r) == dict and set(r) == {"id", "address", "user", "model"})
        key = r["id"]
        check(re.fullmatch("[a-z][a-z0-9_-]{0,39}", key) and key not in out)
        check(re.fullmatch("[a-z_][a-z0-9_-]{0,31}", r["user"]))
        ip = ipaddress.ip_address(clean(r["address"]))
        check("%" not in r["address"] and not ip.is_multicast and not ip.is_unspecified)
        clean(r["model"])
        out[key] = r
    return out


def settings(x):
    check(type(x) == dict and set(x) == {"name", "maintenance", "enabled", "limits"})
    clean(x["name"], 64)
    check(type(x["maintenance"]) == bool and type(x["enabled"]) == bool)
    check(type(x["limits"]) == dict and x["limits"].keys() == LIMITS.keys())
    for k, v in x["limits"].items():
        number(v, 1, 125 if k == "temp" else 100)
    return x


def fleet(root=ROOT, state=STATE):
    hosts = targets(root / "targets.json")
    path = state / "ui/settings.json"
    prefs = json.loads(path.read_text()) if path.exists() else {}
    for key, r in hosts.items():
        r.update(
            settings(
                prefs.get(
                    key, dict(name=key, enabled=False, maintenance=False, limits=LIMITS)
                )
            )
        )
    return hosts


def sample(d, key):
    check(type(d) == dict and d["id"] == key and d["schema"] == 1)
    out = {"os": clean(d["os"]), "volumes": [], "services": {}, "health": {}}
    for k in ("ram", "available", "cores", "uptime", "cpu"):
        out[k] = number(d[k])
    check(
        0 < out["ram"]
        and out["available"] <= out["ram"]
        and out["cores"] >= 1
        and out["cpu"] <= 100
    )
    for k in ("rx", "tx"):
        out[k] = None if d.get(k) is None else number(d[k])
    out["load"] = None if d.get("load") is None else number(d["load"])
    out["temp"] = None if d.get("temp") is None else number(d["temp"], -80, 200)
    out["updates"] = None if d.get("updates") is None else number(d["updates"])
    check(type(d["volumes"]) == list and 1 <= len(d["volumes"]) <= 256)
    for v in d["volumes"]:
        size = number(v["size"], 1)
        out["volumes"].append(
            dict(path=clean(v["path"], 512), size=size, free=number(v["free"], 0, size))
        )
    for field, states in [
        ("services", ("active", "inactive", "failed", "unknown")),
        ("health", ("ok", "critical", "unknown")),
    ]:
        check(type(d[field]) == dict and len(d[field]) <= 128)
        for k, v in d[field].items():
            check(v in states)
            out[field][clean(k)] = v
    out["memory"] = round(100 * (1 - out["available"] / out["ram"]), 2)
    out["free"] = min(100 * v["free"] / v["size"] for v in out["volumes"])
    return out


def alerts(host, d):
    if host["maintenance"] or not host["enabled"]:
        return []
    if d["state"] != "Online":
        return [d["state"]]
    limits = host["limits"]
    items = [
        k.upper() + " high"
        for k in ("cpu", "memory", "temp")
        if d[k] is not None and d[k] >= limits[k]
    ]
    items += [
        "Low space on " + v["path"]
        for v in d["volumes"]
        if 100 * v["free"] / v["size"] < limits["free"]
    ]
    items += [k + " " + v for k, v in d["services"].items() if v != "active"]
    items += [k + " critical" for k, v in d["health"].items() if v == "critical"]
    if d["updates"]:
        items.append("Security updates available")
    return items


def latest(db, key, now):
    row = (
        db.execute(
            "SELECT at,data FROM samples WHERE host=? ORDER BY at DESC LIMIT 1", (key,)
        ).fetchone()
        if db
        else None
    )
    if not row:
        return dict(at=None, state="Pending")
    at, data = row
    d = json.loads(data)
    d.update(
        at=at,
        state=(
            "Stale"
            if not 0 <= now - at <= 150
            else ("Unreachable" if "error" in d else "Online")
        ),
    )
    return d


def connect(path, write=False):
    if not write and not path.exists():
        return None
    db = sqlite3.connect(
        path.as_uri() + ("?mode=rwc" if write else "?mode=ro"), uri=True, timeout=3
    )
    if write:
        db.execute(
            "CREATE TABLE IF NOT EXISTS samples(host TEXT,at INTEGER,data TEXT,PRIMARY KEY(host,at)) WITHOUT ROWID"
        )
        db.execute("CREATE INDEX IF NOT EXISTS samples_age ON samples(at)")
    return db
