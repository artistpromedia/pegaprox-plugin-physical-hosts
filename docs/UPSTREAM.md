# Proposal for PegaProx maintainers

**Physical Hosts** adds read-only telemetry for physical devices next to the virtualization inventory. The plugin registers a dashboard through the manifest and serves four authenticated handlers. A dedicated sampler runs independently of the PegaProx workers. The installer does not modify the web bundle.

## Separate All Guests proposal

The optional source diff targets PegaProx/project-pegaprox at f90e1e77fd47a059460b840e0351bb487d21cdc4. Apply only in an isolated checkout of that revision. From the checkout run these commands with PATCH set to the absolute path of docs/all-guests.patch.

```sh
git apply --check "$PATCH"
git apply "$PATCH"
```

Build the web UI through the upstream project's normal build workflow. The patch never runs on plugin installation. It adds a physical section at the beginning of page one in both table styles. Search by host name, IP or model. Running includes online devices and Other includes the remaining enabled devices. Cluster, guest type and tag filters hide physical rows. VM counts, pagination, sorting and bulk selection remain VM-only. The disk column shows the first volume. Open the plugin dashboard for other volumes. The diff polls the plugin endpoint every 30 seconds while the view is mounted, including when the plugin is absent, and hides rows on fetch errors. For upstream adoption we recommend gating this call on plugin availability and translating the new labels. A generic row extension point would let other inventory plugins participate without core-specific provider code.

## Review checklist

Review global admin visibility, service-account ownership, inventory schema and the monitoring-only scope. Verify a clean Debian install, restricted SSH, alert changes, PegaProx upgrade, rollback, failed collector and read-only roles in a disposable lab. Keep a private pilot installation separate until migration has been validated. The legacy pilot uses a different schema, timer and UI modification. Never overlay the two versions. Use the offline demo for screenshots with fictional systems.
