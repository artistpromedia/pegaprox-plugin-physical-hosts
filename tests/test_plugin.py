"""Isolated fixtures. PPH_PROXY optionally points at a reviewed upstream plugins.py."""

import unittest, os, sys, json, importlib.util, tempfile, types, time, shutil
from unittest.mock import patch
from pathlib import Path
from flask import Flask, request
import manage, poll, probe

c = poll.c
SRC = manage.SRC


def module(name, **values):
    mod = types.ModuleType(name)
    mod.__dict__.update(values)
    sys.modules[name] = mod
    return mod


for name in (
    "pegaprox",
    "pegaprox.api",
    "pegaprox.utils",
    "pegaprox.core",
    "pegaprox.models",
    "pegaprox.globals",
    "plugins",
):
    module(name)
module("pegaprox.models.permissions", ROLE_ADMIN="admin")
module("pegaprox.constants", PLUGINS_DIR=str(SRC))
module("pegaprox.utils.audit", log_audit=lambda *a: None)
module("pegaprox.utils.auth", require_auth=lambda **kw: lambda f: f)
module("pegaprox.api.helpers", safe_error=str)
module("pegaprox.core.db", get_db=lambda: None)
app = Flask(__name__)
base = "/api/plugins/physical_hosts/api/"
if os.environ.get("PPH_PROXY"):
    spec = importlib.util.spec_from_file_location(
        "pegaprox.api.plugins", os.environ["PPH_PROXY"]
    )
    proxy = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = proxy
    spec.loader.exec_module(proxy)
    ok, detail = proxy.load_plugin(app, "physical_hosts")
    if not ok:
        raise RuntimeError(detail)
    plugin = sys.modules["plugins.physical_hosts"]
    app.register_blueprint(proxy.bp)
else:

    def register(pid, path, fn):
        app.add_url_rule(
            "/api/plugins/" + pid + "/api/" + path,
            path,
            fn,
            methods=["GET", "POST", "PUT", "DELETE"],
        )

    module("pegaprox.api.plugins", register_plugin_route=register)
    import physical_hosts as plugin

    plugin.register(app)


@app.before_request
def auth():
    request.session = dict(
        role=request.headers.get("Role", "admin"),
        effective_role=request.headers.get("Effective", "admin"),
    )


app.testing = True


def fixture(**kw):
    data = dict(
        schema=1,
        id="demo",
        os="Example",
        cpu=12,
        cores=4,
        ram=1000,
        available=500,
        uptime=900,
        load=1,
        rx=20,
        tx=10,
        services={"web": "active"},
        health={"md0": "ok"},
        volumes=[dict(path="/", size=100, free=80)],
        temp=41,
    )
    return data | kw


