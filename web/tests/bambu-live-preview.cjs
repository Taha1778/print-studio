const chooseFilament = require("./choose-filament.cjs");
// Explicit live QA: own existing QA account; fixture only; no checkout or email.
const { chromium } = require("playwright");
const fs = require("node:fs");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const base =
  process.env.SHOP_TEST_ORIGIN || "https://your-host.example.ts.net:8443";
const root = "/home/ubuntu/print-studio-migration-private/";
const copies = Number(process.env.SHOP_QA_COPIES || 1);
(async () => {
  const fixture = root + "live-bambu-painted-fixture.3mf";
  execFileSync(root + "venv/bin/python", [
    __dirname + "/../../tests/bambu_fixtures.py",
    fixture,
    "--painted",
  ]);
  const bytes = fs.readFileSync(fixture);
  const browser = await chromium.launch({
    headless: true,
    args: ["--no-sandbox", "--enable-unsafe-swiftshader"],
  });
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
  });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  let draftId, itemId;
  const headers = { Origin: base };
  async function api(path, method = "GET", data, revision) {
    let response;
    for (let attempt = 0; attempt < 3; attempt++) {
      response = await page.request.fetch(base + "/api/shop/" + path, {
        method,
        data,
        headers: {
          ...headers,
          ...(revision !== undefined ? { "If-Match": String(revision) } : {}),
        },
        timeout: 60000,
      });
      if (method !== "GET" || response.status() !== 503 || attempt === 2) break;
      await page.waitForTimeout(1500);
    }
    const result = await response.json();
    assert(
      response.ok(),
      path + ": " + response.status() + " " + (result.error?.message || ""),
    );
    return result.data;
  }
  try {
    await api(
      "auth/login",
      "POST",
      JSON.parse(fs.readFileSync(root + "website-preview-login.json")),
    );
    let draft = await api("drafts", "POST", {});
    draftId = draft.id;
    draft = await api(
      "drafts/" + draftId + "/items",
      "POST",
      { name: "QA Bambu color regions.3mf", bytes: bytes.length },
      draft.revision,
    );
    itemId = draft.items[0].id;
    const fileUrl = base + `/api/files/${draftId}/${itemId}`;
    const upload = await page.request.put(fileUrl, {
      data: bytes,
      headers: { ...headers, "Content-Type": "application/octet-stream" },
      timeout: 60000,
    });
    assert(upload.ok(), "fixture upload failed");
    for (let i = 0; i < 60; i++) {
      draft = await api("drafts/" + draftId);
      if (draft.items[0].state === "ready") break;
      assert(!draft.items[0].error, draft.items[0].error);
      await page.waitForTimeout(1000);
    }
    assert.equal(draft.items[0].state, "ready");
    assert.equal(draft.items[0].analysis.sourceRegions.length, 4);
    if (copies !== 1) {
      draft = await api(
        `drafts/${draftId}/items/${itemId}`,
        "PATCH",
        { quantity: copies },
        draft.revision,
      );
    }
    const original = await page.request.get(fileUrl + "?download");
    assert.equal(original.status(), 200);
    assert(
      (await original.body()).equals(bytes),
      "original must remain byte-identical",
    );
    const derived = await page.request.get(fileUrl + "?preview=3");
    assert.equal(derived.status(), 200);
    assert(
      !(await derived.body()).equals(bytes),
      "preview must contain decoded regions",
    );
    const anonymous = await browser.newContext();
    for (const suffix of ["?preview=3", "?download"]) {
      const denied = await anonymous.request.get(fileUrl + suffix);
      assert.notEqual(denied.status(), 200, "anonymous access must be refused");
    }
    await anonymous.close();
    await page.goto(base + "/print?draft=" + draftId, {
      waitUntil: "networkidle",
      timeout: 60000,
    });
    await page.getByRole("button", { name: "Choose print options" }).click();
    const names = ["Red", "Blue", "Jade White", "Bambu Green"];
    for (let i = 0; i < 4; i++)
      await chooseFilament(page, "Original filament " + (i + 1), names[i]);
    await page.waitForTimeout(1800);
    draft = await api("drafts/" + draftId);
    assert.equal(Object.keys(draft.items[0].options.colorMap).length, 4);
    assert.equal(await page.locator("canvas").count(), 1);
    assert.equal(errors.length, 0);
    await page.screenshot({
      path: root + "bambu-live-preview.png",
      fullPage: true,
    });
    assert(
      !draft.items[0].options.preset,
      "QA color approval should not need a preset",
    );
    await page.getByRole("button", { name: "Review models" }).click();
    const approval = page.getByRole("button", {
      name: "I approve these colors",
    });
    const { expect } = require("@playwright/test");
    await expect(approval).toBeEnabled({ timeout: 30000 });
    await approval.click();
    await page.getByRole("button", { name: "Colors approved" }).waitFor();
    draft = await api("drafts/" + draftId);
    assert(
      draft.items[0].approval,
      "color approval should persist without a print preset",
    );
    if (process.env.SHOP_QA_ESTIMATE === "1") {
      for (let attempt = 0; attempt < 180; attempt++) {
        draft = await api("drafts/" + draftId);
        const estimate = draft.items[0].estimate;
        assert.notEqual(
          estimate?.state,
          "unavailable",
          "Live A1 slicing failed",
        );
        if (estimate?.state === "ready") break;
        await page.waitForTimeout(5000);
      }
      const estimate = draft.items[0].estimate;
      assert.equal(estimate?.state, "ready");
      assert(estimate.totalMilligrams > 0);
      assert.equal(estimate.filamentUsage.length, 4);
      assert.equal(estimate.quantity, copies);
      const weight = page.getByText(
        new RegExp(` g for ${copies} ${copies === 1 ? "copy" : "copies"}`),
      );
      await weight.waitFor({ timeout: 15000 });
      await page.screenshot({
        path: root + "a1-live-estimate.png",
        fullPage: true,
      });
      await page.setViewportSize({ width: 390, height: 844 });
      await weight.scrollIntoViewIfNeeded();
      assert(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      );
      await page.screenshot({ path: root + "a1-live-estimate-mobile.png" });
      console.log(JSON.stringify({ liveA1Estimate: estimate }));
    }
    console.log(
      JSON.stringify({
        liveUploadProcessing: true,
        regions: 4,
        selectionSaved: true,
        colorApprovalWithoutPreset: true,
        originalByteIdentical: true,
        derivedPreview: true,
        anonymousAccessDenied: true,
        pageErrors: errors,
      }),
    );
  } finally {
    if (draftId && itemId) {
      const draft = await api("drafts/" + draftId);
      await api(
        `drafts/${draftId}/items/${itemId}`,
        "DELETE",
        undefined,
        draft.revision,
      );
    }
    await browser.close();
  }
})().catch((e) => {
  console.error(e.message);
  process.exit(1);
});
