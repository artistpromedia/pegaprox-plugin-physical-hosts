"""Forced-command probe. All commands and paths come from local policy."""

import os, sys, platform, time, re, json, subprocess, shutil, glob
from pathlib import Path

os.environ.update(
    LC_ALL="C", PATH="/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:/opt/homebrew/bin"
)


def run(*args):
    try:
        return subprocess.run(
            args, capture_output=True, text=True, timeout=2
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def read(p):
    try:
        return Path(p).read_text().strip()
    except OSError:
        return ""


def volumes(mac):
    paths = ["/System/Volumes/Data" if mac else "/"]
    if mac:
        for line in run("/sbin/mount").splitlines():
            m = re.match(r"/dev/\S+ on (.+) \(", line)
            if m and m[1].startswith("/Volumes/"):
                paths.append(m[1])
    else:
        for line in read("/proc/self/mounts").splitlines():
            dev, path, kind, *_ = line.split()
            if (
                path == "/mnt/user"
                or dev.startswith("/dev/")
                or kind in ("zfs", "btrfs", "fuse.shfs", "fuseblk", "bcachefs")
            ):
                paths.append(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), path))
    out = []
    for path in dict.fromkeys(paths):
        try:
            fs = os.statvfs(path)
            if fs.f_blocks:
                out.append(
                    dict(
                        path=path,
                        size=fs.f_blocks * fs.f_frsize,
                        free=max(0, fs.f_bavail) * fs.f_frsize,
                    )
                )
        except OSError:
            pass
    return out


def linux():
    def ticks():
        v = list(map(int, read("/proc/stat").splitlines()[0].split()[1:9]))
        return sum(v), sum(v[3:5])

    a, b = ticks()
    mem = {
        r.split(":")[0]: int(r.split()[1]) * 1024
        for r in read("/proc/meminfo").splitlines()
        if "kB" in r
    }
    net = [
        line.split(":")[1].split()
        for line in read("/proc/net/dev").splitlines()[2:]
        if line.split(":")[0].strip() != "lo"
    ]
    temps = []
    for f in glob.glob("/sys/class/thermal/thermal_zone*/type") + glob.glob(
        "/sys/class/hwmon/hwmon*/name"
    ):
        if re.search("cpu|k10temp|coretemp|soc_thermal", read(f), re.I):
            raw = read(
                Path(f).with_name("temp" if f.endswith("type") else "temp1_input")
            )
            if raw.isdigit():
                temps.append(int(raw) / 1000)
    time.sleep(0.5)
    x, y = ticks()
    return dict(
        cpu=round(100 * (1 - (y - b) / max(1, x - a)), 1),
        ram=mem["MemTotal"],
        available=mem["MemAvailable"],
        uptime=int(float(read("/proc/uptime").split()[0])),
        temp=max(temps, default=None),
        rx=sum(int(v[0]) for v in net),
        tx=sum(int(v[8]) for v in net),
    )


def darwin():
    import ctypes as C

    lib = C.CDLL("/usr/lib/libSystem.B.dylib")

    def ticks():
        buf = (C.c_uint * 4)()
        count = C.c_uint(4)
        if lib.host_statistics(lib.mach_host_self(), 3, buf, C.byref(count)):
            raise RuntimeError()
        return list(buf)

    a = ticks()
    ram = int(run("sysctl", "-n", "hw.memsize"))
    boot = int(re.search(r"sec = (\d+)", run("sysctl", "-n", "kern.boottime"))[1])
    pages = {
        k: int(v) for k, v in re.findall(r"^(.*?):\s+(\d+)\.", run("vm_stat"), re.M)
    }
    avail = sum(
        pages[k] for k in ["Pages free", "Pages inactive", "Pages speculative"]
    ) * os.sysconf("SC_PAGE_SIZE")
    lines = run("netstat", "-ibn").splitlines()
    header = lines[0].split() if lines else []
    net = [r.split() for r in lines[1:] if "<Link#" in r and not r.startswith("lo")]

    def total(k):
        if not net or k not in header:
            return None
        return sum(
            int(v[header.index(k)])
            for v in net
            if len(v) > header.index(k) and v[header.index(k)].isdigit()
        )

    time.sleep(0.5)
    delta = [(x - y) % 2**32 for x, y in zip(ticks(), a)]
    return dict(
        cpu=round(100 * (1 - delta[2] / max(1, sum(delta))), 1),
        ram=ram,
        available=min(ram, avail),
        uptime=int(time.time()) - boot,
        temp=None,
        rx=total("Ibytes"),
        tx=total("Obytes"),
    )


def diagnostics(cfg, mac):
    health = {}
    for name in glob.glob("/sys/block/md*/md/degraded"):
        value = read(name)
        health[Path(name).parents[1].name] = (
            "unknown" if not value.isdigit() else "critical" if int(value) else "ok"
        )
    # Read the optional Unraid runtime summary without opening array disks.
    unraid = read("/var/local/emhttp/var.ini")
    if unraid:
        summary = dict(re.findall(r'^([a-zA-Z0-9_]+)="?([^"\n]*)', unraid, re.M))
        health["Unraid array"] = "unknown"
        if (
            summary.get("mdState") == "STARTED"
            and summary.get("mdNumDisabled", "").isdigit()
        ):
            health["Unraid array"] = (
                "critical" if int(summary["mdNumDisabled"]) else "ok"
            )
        elif summary.get("mdState") == "STOPPED":
            health["Unraid array"] = "critical"
    if shutil.which("zpool"):
        for row in run("zpool", "list", "-H", "-o", "name,health").splitlines():
            name, state = row.split()
            health["ZFS " + name] = "ok" if state == "ONLINE" else "critical"
    for device in cfg.get("smart", []):
        if not re.fullmatch("/dev/[a-zA-Z0-9_]+", device):
            raise ValueError("Invalid device")
        result = run("smartctl", "-n", "standby", "-H", "-j", device)
        try:
            passed = json.loads(result)["smart_status"]["passed"]
        except (ValueError, KeyError, TypeError):
            passed = None
        health["SMART " + device] = (
            "ok" if passed is True else "critical" if passed is False else "unknown"
        )
    services = {}
    for name in cfg.get("services", []):
        if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.@-]*", name):
            raise ValueError("Invalid service")
        if mac:
            status = run("launchctl", "print", "system/" + name)
            value = (
                ("active" if "state = running" in status else "inactive")
                if status
                else "unknown"
            )
        else:
            value = run("systemctl", "is-active", name)
        services[name] = (
            value if value in ("active", "inactive", "failed") else "unknown"
        )
    updates = None
    if cfg.get("apt") and not mac:
        result = run("apt", "list", "--upgradable")
        if result.startswith("Listing"):
            updates = sum("security" in r.lower() for r in result.splitlines())
    return dict(health=health, services=services, updates=updates)


def main():
    cfg = json.loads(read("/etc/physical-hosts-probe.json"))
    mac = platform.system() == "Darwin"
    data = darwin() if mac else linux()
    data.update(diagnostics(cfg, mac))
    data.update(
        id=cfg["id"],
        schema=1,
        os=platform.system() + " " + platform.release(),
        volumes=volumes(mac),
        cores=os.cpu_count(),
        load=os.getloadavg()[0],
    )
    print(json.dumps(data, allow_nan=False))


if __name__ == "__main__":
    main()
