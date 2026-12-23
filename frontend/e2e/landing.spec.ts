import { test, expect, type Page } from "@playwright/test";

/**
 * Public landing page smoke test (desktop + mobile, light + dark).
 *
 * Needs only the frontend (no backend, no accounts): the homepage, header,
 * mobile menu, product tour and footer are static/public.
 *
 *   npm run build && npm run start          # real production build
 *   npx playwright test e2e/landing.spec.ts
 *
 * Optional: LANDING_SCREENSHOT_DIR=<folder outside the repo> also saves the
 * review screenshots (full pages, header/menu, product areas, tour, footer).
 */

const SHOT_DIR = process.env.LANDING_SCREENSHOT_DIR || "";

const VIEWPORTS = [
  { name: "desktop-1440", width: 1440, height: 900, mobile: false },
  { name: "laptop-1280", width: 1280, height: 800, mobile: false },
  { name: "tablet-768", width: 768, height: 1024, mobile: true },
  { name: "mobile-390", width: 390, height: 844, mobile: true },
  { name: "mobile-375", width: 375, height: 667, mobile: true },
] as const;

const THEMES = ["light", "dark"] as const;

const BANNED = [/never hallucinat/i, /99\.9/, /\buptime\b/i, /guarantee/i, /\bSSO\b/, /testimonial/i];

async function openHome(page: Page, theme: (typeof THEMES)[number]) {
  await page.addInitScript((t) => {
    try {
      localStorage.setItem("campus-theme", t);
    } catch {}
  }, theme);
  await page.goto("/");
  await page.waitForLoadState("networkidle");
  await expect(page.locator("html")).toHaveClass(theme === "dark" ? /\bdark\b/ : /^(?!.*\bdark\b).*/);
}

async function noHorizontalOverflow(page: Page) {
  const { scrollWidth, clientWidth } = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(scrollWidth, "page is wider than the viewport").toBeLessThanOrEqual(clientWidth);
}

/** Element screenshots scroll the page; keep the sticky header out of them. */
async function unstickHeader(page: Page) {
  await page.addStyleTag({ content: "header.sticky{position:relative !important}" });
}

/** Wait for the tour's 0.45 s fade-in so a capture never catches it mid-way. */
async function settleTour(page: Page, title: string) {
  await page.frameLocator(`iframe[title="${title}"]`).getByText("Sample data", { exact: true }).waitFor();
  await page.waitForTimeout(800);
}

function shot(name: string) {
  return `${SHOT_DIR.replace(/[\\/]$/, "")}/${name}.png`;
}

