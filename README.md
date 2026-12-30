# PegaProx Physical Hosts 1.0.0-rc.1

artistpro · candidate for project review · AGPL-3.0-only

Monitor physical computers and NAS appliances with the same PegaProx login. Download the [release assets](https://github.com/artistpromedia/pegaprox-plugin-physical-hosts/releases/tag/v1.0.0-rc.1) and open **docs/demo.html** from the packaged ZIP in any modern browser to try the dashboard offline. It uses fictitious devices, makes no requests and forgets edits on reload. The release is intended for lab validation before production deployment. See [test results](docs/TESTING.md) and [security boundaries](SECURITY.md).

## What ships

- A PegaProx plugin with a searchable dashboard, state filters, per-machine views, enrollment from approved targets, thresholds and maintenance mode.
- One-minute SSH sampling and seven days of local SQLite history. Charts cover CPU, memory, lowest free-space percentage, temperature and receive/send rates. Gaps represent missing data. The state becomes stale after 150 seconds without an update.
- Local mount capacity, service states, OS kernel or edition, uptime, CPU load and optional storage checks. Low disk, high CPU, high RAM use, temperature, failed checks, connectivity and available security updates appear as dashboard alerts. The worker also prints active alerts to the journal each cycle. Maintenance mutes alerts and keeps collecting.
- An optional [All Guests source patch](docs/UPSTREAM.md) for maintainers. The dashboard works separately. The installer leaves PegaProx core files alone. All Guests integration requires the patch and an upstream frontend build.
- A staged installer, upgrade and removal tool, tests, CI definition and reproducible ZIP builder. No cloud service, external dashboard assets or client-side runtime packages are required.

## Platform coverage

| Target | Probe and limits |
| --- | --- |
| Linux, Raspberry Pi, Orange Pi, x86 mini PCs | Python 3, procfs and local file systems. Optional systemd services, thermal sensors, md RAID, ZFS, SMART and APT checks. |
| macOS | Python 3, Mach counters, estimated available RAM, local Data and external /Volumes mounts, system launchd jobs. No native CPU temperature or update count. |
| Unraid, TerraMaster, TrueNAS SCALE | Linux probe when Python 3 and a persistent restricted SSH account are supported. Unraid array status from readable runtime counters, Linux md and ZFS where exposed. Vendor-specific installation and persistence require lab validation. No TrueNAS CORE support. |
| Windows | Experimental PowerShell probe for Windows OpenSSH. Logical disks, service status, physical-disk health and adapter counters. No Unix load average, SMART attribute decoding or update count. |

Rates aggregate interfaces and may double-count bridges. The first sample and the first after reboot lack rates. APFS volumes and pooled storage may share capacity. Never add their free space together. Remote shares and virtual system mounts are excluded where identifiable. Unknown health means there is no usable reading. SMART uses smartctl in standby-aware mode with no self-test. APT counts packages with security-labelled origins from the local cache only. It does not refresh package lists. No patching, host power operations or remote management commands are exposed.

## Lab installation

1. Use a disposable single-node Debian PegaProx system with systemd, OpenSSH client, Python 3.11+, user and group pegaprox, and writable plugin directory /var/lib/pegaprox/plugins for that account. The collector uses only the Python standard library. The plugin uses PegaProx's Flask environment. Check same-origin session cookies and writable access to /var/lib/physical-hosts/ui for the PegaProx service under any local sandbox policy. Read SECURITY.md. Use a root-owned, unmodified release tree accessible to pegaprox, for example under /opt. Never run a checkout writable by another user as root.
2. From the extracted directory verify the checksums, review manage.py and run the installer. It refuses a pre-existing pilot. No timer is activated by installation.

```sh
sha256sum -c SHA256SUMS
python3 -I manage.py install
sudo python3 -I manage.py install --apply
```

3. Provision the collector key as phmon at /etc/physical-hosts/monitor with mode 0600. Put independently verified OpenSSH entries for target IPs in /etc/physical-hosts/known_hosts, root-owned and readable by phmon. Never put keys inside the plugin. If a new dedicated key is needed, generate it locally using ssh-keygen and keep the private half on the collector. Use an unattended key only with the forced command restrictions below.
4. On each approved Linux or macOS target, install probe.py as /usr/local/libexec/physical-hosts-probe.py and deploy/probe.example.json as /etc/physical-hosts-probe.json. Both must be root-owned and readable but not writable by the dedicated monitoring account. Set a unique lowercase id matching the inventory. List optional system service names under services, device paths under smart and set apt true only for supported hosts. Keep checks short enough for the 11 second per-host budget. Use deploy/authorized_keys.example as the pattern for the account's restricted public key. Use the actual absolute Python path on that machine. Do not grant the monitoring account permission to change this policy. To test locally as that account run the exact forced command and check the one-line JSON. On Windows use a protected C:\ProgramData\PhysicalHosts\probe.json and probe.ps1 with a restricted OpenSSH ForceCommand invoking PowerShell -NoProfile -NonInteractive -File and disabled forwarding. Validate in a Windows lab before use.
5. Adapt deploy/targets.example.json to /etc/physical-hosts/targets.json. The inventory is root-owned and readable by pegaprox and phmon. Use literal IP addresses, dedicated usernames and unique, stable IDs. Up to 64 targets are accepted. Start with one. For example the shipped demo uses the documentation-only address 192.0.2.10. No actual target is enrolled at installation.
6. Rescan plugins in PegaProx settings, review the third-party warning and enable Physical Hosts. Open the dashboard using an administrator account. Choose **Enroll host**, select an approved target, review the label and thresholds, and save. A direct same-origin dashboard route is /api/plugins/physical_hosts/api/ui. From the lab server activate the dedicated timer and inspect its logs.

```sh
sudo systemctl enable --now physical-hosts.timer
journalctl -u physical-hosts.service -n 30
```

7. Check that Pending changes to Online, compare the mount readings with the host, and wait for two samples before checking rates. Unreachable means SSH, identity, timeout or schema failure. Check the forced command, pinned key and matching IDs before retrying. Dashboard data refreshes every 30 seconds when visible. Admin settings are stored outside the plugin directory. Editing a threshold affects dashboard alerts immediately and journal alerts on the next cycle.

## Maintenance and rollback

The plugin is separate from the OS package. Preserve /etc/physical-hosts, /var/lib/physical-hosts, /opt/physical-hosts, the plugin directory and systemd units in your backup plan. A future upstream API change or package replacement may require a compatibility update. Validate upgrades against a clone. No watchdog modifies the web bundle.

For upgrade or removal, disable the plugin in PegaProx without deleting it. Stop only physical-hosts.timer in the lab and wait for physical-hosts.service to finish. Back up the previous release and state. Run sudo python3 -I manage.py upgrade --apply from the new release or sudo python3 -I manage.py remove --apply. The tool stages the previous plugin in the hidden sibling .previous-physical-hosts. Archive that directory before a subsequent operation. Upgrade retains configuration and history. Rescan, enable the new plugin and start its timer after review. If validation fails, leave the new timer off, restore the previous release files and compatible state from backup, and reload the plugin. Do not assume multi-directory deployment is atomic. Removal retains the disabled account, keys, settings, database, archived plugin and retired collector for deliberate recovery. Revoke the remote keys separately. Do not reuse an existing pilot or run overlapping collectors.

## Development

Run the commands in docs/TESTING.md. Use python3 build.py to create dist/ from the explicit source list. The ZIP includes the offline demo and SHA256SUMS. The npm dependencies are for tests only. Source and changes are offered under GNU AGPL version 3, matching the proposed upstream contribution. Review licensing before publication.
