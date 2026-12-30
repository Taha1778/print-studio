const chooseFilament = require("./choose-filament.cjs");
// Isolated UI contract fixture: every /api/ request is intercepted. No production writes.
const { chromium } = require("playwright");
const fs = require("node:fs");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
(async () => {
  const fixture =
    "/home/ubuntu/print-studio-migration-private/two-color-fixture.3mf";
  execFileSync("python3", [__dirname + "/make-color-fixture.py", fixture]);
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
        quantity: 1,
        sha256: "a".repeat(64),
        options: {},
        analysis: {
          sourceColors: ["#0000ff", "#ff0000"],
          boundsMm: [20, 20, 20],
          triangles: 12,
        },
        approval: null,
      },
    ],
  };
  let approvals = 0;
  let requests = 0;
  const materials = [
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
        body: fs.readFileSync(fixture),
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
    else if (path === "/api/shop/drafts/fixture") data = draft;
    else if (
      path === "/api/shop/drafts/fixture/items/color-model" &&
      request.method() === "PATCH"
    ) {
      const body = request.postDataJSON();
      draft.items[0] = { ...draft.items[0], ...body, approval: null };
      draft.revision++;
      data = draft;
    } else if (path === "/api/shop/drafts/fixture/items/color-model/approval") {
      approvals++;
      assert.equal(Object.keys(draft.items[0].options.colorMap).length, 2);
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
  await page.getByRole("combobox").first().selectOption("standard");
  await chooseFilament(page, "Original color 1", "Apricot");
  await page.getByRole("button", { name: "Review models" }).click();
  await page.waitForTimeout(2500);
  assert(
    await page
      .getByRole("button", { name: "I approve these colors" })
      .isDisabled(),
  );
  await page.getByRole("button", { name: "Options", exact: true }).click();
  await chooseFilament(page, "Original color 2", "Studio blue");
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
    path: "/home/ubuntu/print-studio-migration-private/color-review-desktop.png",
    fullPage: true,
  });
  await approve.click();
  await page.getByRole("button", { name: "Colors approved" }).waitFor();
  assert.equal(approvals, 1);
  assert.equal(await page.locator("canvas").count(), 1);
  assert.equal(errors.length, 0);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({
    path: "/home/ubuntu/print-studio-migration-private/color-review-mobile.png",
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
      isolatedColorPreview: "passed",
      partialMappingBlocked: true,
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
