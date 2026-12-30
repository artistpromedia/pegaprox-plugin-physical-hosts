// In-memory synthetic data for the offline demonstration only.
const GiB = 2 ** 30;
const demoHosts = [
  ["Studio workstation", "Apple silicon", "macOS", 43, 61, 35, null],
  ["Storage array", "NAS", "Linux", 14, 37, 9, 45],
  ["Edge controller", "Arm SBC", "Linux", 26, 49, 71, 53],
  ["Build machine", "Mini PC", "Linux", 72, 84, 49, 68],
  ["Spare", "Mini PC", "Windows", 23, 42, 57, null],
].map(([name, model, os, cpu, memory, free, temp], i) => ({
  id: "example-" + i,
  name,
  model,
  os,
  enabled: i !== 4,
  maintenance: false,
  address: "192.0.2." + (i + 10),
  cores: 8,
  ram: 16 * GiB,
  available: 16 * GiB * (1 - memory / 100),
  cpu,
  load: cpu / 20,
  memory,
  free,
  temp,
  uptime: 230700 + i * 9000,
  rxRate: 4e6,
  txRate: 2e6,
  updates: null,
  services: { metrics: "active" },
  health: i === 1 ? { md0: "ok", "SMART /dev/sda": "ok" } : {},
  volumes: [
    { path: "/", size: 500 * GiB, free: (i === 1 ? 65 : free) * 5 * GiB },
    ...(i === 1 ? [{ path: "/array", size: 8000 * GiB, free: 720 * GiB }] : []),
  ],
  state: i === 2 ? "Stale" : "Online",
  limits: { cpu: 90, memory: 90, temp: 80, free: 15 },
  at: Math.floor(Date.now() / 1000) - (i === 2 ? 340 : 14),
  alerts: [],
}));
async function api(route, body) {
  if (body) {
    Object.assign(
      demoHosts.find((h) => h.id === body.id),
      body.settings,
    );
    return { saved: true };
  }
  if (route.startsWith("history")) {
    const params = new URLSearchParams(route.split("?")[1]),
      x = demoHosts.find((h) => h.id === params.get("id"));
    return {
      points: Array.from({ length: 120 }, (_, i) => {
        const p = { at: x.at - (119 - i) * Number(params.get("hours")) * 30 };
        for (const k of ["cpu", "memory", "free", "temp", "rxRate", "txRate"])
          p[k] =
            x[k] == null
              ? null
              : x[k] * (1 + Math.sin(i / 7) * 0.09 + Math.sin(i / 3) * 0.04);
        return p;
      }),
    };
  }
  for (const x of demoHosts) {
    x.alerts = [];
    if (x.maintenance || !x.enabled) continue;
    if (x.state !== "Online") {
      x.alerts.push(x.state);
      continue;
    }
    for (const k of ["cpu", "memory", "temp"])
      if (x[k] >= x.limits[k]) x.alerts.push(k.toUpperCase() + " high");
    if (x.free < x.limits.free)
      x.alerts.push("Low space on " + x.volumes.at(-1).path);
  }
  return { hosts: demoHosts, now: Math.floor(Date.now() / 1000) };
}
