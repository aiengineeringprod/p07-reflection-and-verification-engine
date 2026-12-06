import { expect, test } from "@playwright/test";
import { fileURLToPath } from "node:url";
import path from "node:path";

// Captures the screenshots linked from README.md into docs/screenshots/.
const apiKey = process.env.P07_API_KEY ?? "";
const outDir = process.env.P07_SCREENSHOT_DIR ||
  path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "docs", "screenshots");

test("capture screenshots of the running app", async ({ page }) => {
  if (!apiKey) throw new Error("P07_API_KEY is required for screenshot capture");
  test.setTimeout(120000);
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.goto("/");
  await page.getByLabel("API key").fill(apiKey);
  await page.getByRole("button", { name: "Connect" }).click();
  await page.getByRole("button", { name: /Run verification loop/ }).click();
  await expect(page.getByText("Accepted", { exact: true }).first()).toBeVisible({ timeout: 15000 });
  await expect(page.getByLabel("Revision history").getByText("ROUND 01")).toBeVisible();
  const shot = async (name: string, fullPage = false) => page.screenshot({ path: path.join(outDir, name), fullPage });

  await shot("verification-loop.png");
  await page.getByLabel("Revision history").scrollIntoViewIfNeeded();
  await shot("revision-history.png");

  await page.getByRole("button", { name: "Run History" }).click();
  await expect(page.getByText("Operational metrics")).toBeVisible();
  await shot("run-history.png", true);

  await page.getByRole("button", { name: "About this Project" }).click();
  await expect(page.getByRole("img", { name: /Five stopping rules/ })).toBeVisible();
  await shot("knowledge-base.png", true);

  await page.getByRole("button", { name: "Code Explained" }).click();
  await shot("code-explained.png");

  await page.getByRole("button", { name: "API Explorer" }).click();
  await expect(page.getByText("/api/v1/runs").first()).toBeVisible({ timeout: 10000 });
  await shot("api-explorer.png", true);

  await page.getByRole("button", { name: "Check My Understanding" }).click();
  await shot("understanding.png");

  const mobile = await page.context().newPage();
  await mobile.setViewportSize({ width: 390, height: 844 });
  await mobile.goto("/");
  await mobile.screenshot({ path: path.join(outDir, "mobile-connect.png") });
});
