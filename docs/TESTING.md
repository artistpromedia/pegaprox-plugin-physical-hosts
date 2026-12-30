# Validation record · December 30, 2026

Candidate 1.0.0-rc.1, isolated macOS workspace, Python 3.12, Flask 3.1.3, Node 26. No SSH sessions to fleet targets and no live service changes.

- 22 Python tests passed with a fixture router and again with the upstream plugin loader and route dispatcher. These are the same 22 cases. The latter runs the actual upstream plugins.py with stubbed PegaProx globals, database, audit and authentication. Sessions are injected to test plugin-level authorization. Upstream login and browser session policies remain outside the test.
- Covered admin and effective roles, method and origin restrictions, malformed data, approved enrollment, disabled polling, stale state, SSH failure, thresholds, maintenance, retention, reboot counters, SSH options, sample parsing, volume names, service checks, RAID and SMART fixtures, Windows payload and temporary-directory install, upgrade, removal and pilot collision.
- Dashboard DOM tests passed for untrusted display names, alert filtering, detail charts, enrollment, maintenance and permission loss. jsdom simulates dialog and canvas APIs. A real Chromium session could not start in the build environment, so browser rendering and screenshots remain unverified.
- The All Guests diff applied with git apply --check and compiled using esbuild. React rendered both mixed and physical-only cases in Corporate and Modern layouts against upstream source with surrounding UI hooks simulated. Physical rows have no selection input.
- The following upstream files matched PegaProx/project-pegaprox commit f90e1e77fd47a059460b840e0351bb487d21cdc4.

| Input | SHA-256 |
| --- | --- |
| pegaprox/api/plugins.py | 70267151aff083e4b9123b63a4bccda487d7f2b413e9dbb33f86e3caa86f11b2 |
| web/src/tables.js before patch | 5123655778c54c5f3cbcc2dfb63bdebeb2d5fc85492f4f8a35db0af9a6eb8ca7 |

## Reproduce

From the release root use a fresh Python environment and Node 26.

```sh
python3 -m pip install Flask==3.1.3
npm ci --ignore-scripts
python3 -B -m unittest discover -s tests -v
node tests/ui.cjs
python3 build.py
```

For integration checks, set UPSTREAM to an isolated, reviewed checkout of the commit above. These tests execute upstream code. The following changes only that disposable checkout.

```sh
PPH_PROXY="$UPSTREAM/pegaprox/api/plugins.py" python3 -B -m unittest discover -s tests
git -C "$UPSTREAM" apply --check "$PWD/docs/all-guests.patch"
git -C "$UPSTREAM" apply "$PWD/docs/all-guests.patch"
node_modules/.bin/esbuild "$UPSTREAM/web/src/tables.js" --loader:.js=jsx --outfile=dist/tables.test.js
node tests/ui.cjs "$UPSTREAM/web/src/tables.js"
```

## Release gates still open

Verify real systemd accounts, permissions, service hardening and package upgrades on Debian. Exercise the whole app in a signed-in browser with an admin, a restricted user and an expired session. Test one host of each intended platform including unavailable sensors, disk sleep, a failed SSH key, sample timeout, stale collector, two polling intervals, seven-day retention at scale and device reboot. Verify local service-manager policies, available storage and the exact NAS firmware before relying on alarms. Run PowerShell on Windows before promoting that experimental probe. Confirm rollback using a disposable installation. The CI matrix is provided for maintainers and has not run on GitHub.
