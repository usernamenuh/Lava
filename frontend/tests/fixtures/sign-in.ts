import { expect } from "@playwright/test";
import type { Page } from "@playwright/test";

export async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Email admin").fill(process.env.LAVA_E2E_EMAIL ?? "");
  await page
    .getByLabel("Kata sandi", { exact: true })
    .fill(process.env.LAVA_E2E_PASSWORD ?? "");
  const overview = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/admin/overview") &&
      response.status() === 200,
  );
  await page.getByRole("button", { name: "Masuk ke workspace" }).click();
  await expect(
    page.getByRole("heading", { name: "Pusat pemantauan LAVA" }),
  ).toBeVisible();
  expect((await overview).ok()).toBeTruthy();
}
