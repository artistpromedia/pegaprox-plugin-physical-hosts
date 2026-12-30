const { JSDOM } = require("jsdom"),
  fs = require("node:fs"),
  assert = require("node:assert/strict");
const host = {
  id: "demo",
  name: "<img src=x>",
  address: "192.0.2.10",
  model: "Lab",
  enabled: true,
  maintenance: false,
  limits: { cpu: 90, temp: 80, free: 15, memory: 90 },
  state: "Online",
  at: 1800000000,
  alerts: [],
  ram: 2000,
  available: 1000,
  memory: 50,
  cpu: 23,
  cores: 4,
  load: 1,
  temp: 44,
  uptime: 180,
  free: 40,
  volumes: [{ path: "/data", size: 100, free: 40 }],
  health: { md0: "ok" },
  services: { web: "active" },
};
const wait = () => new Promise((r) => setImmediate(r));
async function dashboard() {
  const dom = new JSDOM(
    fs.readFileSync("physical_hosts/dashboard.html", "utf8"),
    {
      runScripts: "outside-only",
      url: "https://example.invalid/api/plugins/physical_hosts/api/ui?cluster=abc",
    },
  );
  const w = dom.window,
    doc = w.document,
    $ = (s) => doc.querySelector(s);
  let saved,
    fail = false;
  try {
    w.AbortSignal = AbortSignal;
    w.HTMLDialogElement.prototype.showModal = function () {
      this.open = true;
    };
    w.HTMLDialogElement.prototype.close = function () {
      this.open = false;
    };
    w.HTMLCanvasElement.prototype.getContext = () => ({
      beginPath() {},
      lineTo() {},
      moveTo() {},
      stroke() {},
      fillRect() {},
    });
    w.fetch = async (url, opts) => {
      const route = url.pathname.split("/").pop();
      if (fail) return { ok: false, status: 403 };
      assert.equal(url.origin, "https://example.invalid");
      assert.equal(url.pathname, "/api/plugins/physical_hosts/api/" + route);
      if (route === "configure") {
        assert.equal(opts.headers["X-Physical-Hosts"], "1");
        saved = JSON.parse(opts.body);
      }
      return {
        ok: true,
        json: async () =>
          route === "history"
            ? { points: [host] }
            : {
                hosts: [
                  host,
                  { ...host, id: "next", name: "New", enabled: false },
                ],
                now: host.at,
              },
      };
    };
    w.eval($("script").textContent);
    await wait();
    assert.equal($("img"), null);
    assert.match($("main").textContent, /img src=x/);
    $("#filter").value = "Alerts";
    $("#filter").onchange();
    assert.match($("main").textContent, /No matching/);
    $("#filter").value = "All hosts";
    $("#filter").onchange();
    $(".link").click();
    await wait();
    assert.equal(doc.querySelectorAll("canvas").length, 4);
    assert.match($("main").textContent, /md0/);
    $("#enroll").click();
    assert.ok($("dialog").open);
    assert.equal($("#target").value, "next");
    $("#maintenance").checked = true;
    $("form").requestSubmit();
    await wait();
    assert.equal(saved.id, "next");
    assert.equal(saved.settings.maintenance, true);
    fail = true;
    $("#refresh").click();
    await wait();
    assert.equal($("main").textContent, "");
    assert.match($("#error").textContent, /403/);
    console.log(
      "PASS dashboard, enrollment, alert filter, history, escaping and permission loss",
    );
  } finally {
    w.close();
  }
}
async function tables(path) {
  const dom = new JSDOM('<div id="root"></div>', {
    url: "https://example.invalid/",
  });
  global.window = dom.window;
  global.document = window.document;
  const React = require("react"),
    { createRoot } = require("react-dom/client"),
    { transformSync } = require("esbuild");
  global.IS_REACT_ACT_ENVIRONMENT = true;
  const source = fs.readFileSync(path, "utf8");
  const section = source.slice(source.indexOf("const ALL_GUESTS_SIZES"));
  const code = transformSync(section, { loader: "jsx" }).code;
  for (const corporate of [true, false])
    for (const mixed of [true, false]) {
      const mock = {
        localStorage: window.localStorage,
        React,
        ...React,
        API_URL: "/api",
        useTranslation: () => ({ t: (x) => x, language: "en" }),
        useAuth: () => ({ haReadOnly: false }),
        useLayout: () => ({ isCorporate: corporate }),
        Icons: new Proxy({}, { get: () => () => null }),
        SearchSyntaxHelp: () => null,
        fillText: (x) => x,
        formatBytes: String,
      };
      const View = new Function(
        ...Object.keys(mock),
        code + ";return AllGuestsView",
      )(...Object.values(mock));
      const root = createRoot(document.getElementById("root"));
      try {
        const authFetch = async (path) => ({
          ok: true,
          json: async () =>
            path.includes("physical_hosts")
              ? { hosts: [host] }
              : {
                  guests: mixed
                    ? [
                        {
                          vmid: 100,
                          cluster_id: "lab",
                          type: "qemu",
                          status: "running",
                          name: "Mock VM",
                          permissions: {},
                        },
                      ]
                    : [],
                  total: Number(mixed),
                  count: Number(mixed),
                  clusters: [],
                },
        });
        await React.act(async () => {
          root.render(React.createElement(View, { authFetch, clusters: [] }));
          await wait();
        });
        const row = document.querySelector("[data-physical-host]");
        assert.ok(row);
        assert.equal(
          document.querySelectorAll("[data-all-guests-row]").length,
          Number(mixed),
        );
        assert.equal(row.cells.length, 12);
        assert.equal(row.querySelector("input"), null);
        assert.equal(document.querySelector("[data-all-guests-empty]"), null);
        console.log(
          "PASS All Guests " +
            (mixed ? "mixed " : "physical only ") +
            (corporate ? "Corporate" : "Modern"),
        );
      } finally {
        await React.act(async () => root.unmount());
      }
    }
  dom.window.close();
}
dashboard()
  .then(() => process.argv[2] && tables(process.argv[2]))
  .catch((e) => {
    console.error(e);
    process.exitCode = 1;
  });
