import { expect, test } from "@playwright/test";
import { signIn } from "../fixtures/sign-in";

test("protected route redirects without a JWT", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login$/);
  await expect(
    page.getByRole("heading", { name: "Masuk ke LAVA" }),
  ).toBeVisible();
});

test("both login scenes animate and can be paused and resumed together", async ({
  page,
}) => {
  await page.goto("/login");
  const artwork = page.getByRole("img", {
    name: "Ilustrasi erupsi gunung api dan gelombang tsunami",
  });
  await expect(artwork).toBeVisible();
  const cracks = page.locator("canvas.earthquake-scene");
  await expect(cracks).toBeVisible();
  await expect(cracks).toHaveCSS("pointer-events", "none");
  await expect(page.getByText("Simulasi gempa", { exact: true })).toHaveCount(
    0,
  );
  const captureFrames = () =>
    page
      .locator(".auth-screen canvas")
      .evaluateAll((canvases: HTMLCanvasElement[]) =>
        canvases.map((canvas) => canvas.toDataURL()),
      );
  const firstFrames = await captureFrames();
  await expect
    .poll(async () =>
      (await captureFrames()).every(
        (frame, index) => frame !== firstFrames[index],
      ),
    )
    .toBe(true);
  const cornerAlpha = await cracks.evaluate(
    (canvas: HTMLCanvasElement) =>
      canvas.getContext("2d")?.getImageData(0, 0, 1, 1).data[3],
  );
  expect(cornerAlpha).toBe(0);

  await page.getByRole("button", { name: "Jeda animasi" }).click();
  const resume = page.getByRole("button", { name: "Putar animasi" });
  await expect(resume).toBeVisible();
  const heldFrames = await captureFrames();
  await artwork.evaluate(
    () => new Promise<void>((resolve) => setTimeout(resolve, 180)),
  );
  expect(
    (await captureFrames()).every(
      (frame, index) => frame === heldFrames[index],
    ),
  ).toBe(true);

  await resume.click();
  await expect
    .poll(async () =>
      (await captureFrames()).every(
        (frame, index) => frame !== heldFrames[index],
      ),
    )
    .toBe(true);
});

test("reduced motion displays the scene as a still on mobile", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/login");
  const artwork = page.getByRole("img", {
    name: "Ilustrasi erupsi gunung api dan gelombang tsunami",
  });
  await expect(artwork).toBeVisible();
  await expect(page.getByRole("button", { name: "Jeda animasi" })).toBeHidden();
  await expect
    .poll(() => artwork.evaluate((canvas: HTMLCanvasElement) => canvas.height))
    .toBeGreaterThan(200);
  const framesMatch = await page
    .locator(".auth-screen canvas")
    .evaluateAll(async (canvases: HTMLCanvasElement[]) => {
      const stills = canvases.map((canvas) => canvas.toDataURL());
      await new Promise<void>((resolve) => setTimeout(resolve, 180));
      return canvases.every(
        (canvas, index) => canvas.toDataURL() === stills[index],
      );
    });
  expect(framesMatch).toBe(true);
});

test.describe("real FastAPI and PostgreSQL login", () => {
  test.beforeEach(() => {
    test.skip(
      !process.env.LAVA_E2E_EMAIL || !process.env.LAVA_E2E_PASSWORD,
      "Set credentials for an isolated PostgreSQL-backed FastAPI instance",
    );
  });

  test("rejects an incorrect password", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Email admin").fill(process.env.LAVA_E2E_EMAIL ?? "");
    await page
      .getByLabel("Kata sandi", { exact: true })
      .fill("intentionally-wrong");
    await page.getByRole("button", { name: "Masuk ke workspace" }).click();
    await expect(page.getByRole("alert")).toContainText(
      "Email atau kata sandi salah",
    );
  });

  test("loads the dashboard using a real JWT, then logs out", async ({
    page,
  }) => {
    await signIn(page);
    await page.getByRole("button", { name: "Keluar", exact: true }).click();
    await expect(page).toHaveURL(/\/login$/);
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login$/);
  });

  test("drops the memory-only session on refresh", async ({ page }) => {
    await signIn(page);
    await page.reload();
    await expect(page).toHaveURL(/\/login$/);
    expect(
      await page.evaluate(() => [localStorage.length, sessionStorage.length]),
    ).toEqual([0, 0]);
  });
});
