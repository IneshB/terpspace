import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const cards = (page: Page) =>
  page
    .getByRole("region", { name: /Study spaces/ })
    .getByRole("listitem")
    .filter({ has: page.getByRole("heading") });

async function openFilters(page: Page) {
  await expect(page.getByRole("searchbox")).toBeVisible();
  const toggle = page.getByRole("button", { name: /Filters and sorting/ });
  if (await toggle.isVisible()) await toggle.click();
}

test.beforeEach(async ({ page }) => {
  await page.clock.setFixedTime(new Date("2027-02-03T15:30:00Z"));
});

test("shows rooms right away, with their limits explained", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Study spaces available now");
  await expect(page.getByText(/^\d+ rooms scheduled free$/)).toBeVisible();
  await expect(cards(page).first()).toContainText(/Scheduled free until \d+:\d\d [AP]M/);
  await expect(cards(page).first()).toBeInViewport();
  await expect(page.getByText(/^Demo data:/)).toBeVisible();
  await expect(page.getByText(/Nobody has checked if rooms are empty/)).toBeVisible();
  await expect(page.getByText(/isn't affiliated with or endorsed by/)).toBeVisible();
  await expect(page.locator("body")).not.toContainText(/guaranteed/i);
});

test("never scrolls sideways", async ({ page }) => {
  for (const width of [320, 390, 768]) {
    await page.setViewportSize({ width, height: 800 });
    for (const [path, lastToLoad] of [
      ["/", /^\d+ rooms scheduled free$/],
      ["/rooms/ESJ-2208", "Now, 10:30 AM"],
    ] as const) {
      await page.goto(path);
      await expect(page.getByText(lastToLoad)).toBeVisible();
      // Phones widen innerWidth to fit overflowing content, so compare with the width set above.
      const content = await page.evaluate(() => document.documentElement.scrollWidth);
      expect(content, `${path} at ${width}px`).toBeLessThanOrEqual(width);
    }
  }
});

test("search narrows by building and room and keeps focus while typing", async ({ page }) => {
  await page.goto("/");
  const search = page.getByRole("searchbox");
  await search.click();
  await page.keyboard.type("tyd 0130", { delay: 20 });
  await expect(search).toHaveValue("tyd 0130");
  await expect(search).toBeFocused();
  await expect(cards(page)).toHaveCount(1);
  await expect(cards(page).first()).toContainText("In class until 10:50 AM");
  await expect(page).toHaveURL(/q=tyd\+0130/);

  await search.fill("no such place");
  await expect(page.getByRole("heading", { name: "No rooms match" })).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(search).toHaveValue("");
  await expect(cards(page).first()).toBeVisible();
});

test("filters by building and length", async ({ page }) => {
  await page.goto("/");
  await openFilters(page);
  await page.getByRole("combobox", { name: "Building" }).selectOption("ESJ");
  await page.getByRole("combobox", { name: "Free for" }).selectOption("60");
  await expect(cards(page).first()).toContainText("ESJ");
  for (const text of await cards(page).allTextContents()) {
    expect(text).toContain("Edward St. John");
    expect(text).toMatch(/\d+ hr/);
  }
  await page.reload();
  await expect(cards(page).first()).toContainText("ESJ");
});

test("finds rooms for a chosen date and time, then returns to now", async ({ page }) => {
  await page.goto("/");
  await expect(cards(page).first()).toBeVisible();
  await page.getByLabel("Date", { exact: true }).fill("2027-02-08");
  await page.getByLabel("Time", { exact: true }).fill("14:00");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Study spaces for Mon, Feb 8 at 2:00 PM",
  );
  await expect(cards(page).first()).toBeVisible();
  await cards(page).first().getByRole("link").click();
  await expect(page.getByRole("heading", { name: "Schedule for Mon, Feb 8" })).toBeVisible();
  await page.getByRole("link", { name: "All rooms" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Mon, Feb 8");
  await page.getByRole("button", { name: "Now", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Study spaces available now");
});

test("explains dates it can't answer for", async ({ page }) => {
  await page.goto("/?date=2027-03-17&time=12:00");
  await expect(page.getByText(/^Spring break:/)).toBeVisible();
  await expect(cards(page)).toHaveCount(0);
  await page.getByRole("button", { name: "See Mon, Mar 22 at 10:00 AM" }).click();
  await expect(cards(page).first()).toBeVisible();

  await page.goto("/?date=2026-12-24&time=12:00");
  await expect(page.getByText(/no schedule for this date/)).toBeVisible();
  await page.goto("/?date=2027-05-14&time=12:00");
  await expect(page.getByText(/^Final exams:/)).toBeVisible();
  await page.goto("/?date=2027-02-06&time=12:00");
  await expect(page.getByText(/outside published classroom hours/)).toBeVisible();
  await page.goto("/?date=2027-02-31&time=12:00");
  await expect(page.getByText(/date or time in this link isn't valid/)).toBeVisible();
});

test("room page shows the day, the week and what isn't known", async ({ page }) => {
  await page.goto("/rooms/tyd-0130");
  await expect(page).toHaveTitle("TYD 0130 | TerpSpace");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Tydings Hall");
  await expect(page.getByText(/In class until 10:50 AM, then scheduled free/)).toBeVisible();
  const day = page
    .getByRole("region")
    .or(page.locator("section"))
    .filter({
      has: page.getByRole("heading", { name: "Schedule for Wed, Feb 3" }),
    });
  await expect(day.getByText("Class scheduled").first()).toBeVisible();
  await expect(day.getByText("Scheduled free").first()).toBeVisible();
  await expect(day.getByText("Now, 10:30 AM")).toBeVisible();
  await expect(page.getByText(/aren't confirmed for this building/)).toBeVisible();
  await page.getByRole("button", { name: "Next day" }).click();
  await expect(page.getByRole("heading", { name: "Schedule for Thu, Feb 4" })).toBeVisible();
  await expect(page.getByText("Now, 10:30 AM")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: /Weekly classes/ })).toBeVisible();
});

test("unknown rooms get an explanation", async ({ page }) => {
  await page.goto("/rooms/ESJ-9999");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("ESJ-9999 isn't listed");
});

test("location stays in the browser", async ({ page, context }) => {
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({ latitude: 38.98669, longitude: -76.94191 });
  const requests: string[] = [];
  page.on("request", (r) => requests.push(r.url()));
  await page.goto("/");
  await openFilters(page);
  await page.getByRole("button", { name: "Use my location" }).click();
  await expect(cards(page).first()).toContainText("Edward St. John");
  await expect(cards(page).first()).toContainText("in a straight line");
  expect(requests.join(" ")).not.toMatch(/38\.98|lat=/);
  await page.getByRole("button", { name: "Stop using my location" }).click();
  await expect(page.getByText("in a straight line")).toHaveCount(0);
});

test("works without location permission", async ({ page }) => {
  await page.addInitScript(() => {
    navigator.geolocation.getCurrentPosition = (_ok, fail) =>
      fail?.({ code: 1, PERMISSION_DENIED: 1 } as GeolocationPositionError);
  });
  await page.goto("/");
  await openFilters(page);
  await page.getByRole("button", { name: "Use my location" }).click();
  await expect(page.getByText(/Location is off for this site/)).toBeVisible();
  await expect(cards(page).first()).toBeVisible();
});

test("shows an error with a retry, never an empty list, when the API fails", async ({ page }) => {
  let failing = true;
  await page.route("**/api/v1/free-now**", (route) =>
    failing
      ? route.fulfill({
          status: 503,
          json: { error: { code: "schedule_unavailable", message: "The schedule isn't loaded." } },
        })
      : route.continue(),
  );
  await page.goto("/");
  const alert = page.getByRole("alert").filter({ hasText: "didn't load" });
  await expect(alert).toContainText("The schedule isn't loaded.");
  await expect(page.getByText(/rooms scheduled free/)).toHaveCount(0);
  failing = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(cards(page).first()).toBeVisible();
});

test("can be used with only a keyboard", async ({ page }) => {
  await page.goto("/");
  await expect(cards(page).first()).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to rooms" })).toBeFocused();
  await page.getByRole("searchbox").focus();
  await page.keyboard.type("ESJ 2208");
  await expect(cards(page)).toHaveCount(1);
  const link = cards(page).first().getByRole("link");
  for (let i = 0; i < 25 && !(await link.evaluate((e) => e === document.activeElement)); i++) {
    await page.keyboard.press("Tab");
  }
  await expect(link).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/rooms\/ESJ-2208/);
});

for (const scheme of ["light", "dark"] as const) {
  test(`has no detectable accessibility problems in ${scheme} mode`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    for (const path of ["/", "/rooms/TYD-0130", "/?date=2027-03-17&time=12:00"]) {
      await page.goto(path);
      await expect(page.getByText(/^Demo data:/)).toBeVisible();
      await expect(page.locator(".motion-safe\\:animate-pulse")).toHaveCount(0);
      const { violations } = await new AxeBuilder({ page }).analyze();
      expect(violations.map((v) => `${path} ${v.id}: ${v.nodes[0].html}`)).toEqual([]);
    }
  });
}
