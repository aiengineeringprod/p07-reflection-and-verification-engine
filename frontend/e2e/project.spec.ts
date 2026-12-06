import { expect, test } from "@playwright/test";

// Requires the stack running (compose or native) and P07_API_KEY in the environment.
const apiKey = process.env.P07_API_KEY ?? "";

test("connect, run the verification loop, read revisions, and check the knowledge base", async ({ page }) => {
  expect(apiKey, "P07_API_KEY is required for end-to-end testing").not.toBe("");
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Generate. Verify. Reflect." })).toBeVisible();
  await page.getByLabel("API key").fill(apiKey);
  await page.getByRole("button", { name: "Connect" }).click();

  await page.getByRole("button", { name: /Run verification loop/ }).click();
  await expect(page.getByText("Accepted", { exact: true }).first()).toBeVisible({ timeout: 15000 });
  await expect(page.getByRole("heading", { name: "Every draft, verdict and decision" })).toBeVisible();
  await expect(page.getByLabel("Revision history").getByText("ROUND 01")).toBeVisible();
  await expect(page.getByRole("img", { name: /Generate a draft/ }).first()).toBeVisible();

  await page.getByRole("button", { name: "Run History" }).click();
  await expect(page.getByRole("heading", { name: "Run History" })).toBeVisible();
  await expect(page.getByText("Operational metrics")).toBeVisible();

  await page.getByRole("button", { name: "About this Project" }).click();
  await expect(page.getByRole("img", { name: /Five stopping rules/ })).toBeVisible();

  await page.getByRole("button", { name: "Code Explained" }).click();
  await page.getByRole("button", { name: "graph.py" }).click();
  await expect(page.locator("pre.source-code")).toContainText("StateGraph");

  await page.getByRole("button", { name: "Term Glossary" }).click();
  await expect(page.getByRole("heading", { name: "Reflection loop" })).toBeVisible();

  await page.getByRole("button", { name: "API Explorer" }).click();
  await expect(page.getByText("/api/v1/runs").first()).toBeVisible({ timeout: 10000 });

  await page.getByRole("button", { name: "Check My Understanding" }).click();
  await expect(page.getByRole("heading", { name: "Check My Understanding" })).toBeVisible();
  const grade = page.getByRole("button", { name: "Check all 7 answers" });
  await expect(grade).toBeDisabled();
  const questions = page.locator("article.question");
  await expect(questions).toHaveCount(7);
  for (let index = 0; index < 7; index += 1) {
    await questions.nth(index).getByRole("button").first().click();
  }
  await grade.click();
  await expect(page.getByRole("status")).toContainText("/ 7 correct");
});

test("a narrow phone-width viewport has no horizontal page scroll", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});
