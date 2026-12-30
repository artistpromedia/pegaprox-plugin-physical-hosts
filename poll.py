"""Single bounded polling cycle, scheduled by systemd."""

import time, json, subprocess, sys, selectors, os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "physical_hosts"))
import core as c


# The installed worker uses a standalone copy of core, without Flask.
def fetch(h):
    cmd = [
        "/usr/bin/ssh",
        "-T",
        "-F",
        "/dev/null",
        "-oBatchMode=yes",
        "-oStrictHostKeyChecking=yes",
        "-oIdentitiesOnly=yes",
        "-oClearAllForwardings=yes",
        "-oConnectTimeout=4",
        "-oUserKnownHostsFile=/etc/physical-hosts/known_hosts",
        "-oGlobalKnownHostsFile=/dev/null",
        "-i",
        "/etc/physical-hosts/monitor",
        "-l",
        h["user"],
        h["address"],
        "sample",
    ]
    end = time.monotonic() + 11
    with subprocess.Popen(
        cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as proc, selectors.DefaultSelector() as sel:
        try:
            sel.register(proc.stdout, selectors.EVENT_READ)
            raw = bytearray()
            while True:
                if not sel.select(end - time.monotonic()) or time.monotonic() >= end:
                    raise TimeoutError()
                block = os.read(proc.stdout.fileno(), 8192)
                if not block:
                    break
                raw.extend(block)
                c.check(len(raw) <= 131072)
            if proc.wait(timeout=end - time.monotonic()):
                raise OSError()
            return json.loads(raw)
        finally:
            if proc.poll() is None:
                proc.kill()


def collect(h):
    try:
        return c.sample(fetch(h), h["id"])
    except Exception as e:
        return {"error": type(e).__name__}


def cycle(root=c.ROOT, state=c.STATE, now=None):
    hosts = [h for h in c.fleet(root, state).values() if h["enabled"]]
    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(collect, hosts))
    at = int(time.time()) if now is None else now
    db = c.connect(state / "data/history.db", True)
    try:
        with db:
            for h, d in zip(hosts, results):
                key = h["id"]
                old = c.latest(db, key, at)
                if old["state"] == "Online" and old["at"] < at and "error" not in d:
                    for k in ("rx", "tx"):
                        if d[k] is None or old.get(k) is None:
                            continue
                        diff = d[k] - old[k]
                        if diff >= 0 and d["uptime"] >= old["uptime"]:
                            d[k + "Rate"] = round(diff / (at - old["at"]), 1)
                db.execute(
                    "INSERT OR REPLACE INTO samples VALUES (?,?,?)",
                    (key, at, json.dumps(d)),
                )
                current = c.latest(db, key, at)
                before = c.alerts(h, old)
                after = c.alerts(h, current)
                if after or (before and old["state"] != "Pending"):
                    print(json.dumps(dict(id=key, at=at, alerts=after)), flush=True)
            db.execute("DELETE FROM samples WHERE at<?", (at - 7 * 86400,))
    finally:
        db.close()


if __name__ == "__main__":
    cycle()
