// Isolated UI contract fixture: every /api/ request is intercepted. No production writes.
const { chromium } = require("playwright");
const fs = require("node:fs");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
(async () => {
  const fixture =
    "/home/ubuntu/print-studio-migration-private/vertex-color-fixture.stl";
  
  execFileSync("/home/ubuntu/print-studio-migration-private/venv/bin/python", ["-c", `
import trimesh,struct
from pathlib import Path
data=bytearray(trimesh.creation.box().export(file_type='stl'))
data[:80]=b'COLOR='+bytes([128,128,128,255])+bytes(70)
for offset in range(132,len(data),50): struct.pack_into('<H',data,offset,0x8000)
Path(${JSON.stringify(fixture)}).write_bytes(data)
`]);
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
        format: "stl",
        bytes: fs.statSync(fixture).size,
        state: "ready",
        quantity: 1,
        sha256: "a".repeat(64),
        options: {},
        analysis: {
          sourceColors: [],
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

  await page.goto((process.env.SHOP_TEST_BASE_URL || "http://localhost:3100") + "/print?draft=fixture", {waitUntil:"networkidle"});
  await page.getByRole("button",{name:"Choose print options"}).click();
  await page.waitForTimeout(1500);
  await page.getByRole("button",{name:/Apricot PLA/}).click();
  await page.waitForTimeout(1500);
  await page.locator("canvas").screenshot({path:"/home/ubuntu/print-studio-migration-private/model-apricot.png"});
  await page.getByRole("button",{name:/Studio blue PLA/}).click();
  await page.waitForTimeout(1500);
  await page.locator("canvas").screenshot({path:"/home/ubuntu/print-studio-migration-private/model-blue.png"});
  execFileSync("python3", ["-c", `
from PIL import Image
for name in ['apricot','blue']:
 im=Image.open('/home/ubuntu/print-studio-migration-private/model-'+name+'.png').convert('RGB')
 pixels=list(im.getdata())
 colored=sum((r-b>30 if name=='apricot' else b-r>30) for r,g,b in pixels)
 assert colored>100, (name,colored)
`]);
  assert.equal(errors.length,0);
  console.log(JSON.stringify({embeddedStlColorPreview:"passed",options:draft.items[0].options,errors}));
  await browser.close();
})().catch(e=>{console.error(e);process.exit(1)});
