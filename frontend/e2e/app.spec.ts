import AxeBuilder from "@axe-core/playwright";
import { devices, expect, type Page, test } from "@playwright/test";

const cards = (page: Page) =>
  page
    .getByRole("region", { name: /Study spaces/ })
    .getByRole("listitem")
    .filter({ has: page.getByRole("heading") });

const TYDINGS = { latitude: 38.9848516, longitude: -76.9440008, accuracy: 30 };

/** Put a browser somewhere, with location allowed. */
async function standAt(page: Page, place: typeof TYDINGS) {
  await page.context().grantPermissions(["geolocation"]);
  await page.context().setGeolocation(place);
}

async function openFilters(page: Page) {
  await page.getByRole("button", { name: /^Filters/ }).click();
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
  await expect(page.getByText(/Student counts are self-reported/)).toBeVisible();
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
  await expect(page.getByLabel("Date", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Another time" }).click();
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
  const sort = page.getByRole("combobox", { name: "Sort by" });
  await sort.selectOption("nearest");
  await expect(cards(page).first()).toContainText("Edward St. John");
  await expect(cards(page).first()).toContainText(/mi away/);
  expect(requests.join(" ")).not.toMatch(/38\.98|lat=/);
  await sort.selectOption("longest");
  await expect(page.getByText(/mi away/)).toHaveCount(0);
});

test("works without location permission", async ({ page }) => {
  await page.addInitScript(() => {
    navigator.geolocation.getCurrentPosition = (_ok, fail) =>
      fail?.({ code: 1, PERMISSION_DENIED: 1 } as GeolocationPositionError);
  });
  await page.goto("/");
  await page.getByRole("combobox", { name: "Sort by" }).selectOption("nearest");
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

test("a student can be in one room at a time, and others see the count", async ({
  page,
  browser,
}, info) => {
  // Each project uses its own rooms because they share one database.
  const [first, second] =
    info.project.name === "phone" ? ["TYD-1136", "TYD-4103"] : ["TYD-1102", "TYD-1108"];
  const name = (id: string) => id.replace("-", " ");
  const banner = page.getByRole("region", { name: "Your check-in" });
  const card = (p: Page, id: string) =>
    cards(p).filter({ has: p.getByRole("heading", { name: name(id) }) });
  await standAt(page, TYDINGS);
  await page.goto(`/rooms/${first}`);
  await expect(page.getByRole("heading", { name: "No students checked in" })).toBeVisible();
  await page.getByRole("button", { name: "I'm in this room" }).click();
  await expect(page.getByRole("heading", { name: "1 student here" })).toBeVisible();
  await expect(banner).toContainText(`You're in ${name(first)} until 12:30 PM`);

  // Someone else sees it, joins, and both are counted.
  const other = await (await browser.newContext()).newPage();
  await other.clock.setFixedTime(new Date("2027-02-03T15:30:00Z"));
  await standAt(other, TYDINGS);
  await other.goto("/?q=tyd");
  await expect(card(other, first)).toContainText("1 here");
  await expect(other.getByRole("region", { name: "Your check-in" })).toHaveCount(0);
  await card(other, first).getByRole("link").click();
  await other.getByRole("button", { name: "I'm in this room" }).click();
  await expect(other.getByRole("heading", { name: "2 students here" })).toBeVisible();

  // Moving leaves the first room.
  await page.goto(`/rooms/${second}`);
  await page.getByRole("button", { name: `Move here from ${name(first)}` }).click();
  await expect(page.getByRole("heading", { name: "1 student here" })).toBeVisible();
  await expect(banner).toContainText(name(second));
  await page.goto("/?q=tyd");
  await expect(card(page, first)).toContainText("1 here");
  await expect(card(page, second)).toContainText("1 here");

  await banner.getByRole("button", { name: "Leave" }).click();
  await expect(banner).toHaveCount(0);
  await expect(card(page, second)).toContainText("0 here");
  await other.getByRole("button", { name: "Leave this room" }).click();
  await expect(other.getByRole("heading", { name: "No students checked in" })).toBeVisible();
  await other.context().close();
});

test("check-in is only offered while a room is scheduled free", async ({ page }) => {
  await page.goto("/rooms/TYD-0130");
  await expect(page.getByText("You can check in while a room is scheduled free.")).toBeVisible();
  await expect(page.getByRole("button", { name: "I'm in this room" })).toHaveCount(0);
  await page.goto("/?date=2027-02-08&time=14:00");
  await expect(cards(page).first()).toBeVisible();
  await expect(page.getByText(/\d+ here$/)).toHaveCount(0);
});

test("an unavailable count never shows as zero and rooms still load", async ({ page }) => {
  await page.route("**/api/v1/presence", (route) => route.abort());
  await page.goto("/");
  await expect(cards(page).first()).toBeVisible();
  await expect(page.getByText(/\d+ here$/)).toHaveCount(0);
});

test("can be installed as an app", async ({ page, request }) => {
  await page.goto("/");
  const client = await page.context().newCDPSession(page);
  const { installabilityErrors } = await client.send("Page.getInstallabilityErrors");
  expect(installabilityErrors.filter((e) => e.errorId !== "in-incognito")).toEqual([]);
  const manifest = await (await request.get("/manifest.webmanifest")).json();
  expect(manifest).toMatchObject({ short_name: "TerpSpace", display: "standalone" });
  const apple = await page.locator('link[rel="apple-touch-icon"]').getAttribute("href");
  expect((await request.get(apple!)).headers()["content-type"]).toBe("image/png");
});

test("the install tip shows steps on phones and stays closed", async ({ browser }) => {
  const iphone = devices["iPhone 15"].userAgent;
  const context = await browser.newContext({ userAgent: iphone });
  const page = await context.newPage();
  await page.goto("/");
  const tip = page.getByRole("region", { name: "Add to home screen" });
  await tip.getByRole("button", { name: "Show how" }).click();
  await expect(tip).toContainText("tap Add to Home Screen");
  await tip.getByRole("button", { name: "Close this tip" }).click();
  await expect(tip).toHaveCount(0);
  await page.reload();
  await expect(cards(page).first()).toBeVisible();
  await expect(tip).toHaveCount(0);
  await context.close();

  const installed = await browser.newContext({ userAgent: iphone });
  await installed.addInitScript(() =>
    Object.defineProperty(navigator, "standalone", { value: true }),
  );
  const app = await installed.newPage();
  await app.goto("/");
  await expect(cards(app).first()).toBeVisible();
  await expect(app.getByRole("region", { name: "Add to home screen" })).toHaveCount(0);
  await installed.close();
});

test("the install tip uses the browser's own prompt when offered", async ({ page }, info) => {
  await page.goto("/");
  await expect(cards(page).first()).toBeVisible();
  const tip = page.getByRole("region", { name: "Add to home screen" });
  if (info.project.name === "desktop") return expect(tip).toHaveCount(0);
  await page.evaluate(() => {
    const event = new Event("beforeinstallprompt", { cancelable: true });
    Object.assign(event, { prompt: async () => (document.title = "prompted") });
    window.dispatchEvent(event);
  });
  await tip.getByRole("button", { name: "Install" }).click();
  await expect(page).toHaveTitle("prompted");
});

test("reopening the app later never shows the old list or counts", async ({ page }) => {
  await page.goto("/");
  await expect(cards(page).first()).toContainText(/\d+ here/);
  // The refresh hangs, as on a weak connection.
  await page.route("**/api/v1/**", () => {});
  await page.clock.setFixedTime(new Date("2027-02-03T18:30:00Z"));
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await expect(cards(page)).toHaveCount(0);
  await expect(page.getByText("Checking the class schedule…")).toBeVisible();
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

test("pages send security headers and break none of their own rules", async ({ page }) => {
  const problems: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") problems.push(message.text());
  });
  for (const path of ["/", "/rooms/TYD-0130", "/no-such-page"]) {
    const headers = (await page.goto(path))!.headers();
    expect(headers["content-security-policy"]).toContain("frame-ancestors 'none'");
    expect(headers["x-content-type-options"]).toBe("nosniff");
    expect(headers["x-frame-options"]).toBe("DENY");
    expect(headers["x-powered-by"]).toBeUndefined();
    await page.waitForLoadState("networkidle");
  }
  expect(problems.filter((p) => !p.includes("404"))).toEqual([]);
  // A script from another address is refused.
  const loaded = await page.evaluate(
    () =>
      new Promise((resolve) => {
        const script = document.createElement("script");
        script.src = "http://127.0.0.1:8010/api/openapi.json";
        script.onload = () => resolve(true);
        document.addEventListener("securitypolicyviolation", (e) => resolve(e.effectiveDirective));
        document.head.append(script);
      }),
  );
  expect(loaded).toBe("script-src-elem");
});

test("check-in needs a location near the building, which never leaves the browser", async ({
  page,
}, info) => {
  const room = info.project.name === "phone" ? "TYD-1118" : "TYD-1132";
  const sent: string[] = [];
  page.on("request", (r) =>
    sent.push(`${r.method()} ${r.url()} ${JSON.stringify(r.headers())} ${r.postData() ?? ""}`),
  );
  const checkIns = () => sent.filter((r) => /^(PUT|DELETE) /.test(r)).length;
  const button = page.getByRole("button", { name: "I'm in this room" });

  await page.goto(`/rooms/${room}`);
  await expect(page.getByText("Your location isn't sent or saved.")).toBeVisible();
  await page.context().clearPermissions();
  await button.click();
  await expect(page.getByText(/Check-in needs your location/)).toBeVisible();

  // Denver, then the right spot with a reading that could be anywhere in town.
  await standAt(page, { latitude: 39.7392, longitude: -104.9903, accuracy: 10 });
  await button.click();
  await expect(page.getByText(/too far from this building/)).toBeVisible();
  await page.context().setGeolocation({ ...TYDINGS, accuracy: 3000 });
  await button.click();
  await expect(page.getByRole("button", { name: "Checking you're nearby…" })).toBeDisabled();
  expect(checkIns()).toBe(0);
  await page.context().setGeolocation(TYDINGS);
  const leave = page.getByRole("button", { name: "Leave this room" });
  await expect(leave).toBeVisible();
  expect(checkIns()).toBe(1);

  // Leaving works without a location.
  await page.context().clearPermissions();
  await leave.click();
  await expect(button).toBeVisible();

  const kept = await page.evaluate(() =>
    JSON.stringify([{ ...localStorage }, { ...sessionStorage }, document.cookie, location.href]),
  );
  expect(`${sent.join()} ${kept}`).not.toMatch(/38\.98|76\.94|39\.73|104\.99|accuracy|latitude/);
});
