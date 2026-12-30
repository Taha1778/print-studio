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
    hasTouch: true,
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
        analysis,
        approval: null,
      },
    ],
  };
  let approvals = 0;
  let requests = 0;
  const materials = JSON.parse(
    fs.readFileSync(__dirname + "/../../docs/bambu-pla-basic-test-colors.json"),
  );
  let rejectNext = false;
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
    else if (path === "/api/shop/drafts/fixture") data = draft;
    else if (
      path === "/api/shop/drafts/fixture/items/color-model" &&
      request.method() === "PATCH"
    ) {
      const body = request.postDataJSON();
      await new Promise((resolve) => setTimeout(resolve, 500));
      if (rejectNext) {
        rejectNext = false;
        return route.fulfill({
          status: 422,
          json: {
            error: {
              message: "That color is no longer available. Choose another.",
            },
          },
        });
      }
      draft.items[0] = { ...draft.items[0], ...body, approval: null };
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

  const { expect } = require("@playwright/test");
  await page.goto(
    (process.env.SHOP_TEST_BASE_URL || "http://localhost:3100") +
      "/print?draft=fixture",
    { waitUntil: "networkidle" },
  );
  await page.getByRole("button", { name: "Choose print options" }).click();
  await page.locator("canvas").waitFor();
  await page.waitForTimeout(600);
  const first = page.getByRole("combobox", { name: /Original filament 1/ });
  await first.click();
  assert.equal(await page.getByRole("listbox").getByRole("option").count(), 30);
  assert.equal(
    await page.locator('[role="option"] .filament-chip').count(),
    30,
  );
  await page.screenshot({
    path: "/home/ubuntu/print-studio-migration-private/filament-menu-desktop.png",
    fullPage: false,
    animations: "disabled",
  });
  await page
    .getByRole("listbox")
    .getByRole("option")
    .filter({ has: page.getByText("Red", { exact: true }) })
    .click();
  await expect(first).toContainText("Red");
  await expect(first).toHaveAttribute("aria-busy", "true");
  await expect(first).toHaveAttribute("aria-busy", "false");
  assert.equal(
    draft.items[0].options.colorMap["bambu-slot-1"],
    "test-bambu-pla-basic-red",
  );
  await chooseFilament(page, "Original filament 1", "Cobalt Blue");
  const second = page.getByRole("combobox", { name: /Original filament 2/ });
  await second.focus();
  await second.press("ArrowDown");
  await page.getByRole("listbox").getByRole("option").first().press("End");
  await expect(
    page.getByRole("listbox").getByRole("option").last(),
  ).toBeFocused();
  await page.getByRole("listbox").getByRole("option").last().press("Home");
  await page
    .getByRole("listbox")
    .getByRole("option")
    .first()
    .press("ArrowDown");
  await page.getByRole("listbox").getByRole("option").nth(1).press("Enter");
  await expect(second).toContainText("Magenta");
  await expect(second).toHaveAttribute("aria-busy", "false");
  await expect(second).toBeFocused();
  await first.click();
  await page.getByRole("searchbox").fill("no-color-matches");
  await page
    .getByRole("status")
    .getByText(/No colors match/)
    .waitFor();
  assert.equal(await page.getByRole("listbox").getByRole("option").count(), 0);
  await page.getByRole("searchbox").press("Escape");
  await expect(first).toBeFocused();
  await first.click();
  await page
    .getByRole("heading", { name: "The details make it yours." })
    .click();
  await expect(first).toHaveAttribute("aria-expanded", "false");
  rejectNext = true;
  await first.click();
  await page.getByRole("searchbox").fill("Red");
  await page
    .getByRole("listbox")
    .getByRole("option")
    .filter({ has: page.getByText("Red", { exact: true }) })
    .click();
  await expect(first).toContainText("Red");
  await page
    .getByText("That color is no longer available. Choose another.")
    .waitFor();
  await expect(first).toContainText("Cobalt Blue");
  assert.equal(
    draft.items[0].options.colorMap["bambu-slot-1"],
    "test-bambu-pla-basic-cobalt-blue",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  const third = page.getByRole("combobox", { name: /Original filament 3/ });
  await third.tap();
  const menu = await page.locator(".filament-menu").boundingBox();
  assert(
    menu.x >= 0 && menu.x + menu.width <= 390.5,
    "mobile menu must fit horizontally",
  );
  assert(
    menu.y >= 0 && menu.y + menu.height <= 844.5,
    "mobile menu must fit vertically",
  );
  await page.screenshot({
    path: "/home/ubuntu/print-studio-migration-private/filament-menu-mobile.png",
    fullPage: false,
    animations: "disabled",
  });
  await page.getByRole("searchbox").fill("Bambu Green");
  await page
    .getByRole("listbox")
    .getByRole("option")
    .filter({ has: page.getByText("Bambu Green", { exact: true }) })
    .tap();
  await expect(third).toContainText("Bambu Green");
  await expect(third).toHaveAttribute("aria-busy", "false");
  assert.equal(
    draft.items[0].options.colorMap["bambu-slot-3"],
    "test-bambu-pla-basic-bambu-green",
  );
  assert.equal(errors.length, 0);
  assert.equal(
    await page.evaluate(
      () => document.documentElement.scrollWidth > innerWidth,
    ),
    false,
  );
  console.log(
    JSON.stringify({
      filamentDropdown: "passed",
      swatches: 30,
      mouseSelection: true,
      keyboardSelection: true,
      touchSelection: true,
      search: true,
      escapeAndOutsideClose: true,
      rejectedSaveRestoresPreviousColor: true,
      mobileMenuFits: true,
      pageErrors: errors,
    }),
  );
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
