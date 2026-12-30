"""Package deployment. Run only on a lab host after reviewing README."""

from pathlib import Path
import argparse, os, shutil, subprocess, tempfile, sys

SRC = Path(__file__).resolve().parent
FILES = ["manifest.json", "__init__.py", "core.py", "dashboard.html"]
UNITS = ["physical-hosts." + ext for ext in ("service", "timer")]
MARK = ".artistpro-physical-hosts-v1"


def require(cond, msg):
    if not cond:
        raise SystemExit(msg)


def plugin_step(base, action):
    # Run under the PegaProx account, including backup and rollback operations.
    dest = base / "physical_hosts"
    backup = base / ".previous-physical-hosts"
    require(base.is_dir(), "Plugin directory missing")
    require(not dest.is_symlink() and not backup.is_symlink(), "Unsafe deployment path")
    if action == "install":
        require(not dest.exists(), "Existing plugin or pilot detected")
    else:
        require((dest / MARK).is_file(), "Unmanaged plugin, refusing changes")
    if action in ("upgrade", "remove"):
        require(not backup.exists(), "Archive .previous-physical-hosts first")
    if action == "remove":
        dest.rename(backup)
        return
    tmp = Path(tempfile.mkdtemp(dir=base, prefix=".new-ph-"))
    try:
        for f in FILES:
            shutil.copyfile(SRC / "physical_hosts" / f, tmp / f)
        (tmp / MARK).touch()
        if action == "upgrade":
            dest.rename(backup)
        try:
            tmp.rename(dest)
        except Exception:
            if action == "upgrade":
                backup.rename(dest)
            raise
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)


def deploy(action, root, real):
    base = root / "var/lib/pegaprox/plugins"
    conf = root / "etc/physical-hosts"
    app = root / "opt/physical-hosts"
    state = root / "var/lib/physical-hosts"
    units = root / "etc/systemd/system"
    require(base.is_dir() and units.is_dir(), "Expected Debian layout missing")
    require(
        not any(p.is_symlink() for p in (app, conf, state, units, base)),
        "Unexpected link",
    )
    if action == "remove":
        require(
            not app.with_name("physical-hosts.retired").exists(),
            "Archive retired files first",
        )
    if action == "install":
        require(
            not any(
                p.exists()
                for p in [
                    app,
                    conf,
                    state,
                    base / "physical_hosts",
                    *[units / x for x in UNITS],
                ]
            ),
            "Existing installation or pilot detected",
        )
    else:
        require((app / MARK).is_file(), "Unmanaged deployment")

    def run(*args):
        subprocess.run(args, check=True)

    if real:
        require(os.geteuid() == 0 and sys.platform == "linux", "Requires Linux root")
        import pwd, grp

        pwd.getpwnam("pegaprox")
        grp.getgrnam("pegaprox")
        if action == "install":
            try:
                pwd.getpwnam("phmon")
            except KeyError:
                run(
                    "useradd",
                    "--system",
                    "--user-group",
                    "--no-create-home",
                    "--shell",
                    "/usr/sbin/nologin",
                    "phmon",
                )
            else:
                raise SystemExit("phmon already exists")
        if action != "install":
            for unit in UNITS:
                require(
                    subprocess.run(
                        ["systemctl", "is-active", "--quiet", unit]
                    ).returncode
                    == 3,
                    "Wait for an inactive physical-hosts unit before maintenance",
                )
        run(
            "runuser",
            "-u",
            "pegaprox",
            "--",
            "/usr/bin/python3",
            "-I",
            "-B",
            str(SRC / "manage.py"),
            "plugin-" + action,
        )
    else:
        plugin_step(base, action)
    if action == "remove":
        if real:
            run("systemctl", "disable", UNITS[1])
        for name in UNITS:
            (units / name).unlink()
        app.rename(app.with_name("physical-hosts.retired"))
    else:
        if action == "install":
            for folder, owner, group, mode in [
                (app, "root", "root", 0o755),
                (state, "root", "root", 0o755),
                (state / "data", "phmon", "pegaprox", 0o2750),
                (state / "ui", "pegaprox", "phmon", 0o2750),
                (conf, "root", "root", 0o755),
            ]:
                folder.mkdir(parents=True)
                if real:
                    shutil.chown(folder, owner, group)
                folder.chmod(mode)
            (app / MARK).touch()
            (conf / "targets.json").write_text("[]\n")
            (conf / "targets.json").chmod(0o644)
        for src, dest in [
            (SRC / "poll.py", app / "poll.py"),
            (SRC / "physical_hosts/core.py", app / "core.py"),
        ] + [(SRC / "deploy" / x, units / x) for x in UNITS]:
            with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
                f.write(src.read_bytes())
                os.fchmod(f.fileno(), 0o644)
            os.replace(f.name, dest)
    if real:
        run("systemctl", "daemon-reload")
    print("Files staged. No PegaProx restart. No monitoring started.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "action",
        choices=[
            "install",
            "upgrade",
            "remove",
            "plugin-install",
            "plugin-upgrade",
            "plugin-remove",
        ],
    )
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    if args.action.startswith("plugin-"):
        import pwd

        require(
            os.geteuid() == pwd.getpwnam("pegaprox").pw_uid,
            "Internal unprivileged phase",
        )
        plugin_step(Path("/var/lib/pegaprox/plugins"), args.action[7:])
    elif args.apply:
        deploy(args.action, Path("/"), True)
    else:
        print("Dry run only. Review README and supply --apply to " + args.action + ".")