for (const vp of VIEWPORTS) {
  for (const theme of THEMES) {
    test.describe(`${vp.name} ${theme}`, () => {
      test.use({ viewport: { width: vp.width, height: vp.height } });

      test("renders every section without overflow or banned claims", async ({ page }) => {
        const errors: string[] = [];
        page.on("pageerror", (e) => errors.push(e.message));
        page.on("console", (m) => {
          if (m.type() === "error") errors.push(m.text());
        });
        await openHome(page, theme);

        await expect(page.getByRole("heading", { level: 1 })).toHaveText("Your complete campus. Connected.");
        for (const id of ["how-it-works", "features", "product", "roles", "institutes", "students", "responsible-ai", "faq"]) {
          await expect(page.locator(`#${id}`)).toHaveCount(1);
        }
        await expect(page.locator("#features article")).toHaveCount(5);

        // Compact order: the tour comes right after "How it works".
        const tops = await page.evaluate(() =>
          ["how-it-works", "product", "features", "roles", "responsible-ai", "faq"].map(
            (id) => document.getElementById(id)!.getBoundingClientRect().top,
          ),
        );
        expect([...tops].sort((a, b) => a - b)).toEqual(tops);

        // Mandatory limitations are visible without opening anything.
        const ai = page.locator("#area-ai");
        for (const caveat of [
          "Answers can be wrong.",
          "Needs recorded AI consent.",
          "Cites sources. Pilot gates still open.",
          "Not yet verified on real devices.",
          "All problems are drafts; no code is executed.",
        ]) {
          await expect(ai.getByText(caveat, { exact: true })).toBeVisible();
        }
        await expect(page.getByRole("heading", { name: "AI assists. People decide." })).toBeVisible();
        await expect(page.getByText(/has not been independently audited or certified/)).toBeVisible();
        await expect(page.getByText("Illustrative preview with sample values, not a real student.")).toBeVisible();
        await expect(page.getByRole("contentinfo")).toBeVisible();

        const coding = page.locator("li", { hasText: "Coding interviews" });
        await expect(coding.getByText("Planned", { exact: true })).toBeVisible();

        const text = await page.locator("body").innerText();
        for (const re of BANNED) expect(text).not.toMatch(re);
        expect(text).not.toMatch(/face recognition attendance(?! is not offered)/i);

        await noHorizontalOverflow(page);
        expect(errors, errors.join("\n")).toEqual([]);
      });

      if (vp.mobile) {
        test("mobile menu opens, traps nothing behind it and closes", async ({ page }) => {
          await openHome(page, theme);
          const menu = page.getByRole("button", { name: "Open menu" });
          await expect(menu).toBeVisible();
          await expect(page.getByRole("navigation", { name: "Main" })).toBeHidden();

          await menu.click();
          const panel = page.getByRole("navigation", { name: "Mobile" });
          await expect(panel).toBeVisible();
          for (const label of ["Features", "Product", "For Institutes", "For Students", "Contact"]) {
            await expect(panel.getByRole("link", { name: label })).toBeVisible();
          }
          await expect(page.getByRole("button", { name: "Close menu" })).toHaveAttribute("aria-expanded", "true");
          await noHorizontalOverflow(page);

          await page.keyboard.press("Escape");
          await expect(panel).toBeHidden();
          await expect(page.getByRole("button", { name: "Open menu" })).toBeFocused();

          await page.getByRole("button", { name: "Open menu" }).click();
          await page.getByRole("navigation", { name: "Mobile" }).getByRole("link", { name: "Features" }).click();
          await expect(page.getByRole("navigation", { name: "Mobile" })).toBeHidden();
          await expect(page).toHaveURL(/#features$/);
        });
      } else {
        test("desktop navigation is inline", async ({ page }) => {
          await openHome(page, theme);
          const nav = page.getByRole("navigation", { name: "Main" });
          for (const label of ["Features", "Product", "For Institutes", "For Students", "Contact"]) {
            await expect(nav.getByRole("link", { name: label })).toBeVisible();
          }
          await expect(page.getByRole("button", { name: "Open menu" })).toBeHidden();
          await expect(page.getByRole("banner").getByRole("link", { name: "Sign in" })).toBeVisible();
        });
      }

      test("product tour fits, follows the theme and fullscreen closes with Escape", async ({ page }) => {
        await openHome(page, theme);
        await page.locator("#product").scrollIntoViewIfNeeded();
        const frame = page.frameLocator('iframe[title="Campus AI product tour"]');
        await expect(frame.getByText("Sample data", { exact: true })).toBeVisible();
        await expect(frame.locator("#tourRoot")).toHaveAttribute("data-theme", theme);

        // Player sits below the screen area, never on top of it.
        const overlap = await frame.locator("body").evaluate(() => {
          const screen = document.getElementById("screen")!.getBoundingClientRect();
          const player = document.querySelector(".player")!.getBoundingClientRect();
          return { overlap: player.top < screen.bottom - 0.5, wide: document.documentElement.scrollWidth > document.documentElement.clientWidth };
        });
        expect(overlap.overlap, "tour player overlaps the content").toBe(false);
        expect(overlap.wide, "tour is wider than its frame").toBe(false);

        const opener = page.getByRole("button", { name: "Open fullscreen" });
        await opener.click();
        const dialog = page.getByRole("dialog", { name: /Campus AI product tour/ });
        await expect(dialog).toBeVisible();
        const close = dialog.getByRole("button", { name: "Close" });
        await expect(close).toBeVisible();
        await expect(close).toBeInViewport({ ratio: 1 });
        await expect(dialog.getByRole("heading", { name: /Campus AI product tour/ })).toBeInViewport();
        await expect(close).toBeFocused();
        await page.keyboard.press("Escape");
        await expect(dialog).toBeHidden();
        await expect(opener).toBeFocused();

        // Escape pressed inside the tour frame also closes the dialog.
        await opener.click();
        const inner = page.frameLocator('iframe[title="Campus AI product tour, fullscreen"]');
        await inner.getByRole("button", { name: "Next step" }).click();
        await page.keyboard.press("Escape");
        await expect(page.getByRole("dialog")).toBeHidden();
      });
    });
  }
}

test.describe("accessibility basics", () => {
  test.use({ viewport: { width: 1280, height: 800 } });

  test("first Tab reaches the skip link", async ({ page }) => {
    await page.goto("/");
    await page.keyboard.press("Tab");
    await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  });

  test("tour does not autoplay with reduced motion", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/");
    await page.locator("#product").scrollIntoViewIfNeeded();
    const frame = page.frameLocator('iframe[title="Campus AI product tour"]');
    await expect(frame.getByRole("button", { name: "Play tour" })).toBeVisible();
  });

  test("product area details open from the keyboard", async ({ page }) => {
    await page.goto("/");
    const summary = page.locator("#area-ai summary");
    await summary.focus();
    await expect(summary).toBeFocused();
    await expect(page.locator("#area-ai").getByText(/A review-only coding round/)).toBeHidden();
    await page.keyboard.press("Enter");
    await expect(page.locator("#area-ai details")).toHaveAttribute("open", "");
    await expect(page.locator("#area-ai").getByText(/A review-only coding round/)).toBeVisible();
  });

  test("FAQ answers open from the keyboard", async ({ page }) => {
    await page.goto("/");
    const summary = page.locator("#faq summary").first();
    await summary.focus();
    await page.keyboard.press("Enter");
    await expect(page.locator("#faq details").first()).toHaveAttribute("open", "");
  });
});

