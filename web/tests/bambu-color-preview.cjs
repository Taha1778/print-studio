const chooseFilament = require("./choose-filament.cjs");
// Isolated UI contract fixture: every /api/ request is intercepted. No production writes.
const { chromium } = require("playwright");
const fs = require("node:fs");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
(async () => {
  const fixture =
    "/home/ubuntu/print-studio-migration-private/two-color-fixture.3mf";
  const python = "/home/ubuntu/print-studio-migration-private/venv/bin/python";
  execFileSync(python, [
    __dirname + "/../../tests/bambu_fixtures.py",
    fixture,
    "--painted",
  ]);
  const analysis = JSON.parse(
    execFileSync(
      python,
      [
        "-c",
        `import sys,json;sys.path.insert(0,${JSON.stringify(require("node:path").resolve(__dirname, "../../studio"))});from shop_worker import inspect_model;print(json.dumps(inspect_model(${JSON.stringify(fixture)},'3mf')))`,
      ],
      { encoding: "utf8" },
    ),
  );
  const browser = await chromium.launch({
    headless: true,
    args: ["--no-sandbox", "--enable-unsafe-swiftshader"],
  });
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
  });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const draft = {
    id: "fixture",
    state: "active",
    revision: 1,
    created: 1800000000,
    expires: 1900000000,
    items: [
      {
        id: "color-model",
        name: "two-color.3mf",
        format: "3mf",
        bytes: fs.statSync(fixture).size,
        state: "ready",
        quantity: 2,
        sha256: "a".repeat(64),
        options: {},
        analysis,
        approval: null,
        estimate: { state: "choose_options" },
      },
    ],
  };
  let approvals = 0;
  let requests = 0;
  let estimateReady = false;
  const materials = [
    {
      id: "green",
      sku: "TEST-C",
      color: "Green",
      material: "PLA",
      hex: "#00ae42",
    },
    {
      id: "gold",
      sku: "TEST-D",
      color: "Gold",
      material: "PLA",
      hex: "#e4bd68",
    },
    {
      id: "apricot",
      sku: "TEST-A",
      color: "Apricot",
      material: "PLA",
      hex: "#ffab7d",
    },
    {
      id: "blue",
      sku: "TEST-B",
      color: "Studio blue",
      material: "PLA",
      hex: "#2449d8",
    },
  ];
  await page.route("**/api/**", async (route) => {
    requests++;
    const request = route.request();
    const path = new URL(request.url()).pathname;
    let data;
    if (path === "/api/files/fixture/color-model")
      return route.fulfill({
        body: fs.readFileSync(
          new URL(request.url()).searchParams.has("preview")
            ? fixture.replace(/\.3mf$/, ".preview.3mf")
            : fixture,
        ),
        contentType: "application/octet-stream",
      });
    if (path === "/api/shop/session")
      data = {
        id: "fixture-account",
        name: "Fixture Person",
        email: "fixture@example.test",
        method: "password",
      };
    else if (path === "/api/shop/capabilities")
      data = {
        google: false,
        email: false,
        pricing: false,
        cod: false,
        support: {},
      };
    else if (path === "/api/shop/materials")
      data = { materials, presets: [{ id: "standard", name: "Standard" }] };
    else if (path === "/api/shop/drafts") data = [];
    else if (path === "/api/shop/drafts/fixture") {
      if (estimateReady)
        draft.items[0].estimate = {
          state: "ready",
          totalMilligrams: 123400,
          preset: "Standard",
        };
      data = draft;
    } else if (
      path === "/api/shop/drafts/fixture/items/color-model" &&
      request.method() === "PATCH"
    ) {
      const body = request.postDataJSON();
      draft.items[0] = { ...draft.items[0], ...body, approval: null };
      draft.items[0].estimate = {
        state:
          Object.keys(draft.items[0].options.colorMap || {}).length === 4
            ? "pending"
            : "choose_options",
      };
      draft.revision++;
      data = draft;
    } else if (path === "/api/shop/drafts/fixture/items/color-model/approval") {
      approvals++;
      assert.equal(Object.keys(draft.items[0].options.colorMap).length, 4);
      draft.items[0].approval = {
        configHash: request.postDataJSON().configHash,
      };
      draft.revision++;
      data = draft;
    } else throw new Error("Unexpected fixture API request: " + path);
    return route.fulfill({ json: { data } });
  });
  await page.goto(
    (process.env.SHOP_TEST_BASE_URL || "http://localhost:3100") +
      "/print?draft=fixture",
    {
      waitUntil: "networkidle",
    },
  );
  await page.getByRole("button", { name: "Choose print options" }).click();
  await chooseFilament(page, "Original filament 1", "Apricot");
  await page.getByRole("button", { name: "Review models" }).click();
  await page.waitForTimeout(2500);
  assert(
    await page
      .getByRole("button", { name: "I approve these colors" })
      .isDisabled(),
  );
  await page.getByRole("button", { name: "Options", exact: true }).click();
  await chooseFilament(page, "Original filament 2", "Studio blue");
  await chooseFilament(page, "Original filament 3", "Green");
  await chooseFilament(page, "Original filament 4", "Gold");
  await page.getByRole("button", { name: "Review models" }).click();
  const approve = page.getByRole("button", { name: "I approve these colors" });
  await approve.waitFor();
  await page.waitForFunction(
    () =>
      !Array.from(document.querySelectorAll("button")).find((b) =>
        b.textContent.includes("I approve these colors"),
      )?.disabled,
  );
  await page.screenshot({
    path: "/home/ubuntu/print-studio-migration-private/bambu-painted-desktop.png",
    fullPage: true,
  });
  await approve.click();
  await page.getByRole("button", { name: "Colors approved" }).waitFor();
  await page.getByText("Calculating filament use…").waitFor();
  estimateReady = true;
  const weight = page.getByText("123.4 g for 2 copies");
  await weight.waitFor({ timeout: 15000 });
  await page.getByText(/Bambu A1 · Standard/).waitFor();
  await page.screenshot({
    path: "/home/ubuntu/print-studio-migration-private/a1-estimate-fixture-desktop.png",
    fullPage: true,
  });
  assert.equal(approvals, 1);
  assert.equal(await page.locator("canvas").count(), 1);
  assert.equal(errors.length, 0);
  await page.setViewportSize({ width: 390, height: 844 });
  await weight.scrollIntoViewIfNeeded();
  await page.screenshot({
    path: "/home/ubuntu/print-studio-migration-private/a1-estimate-fixture-mobile.png",
  });
  await page.screenshot({
    path: "/home/ubuntu/print-studio-migration-private/bambu-painted-mobile.png",
    fullPage: true,
  });
  assert.equal(
    await page.evaluate(
      () => document.documentElement.scrollWidth > innerWidth,
    ),
    false,
  );
  console.log(
    JSON.stringify({
      bambuPaintedPreview: "passed",
      detectedRegions: analysis.sourceRegions.length,
      subdividedTriangles: analysis.triangles,
      partialMappingBlocked: true,
      estimatePollingAndQuantity: true,
      approvalCount: approvals,
      actual3mfCanvas: true,
      requests,
      pageErrors: errors,
    }),
  );
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