class Suite(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        plugin.ROOT = plugin.STATE = self.root
        for name in ("ui", "data"):
            (self.root / name).mkdir()
        self.targets = self.root / "targets.json"
        shutil.copy(SRC / "deploy/targets.example.json", self.targets)
        self.client = app.test_client()
        self.settings = dict(
            name="Demo", enabled=True, maintenance=False, limits=c.LIMITS.copy()
        )

    def save(self, **kw):
        return self.client.post(
            base + "configure",
            headers={"X-Physical-Hosts": "1"},
            json=dict(id="demo", settings=self.settings | kw),
        )

    def host(self):
        return self.client.get(base + "hosts").json["hosts"][0]

    def tick(self, at=None, **kw):
        with patch.object(poll, "fetch", return_value=fixture(**kw)):
            poll.cycle(self.root, self.root, at)

    def test_manifest(self):
        m = json.loads((SRC / "physical_hosts/manifest.json").read_text())
        self.assertEqual(m["version"], "1.0.0-rc.1")
        res = self.client.get(base + m["frontend_route"])
        self.assertIn(b"Physical Hosts", res.data)
        self.assertIn("no-store", res.headers["Cache-Control"])

    def test_admin(self):
        for route in ("ui", "hosts", "history", "configure"):
            for k in ("Role", "Effective"):
                self.assertEqual(
                    self.client.get(base + route, headers={k: "viewer"}).status_code,
                    403,
                )

    def test_no_cross_site(self):
        for headers in ({}, {"X-Physical-Hosts": "1", "Sec-Fetch-Site": "cross-site"}):
            self.assertEqual(
                self.client.post(
                    base + "configure", headers=headers, json={}
                ).status_code,
                403,
            )
        self.assertEqual(self.client.get(base + "configure").status_code, 405)
        self.assertEqual(self.client.post(base + "hosts").status_code, 405)

    def test_settings(self):
        for kw in (
            dict(name=""),
            dict(address="anywhere"),
            dict(enabled=1),
            dict(limits=c.LIMITS | dict(cpu=-1)),
        ):
            self.assertEqual(self.save(**kw).status_code, 400)

    def test_approval(self):
        self.assertEqual(self.host()["state"], "Disabled")
        with patch.object(poll, "fetch") as f:
            poll.cycle(self.root, self.root)
            f.assert_not_called()
        self.assertEqual(self.save().status_code, 200)
        self.assertEqual(self.host()["state"], "Pending")
        self.tick()
        self.assertEqual(self.host()["state"], "Online")
        self.assertNotIn("user", self.host())

    def test_stale(self):
        self.save()
        self.tick(int(time.time()) - 155)
        self.assertEqual(self.host()["alerts"], ["Stale"])

    def test_failure(self):
        self.save()
        with patch.object(poll, "fetch", side_effect=TimeoutError("private details")):
            poll.cycle(self.root, self.root)
        self.assertEqual(self.host()["state"], "Unreachable")
        self.assertNotIn("private", str(self.host()))

    def test_alerts(self):
        self.save()
        self.tick(
            cpu=95,
            temp=91,
            updates=3,
            available=5,
            services={"web": "failed"},
            health={"md0": "critical"},
            volumes=[
                dict(path="/", size=99, free=75),
                dict(path="/data", size=100, free=1),
            ],
        )
        self.assertEqual(len(self.host()["alerts"]), 7)
        self.save(maintenance=True)
        self.assertFalse(self.host()["alerts"])

    def test_history(self):
        now = int(time.time())
        self.save()
        for t in (now - 700000, now - 60, now):
            self.tick(t, rx=now == t and 620 or 20)
        self.assertEqual(self.host()["rxRate"], 10)
        self.assertEqual(
            len(self.client.get(base + "history?id=demo&hours=168").json["points"]), 2
        )
        self.assertEqual(self.client.get(base + "history?id=bogus").status_code, 404)
        with c.connect(self.root / "data/history.db") as db:
            self.assertEqual(
                db.execute("select count(*) from samples").fetchone()[0], 2
            )
        db.close()

    def test_missing_counters(self):
        self.save()
        now = int(time.time())
        self.tick(now - 60, rx=None, tx=None)
        self.tick(now)
        self.assertEqual(self.host()["state"], "Online")
        self.assertNotIn("rxRate", self.host())

    def test_reboot(self):
        self.save()
        self.tick(int(time.time()) - 60)
        self.tick(uptime=1, rx=500)
        self.assertNotIn("rxRate", self.host())

    def test_schema(self):
        for kw in (
            dict(cpu=float("nan")),
            dict(id="other"),
            dict(temp=999),
            dict(volumes=[]),
            dict(services={"bad": "x"}),
            dict(available=1200),
        ):
            with self.assertRaises(ValueError):
                c.sample(fixture(**kw), "demo")

    def test_target_validation(self):
        target = json.loads(self.targets.read_text())[0]
        for kw in (dict(address="-option"), dict(user="-x"), dict(id="../demo")):
            self.targets.write_text(json.dumps([target | kw]))
            with self.assertRaises(ValueError):
                c.targets(self.targets)

    def test_strict_ssh(self):
        with patch.object(poll.subprocess, "Popen", side_effect=OSError) as p:
            with self.assertRaises(OSError):
                poll.fetch(c.targets(self.targets)["demo"])
            args = p.call_args.args[0]
            self.assertIn("-oStrictHostKeyChecking=yes", args)
            self.assertIn("-oBatchMode=yes", args)
            self.assertEqual(args[-1], "sample")

    def test_mounts(self):
        with patch.object(
            probe, "run", return_value="/dev/disk9 on /Volumes/USB RAID (apfs, local)"
        ), patch.object(
            probe.os,
            "statvfs",
            return_value=types.SimpleNamespace(f_blocks=10, f_bavail=2, f_frsize=4),
        ):
            self.assertEqual(
                probe.volumes(True)[1], dict(path="/Volumes/USB RAID", size=40, free=8)
            )

    def test_smart(self):
        with patch.object(probe.glob, "glob", return_value=[]), patch.object(
            probe.shutil, "which", return_value=None
        ), patch.object(probe, "run", return_value='{"smart_status":{"passed":false}}'):
            self.assertEqual(
                probe.diagnostics({"smart": ["/dev/sda"]}, False)["health"][
                    "SMART /dev/sda"
                ],
                "critical",
            )

    def test_staging(self):
        for folder in ("var/lib/pegaprox/plugins", "etc/systemd/system"):
            (self.root / folder).mkdir(parents=True)

        def stage(a):
            manage.deploy(a, self.root, False)

        stage("install")
        with self.assertRaises(SystemExit):
            stage("install")
        config = self.root / "etc/physical-hosts/targets.json"
        config.write_text("preserve")
        stage("upgrade")
        self.assertEqual(config.read_text(), "preserve")
        folder = self.root / "var/lib/pegaprox/plugins"
        (folder / ".previous-physical-hosts").rename(self.root / "old")
        stage("remove")
        self.assertFalse((folder / "physical_hosts").exists())
        self.assertEqual(config.read_text(), "preserve")

    def test_refuse_pilot(self):
        dest = self.root / "physical_hosts"
        dest.mkdir()
        with self.assertRaises(SystemExit):
            manage.plugin_step(self.root, "upgrade")