test.describe("review screenshots", () => {
  test.skip(!SHOT_DIR, "set LANDING_SCREENSHOT_DIR to capture review screenshots");

  for (const theme of THEMES) {
    test(`desktop ${theme}`, async ({ page }) => {
      await page.setViewportSize({ width: 1440, height: 900 });
      await openHome(page, theme);
      await page.locator("#product").scrollIntoViewIfNeeded();
      await page.frameLocator('iframe[title="Campus AI product tour"]').getByText("Sample data", { exact: true }).waitFor();
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({ path: shot(`01-desktop-1440-${theme}-full`), fullPage: true });
      await page.screenshot({ path: shot(`02-desktop-1440-${theme}-hero-header`) });
      await unstickHeader(page);
      await page.locator("#features").screenshot({ path: shot(`03-desktop-1440-${theme}-product-areas`) });
      await page.locator("#product").scrollIntoViewIfNeeded();
      await page.waitForTimeout(800);
      await page.locator("#product").screenshot({ path: shot(`04-desktop-1440-${theme}-product-tour`) });
      await page.locator("#roles").screenshot({ path: shot(`05-desktop-1440-${theme}-roles`) });
      await page.locator("#responsible-ai").screenshot({ path: shot(`06-desktop-1440-${theme}-responsible-ai-data`) });
      await page.locator("#faq").screenshot({ path: shot(`07-desktop-1440-${theme}-faq`) });
      await page.getByRole("contentinfo").screenshot({ path: shot(`08-desktop-1440-${theme}-footer`) });
      await page.getByRole("button", { name: "Open fullscreen" }).click();
      await settleTour(page, "Campus AI product tour, fullscreen");
      await page.screenshot({ path: shot(`09-desktop-1440-${theme}-tour-fullscreen`) });
    });

    test(`laptop and tablet ${theme}`, async ({ page }) => {
      for (const [w, h] of [[1280, 800], [768, 1024]] as const) {
        await page.setViewportSize({ width: w, height: h });
        await openHome(page, theme);
        await page.locator("#product").scrollIntoViewIfNeeded();
        await settleTour(page, "Campus AI product tour");
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.screenshot({ path: shot(`10-${w}-${theme}-full`), fullPage: true });
        await unstickHeader(page);
        await page.locator("#product").screenshot({ path: shot(`11-${w}-${theme}-product-tour`) });
      }
    });

    for (const width of [390, 375]) {
      test(`mobile ${width} ${theme}`, async ({ page }) => {
        await page.setViewportSize({ width, height: width === 390 ? 844 : 667 });
        await openHome(page, theme);
        await page.locator("#product").scrollIntoViewIfNeeded();
        await page.frameLocator('iframe[title="Campus AI product tour"]').getByText("Sample data", { exact: true }).waitFor();
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.screenshot({ path: shot(`20-mobile-${width}-${theme}-full`), fullPage: true });
        await page.screenshot({ path: shot(`21-mobile-${width}-${theme}-hero`) });
        await page.getByRole("button", { name: "Open menu" }).click();
        await page.screenshot({ path: shot(`22-mobile-${width}-${theme}-menu-open`) });
        await page.keyboard.press("Escape");
        await unstickHeader(page);
        await page.locator("#product").screenshot({ path: shot(`23-mobile-${width}-${theme}-product-tour`) });
        await page.locator("#area-ai").screenshot({ path: shot(`24-mobile-${width}-${theme}-ai-area`) });
        await page.getByRole("contentinfo").screenshot({ path: shot(`25-mobile-${width}-${theme}-footer`) });
        await page.getByRole("button", { name: "Open fullscreen" }).click();
        await settleTour(page, "Campus AI product tour, fullscreen");
        await page.screenshot({ path: shot(`26-mobile-${width}-${theme}-tour-fullscreen`) });
      });
    }
  }
});
