from unittest import TestCase
from unittest.mock import patch
import probe, poll


class ProbeTests(TestCase):
    def test_linux(self):
        def fixture(path):
            return {
                "/proc/stat": "cpu 40 2 100 200 0 0 0 0",
                "/proc/meminfo": "MemTotal: 123 kB\nMemAvailable: 76 kB",
                "/proc/net/dev": "header\nheader\neth0: 55 0 0 0 0 0 0 0 66",
                "/proc/uptime": "345.0 20.0",
            }[path]

        with patch.object(probe, "read", side_effect=fixture), patch.object(
            probe.glob, "glob", return_value=[]
        ), patch.object(probe.time, "sleep"):
            s = probe.linux()
            self.assertEqual((s["rx"], s["tx"], s["available"]), (55, 66, 76 * 1024))

    def test_degraded(self):
        with patch.object(
            probe, "read", side_effect=["1", 'mdState="STARTED"\nmdNumDisabled="1"']
        ), patch.object(
            probe.glob, "glob", return_value=["/sys/block/md0/md/degraded"]
        ), patch.object(
            probe.shutil, "which", return_value=None
        ), patch.object(
            probe, "run", side_effect=["failed", "Listing...\nupdate/stable-security 1"]
        ):
            s = probe.diagnostics({"services": ["sshd"], "apt": True}, False)
            self.assertEqual(
                s["health"], {"md0": "critical", "Unraid array": "critical"}
            )
            self.assertEqual(s["updates"], 1)
            self.assertEqual(s["services"]["sshd"], "failed")

    def test_windows_contract(self):
        s = dict(
            schema=1,
            id="win",
            os="Windows",
            cpu=5,
            cores=2,
            ram=100,
            available=60,
            uptime=900,
            load=None,
            rx=20,
            tx=10,
            services={},
            health={},
            volumes=[dict(path="C:", size=100, free=60)],
            temp=None,
        )
        self.assertIsNone(poll.c.sample(s, "win")["load"])

    def test_unsupported_health(self):
        with patch.object(probe, "read", return_value=""), patch.object(
            probe.glob, "glob", return_value=[]
        ), patch.object(probe.shutil, "which", return_value=None), patch.object(
            probe, "run", return_value=""
        ):
            s = probe.diagnostics({"smart": ["/dev/sda"], "services": ["web"]}, True)
            self.assertEqual(s["health"]["SMART /dev/sda"], "unknown")
            self.assertEqual(s["services"]["web"], "unknown")
