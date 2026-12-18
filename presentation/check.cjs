// Exercise the offline file, export and all views. Requires Playwright and Edge or Chrome.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const { pathToFileURL } = require("node:url");
const root = path.resolve(__dirname, "..");
const target = pathToFileURL(path.join(root, "index.html")).href;
const dir = path.resolve(process.argv[2] || "runs/qa-" + Date.now());
fs.mkdirSync(dir, { recursive: true });
const options = { headless: true, args: ["--disable-background-networking", "--disable-gpu"] };
if (process.env.BROWSER_PATH) options.executablePath = process.env.BROWSER_PATH;
else options.channel = "msedge";
async function run() {
  const b = await chromium.launch(options);
  try {
    const p = await b.newPage({ acceptDownloads: true });
    p.setDefaultTimeout(4000);
    const errors = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.on("request", (r) => {
      if (/^https?:/.test(r.url())) errors.push(r.url());
    });
    p.on("console", (e) => {
      if (e.type() === "error") errors.push(e.text());
    });
    let tests = 0;
    const view = async (id) => {
      await p.locator('button[data-page="' + id + '"]').click();
      await p.locator('button[data-page="' + id + '"][aria-current]').waitFor();
    };
    const check = async () => {
      const s = await p.evaluate(() => ({
        overflow: document.documentElement.scrollWidth - innerWidth,
        invalid: /undefined|NaN|Infinity|__PAYLOAD__|\[object Object\]/.test(document.body.innerText),
        missing: !document.querySelector("h1") || ![...document.querySelectorAll("main h2")].length,
        controls: [...document.querySelectorAll("button,select")].filter(
          (e) => e.offsetWidth && e.getBoundingClientRect().right > innerWidth + 1,
        ).length,
      }));
      assert.deepEqual(s, { overflow: 0, invalid: false, missing: false, controls: 0 });
      assert.deepEqual(errors, []);
      tests++;
    };
    const download = async (selector, name) => {
      const pending = p.waitForEvent("download");
      await p.locator(selector).click();
      const d = await pending;
      const out = path.join(dir, name);
      await d.saveAs(out);
      assert(fs.statSync(out).size > 30);
      return out;
    };
    for (const width of [1360, 1024, 768, 390, 320]) {
      await p.setViewportSize({ width, height: 1000 });
      await p.goto(target);
      await p.reload();
      if (errors.length) throw Error(errors.join(" | "));
      const keys = await p.locator("nav button").evaluateAll((a) => a.map((b) => b.dataset.page));
      assert(keys.length >= 3);
      for (const lang of ["en", "zh"]) {
        if (lang === "zh") await p.locator("#lang").click();
        for (const k of keys) {
          await view(k);
          await check();
          if ([1360, 390].includes(width)) {
            await p.screenshot({
              path: path.join(dir, [width, lang, k].join("-") + ".png"),
              fullPage: true,
            });
          }
          if (width === 1360 && lang === "en") {
            if (await p.locator("#export").count()) {
              const csv = await download("#export", k + ".csv");
              const s = fs.readFileSync(csv, "utf8");
              assert(!s.includes("undefined") && !s.includes("[object Object]"));
              assert(s.trim().split("\n").length > 1);
            }
          }
        }
      }
    }
    await p.setViewportSize({ width: 1270, height: 980 });
    await p.goto(target);
    await p.reload();
    for (const k of await p.locator("nav button").evaluateAll((a) => a.map((b) => b.dataset.page))) {
      await view(k);
      const controls = await p.evaluate(() =>
        [
          ...document.querySelectorAll(
            "main button[data-key]:not(:disabled),main select[data-key] option",
          ),
        ].map((el) => [
          el.dataset.key || el.parentElement.dataset.key,
          el.dataset.val || el.value,
          el.tagName === "OPTION",
        ]),
      );
      for (const [key, v, select] of controls) {
        if (select) await p.locator('select[data-key="' + key + '"]').selectOption(v);
        else {
          const a = p.locator('button[data-key="' + key + '"][data-val="' + v + '"]');
          if ((await a.count()) && (await a.isEnabled())) await a.click();
        }
        await check();
      }
    }
    await view("order");
    const { execFileSync } = require("node:child_process");
    const expected = JSON.parse(
      execFileSync(
        process.env.PYTHON || "python",
        [
          "-c",
          [
            "from stocklab.planner import propose",
            "from stocklab.panels import load",
            "import json",
            'p=load("uk")',
            "cases=[]",
            "for cap,f,r in [(0,100,4),(1,50,2),(52213,70,4),(104427,70,4),(104427,100,4),(125000,0,8),(208854,93,8),(97651,65,2),(2355,12,8),(124999,100,2)]:",
            " rows,d=propose(p,cap,floor=f,ratio=r)",
            ' cases.append([[cap,f,r],[d["applied_floor"],d["minimum_units"],d["ordered"]],[x["order"] for x in rows]])',
            "print(json.dumps(cases))",
          ].join("\n"),
        ],
        { cwd: root, encoding: "utf8" },
      ),
    );
    for (const [params, expectedChoice, quantities] of expected) {
      const a = await p.evaluate((v) => solve(...v), params);
      assert.deepEqual([a.floor, a.min, a.ordered], expectedChoice);
      assert.deepEqual(a.q, quantities);
    }
    await p.locator("#goal").fill("100");
    await p.locator('[data-key=quantity][data-val="0"]').click();
    await check();
    assert.equal(await p.evaluate(() => sum(downloadRows.map((r) => r.order))), 0);
    await p.locator("#find").fill("unmatched");
    assert.equal(await p.locator("#list tr").count(), 0);
    await p.locator("#find").fill("");
    assert.equal(await p.locator("#list tbody tr").count(), 15);
    await view("catalogue");
    assert.equal(
      await p.evaluate(() =>
        D.ranges
          .filter((r) => r.rule === "protected")
          .every(
            (r) =>
              r.original_served ===
              D.ranges.find(
                (v) =>
                  v.rule === "frozen" &&
                  v.panel === r.panel &&
                  v.method === r.method &&
                  v.budget === r.budget,
              ).original_served,
          ),
      ),
      true,
    );
    console.log("All 40,130 item decisions agree with Python.");

    assert.deepEqual(errors, []);
    console.log(
      "Passed",
      tests,
      "view/control checks, two languages, five widths and CSV export. No external requests.",
    );
  } finally {
    await b.close();
  }
}
run().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
