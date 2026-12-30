const baseUrl = process.env.SHOP_TEST_ORIGIN || "http://localhost:3100";
const { chromium } = require("playwright");
const fs = require("node:fs");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({
    headless: true,
    args: ["--no-sandbox", "--enable-unsafe-swiftshader"],
  });
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
  });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const login = JSON.parse(
    fs.readFileSync(
      "/home/ubuntu/print-studio-migration-private/website-preview-login.json",
      "utf8",
    ),
  );
  await page.goto(baseUrl + "/login", { waitUntil: "networkidle" });
  await page.getByLabel("Email address").fill(login.email);
  await page.getByLabel("Password", { exact: true }).fill(login.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page
    .getByRole("heading", { name: /Your ideas/ })
    .waitFor({ timeout: 30000 });
  if (baseUrl.startsWith("https://")) {
    const session = (await page.context().cookies()).find(cookie => cookie.name === "__Host-ps-session");
    assert(session && session.secure && session.httpOnly && session.path === "/", "HTTPS must use the protected session cookie");
  }
  await page.waitForTimeout(8000);
  await page.screenshot({
    path: "/home/ubuntu/print-studio-migration-private/home-desktop.png",
    fullPage: true,
  });
  assert.equal(await page.locator("canvas").count(), 1);
  const scene = await page.locator("canvas").boundingBox();
  let grabbed = false;
  for (
    let y = scene.y + scene.height * 0.35;
    y < scene.y + scene.height * 0.8 && !grabbed;
    y += 24
  ) {
    for (
      let x = scene.x + 20;
      x < scene.x + scene.width - 20 && !grabbed;
      x += 24
    ) {
      await page.mouse.move(x, y);
      if (await page.evaluate(() => document.body.style.cursor === "grab")) {
        await page.mouse.down();
        // Physics can move an edge under the pointer between hover and down.
        // Keep looking until an actual object has captured the pointer.
        if ((await page.evaluate(() => document.body.style.cursor)) !== "grabbing") {
          await page.mouse.up();
          continue;
        }
        await page.mouse.move(scene.x + scene.width + 400, scene.y - 200, {
          steps: 8,
        });
        await page.mouse.up();
        grabbed = true;
      }
    }
  }
  assert(grabbed, "An example object must be ready to grab");
  assert.notEqual(
    await page.evaluate(() => document.body.style.cursor),
    "grabbing",
  );
  await page
    .getByRole("link", { name: "Upload your model", exact: true })
    .click();
  await page.getByRole("heading", { name: "Let’s make something." }).waitFor();
  await page.waitForURL(/draft=/);
  await page
    .locator("input[type=file]")
    .setInputFiles("/home/ubuntu/print-studio-migration-private/test-cube.stl");
  await page
    .getByText("Ready for options", { exact: false })
    .waitFor({ timeout: 45000 });
  await page.screenshot({
    path: "/home/ubuntu/print-studio-migration-private/upload-desktop.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Choose print options" }).click();
  await page.getByText("Available filaments will appear here.").waitFor();
  await page.waitForTimeout(2500);
  await page.screenshot({
    path: "/home/ubuntu/print-studio-migration-private/options-desktop.png",
    fullPage: true,
  });
  const originalUrl = await page
    .getByRole("link", { name: "Download original model" })
    .getAttribute("href");
  const original = await page.request.get(
    baseUrl + originalUrl,
  );
  assert.equal(original.status(), 200);
  assert(
    (await original.body()).equals(
      fs.readFileSync(
        "/home/ubuntu/print-studio-migration-private/test-cube.stl",
      ),
    ),
  );
  const anonymous = await browser.newContext();
  const denied = await anonymous.request.get(
    baseUrl + originalUrl,
  );
  assert.equal(denied.status(), 401);
  await anonymous.close();
  await page.getByRole("button", { name: "One more copy" }).click();
  await page.waitForTimeout(500);
  await page.getByRole("button", { name: "Review models" }).click();
  await page
    .getByRole("heading", { name: "A final look. Your way." })
    .waitFor();
  assert(
    await page
      .getByRole("button", { name: "I approve these colors" })
      .isDisabled(),
  );
  assert(
    await page
      .getByRole("button", { name: "Continue to checkout" })
      .isDisabled(),
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(baseUrl + "/", { waitUntil: "networkidle" });
  await page.waitForTimeout(4000);
  await page.screenshot({
    path: "/home/ubuntu/print-studio-migration-private/home-mobile.png",
    fullPage: true,
  });
  assert.equal(
    await page.evaluate(
      () => document.documentElement.scrollWidth > innerWidth,
    ),
    false,
  );
  await page.goto(baseUrl + "/orders", { waitUntil: "networkidle" });
  await page
    .getByRole("heading", { name: "Your first print is waiting." })
    .waitFor();
  await page.screenshot({
    path: "/home/ubuntu/print-studio-migration-private/orders-mobile.png",
    fullPage: true,
  });
  console.log(
    JSON.stringify({
      journey: "passed",
      authentication: "passed",
      grabAndThrow: "passed",
      actualUpload: "passed",
      processing: "passed",
      originalDownload: "byte-identical",
      anonymousDownload: "denied",
      unavailableFilamentApprovalGate: "passed",
      mobileOverflow: false,
      pageErrors: errors,
    }),
  );
  await browser.close();
  assert.equal(errors.length, 0);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
