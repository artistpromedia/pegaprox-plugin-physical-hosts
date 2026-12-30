"""Offline release builder. Exact file list excludes local configuration and keys."""

import zipfile, hashlib, json, re, sys
from pathlib import Path

root = Path(__file__).resolve().parent


def digest(b):
    return hashlib.sha256(b).hexdigest()


def build(out):
    out.mkdir(exist_ok=True, parents=True)
    version = json.loads((root / "physical_hosts/manifest.json").read_text())["version"]
    files = """LICENSE README.md SECURITY.md build.py manage.py poll.py probe.py probe.ps1
    package.json package-lock.json tests/ci.yml tests/browser.py tests/debian.sh
    physical_hosts/manifest.json physical_hosts/__init__.py physical_hosts/core.py physical_hosts/dashboard.html
    deploy/physical-hosts.timer deploy/physical-hosts.service deploy/targets.example.json deploy/probe.example.json deploy/authorized_keys.example
    tests/test_plugin.py tests/test_probes.py tests/ui.cjs docs/demo.js docs/all-guests.patch docs/TESTING.md docs/UPSTREAM.md""".split()
    blobs = {}
    for f in files:
        p = root / f
        if p.resolve() != p:
            raise ValueError("Link in source")
        blobs[f] = p.read_bytes()
    ui = blobs["physical_hosts/dashboard.html"].decode()
    demo = (
        ui[: ui.index("    async function api(")]
        + blobs["docs/demo.js"].decode()
        + ui[ui.index("    function render()") :]
    )
    demo = demo.replace(
        "PEGAPROX &nbsp; / &nbsp; INFRASTRUCTURE", "OFFLINE DEMO · SYNTHETIC DATA"
    ).replace("Polling every minute", "Simulated · changes reset on reload")
    if "fetch(" in demo or "OFFLINE DEMO" not in demo:
        raise ValueError("Check demo isolation")
    blobs["docs/demo.html"] = demo.encode()
    for f, data in blobs.items():
        if re.search(
            rb"BEGIN [A-Z ]*PRIVATE KEY|ssh-ed25519 A{4}|/U[s]ers/|192\.168\.|\b10\.\d+\.\d+\.\d+|\b172\.(?:1[6-9]|2\d|3[01])\.\d+\.",
            data,
        ):
            raise ValueError("Possible sensitive data in " + f)
    blobs["SHA256SUMS"] = "".join(
        digest(data) + "  " + f + "\n" for f, data in sorted(blobs.items())
    ).encode()
    name = "PegaProx-Physical-Hosts-" + version
    dest = out / (name + ".zip")
    with zipfile.ZipFile(dest, "w") as z:
        for f, data in sorted(blobs.items()):
            info = zipfile.ZipInfo(name + "/" + f, (2026, 12, 30, 0, 0, 0))
            info.external_attr = 0o100644 << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    (out / (name + "-Demo.html")).write_bytes(blobs["docs/demo.html"])
    print(digest(dest.read_bytes()), dest.name)


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else "dist"))
