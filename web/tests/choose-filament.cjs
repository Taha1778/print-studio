const { expect } = require("@playwright/test");
module.exports = async function chooseFilament(page, region, color) {
  const field = page.getByRole("combobox", { name: new RegExp(region) });
  await field.click();
  await page
    .getByRole("searchbox", {
      name: "Search colors for " + region,
      exact: true,
    })
    .fill(color);
  await page
    .getByRole("listbox")
    .getByRole("option")
    .filter({ has: page.getByText(color, { exact: true }) })
    .click();
  await expect(field).toContainText(color);
  await expect(field).toHaveAttribute("aria-busy", "false", { timeout: 30000 });
  await expect(field).toBeEnabled();
};
