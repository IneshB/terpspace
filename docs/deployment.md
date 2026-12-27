# Deployment

TerpSpace runs as one Vercel project with a Neon database and, optionally, an Upstash store, all on
free plans. `vercel.json` defines
two [services](https://vercel.com/docs/services) (in beta on Vercel): the website from `frontend/`
and the API from `backend/`. They share one address, and everything under `/api/` goes to the API.

The live site is at <https://terpspace-two.vercel.app>. The steps below work in a phone browser. Button names were taken from
Vercel's and Neon's docs in December 2026 and may differ slightly.

## 1. Import the repository into Vercel

1. Sign up at [vercel.com](https://vercel.com/signup) with GitHub, on the Hobby plan.
2. Open [vercel.com/new](https://vercel.com/new) and import `terpspace`. If it isn't listed, allow
   Vercel to access the repository on GitHub.
3. Leave the root directory as the top of the repository. Don't change any build setting, and don't
   add any variables: `vercel.json` sets them.
4. Tap **Deploy**. The site opens but says the schedule can't be loaded, because there is no
   database yet.

## 2. Add the database

1. Open the [Neon page on the Vercel Marketplace](https://vercel.com/marketplace/neon), tap
   **Install** and choose **Create New Neon Account**.
2. Choose the region in Ohio (Cleveland, `cle1`, AWS `us-east-2`), next to where the API runs.
   Turn **Auth** off and choose the **Free** plan.
3. Tap **Create**. Keep the normal password credentials, not OIDC tokens.
4. Connect it to the `terpspace` project. Tick **Production** only, and leave **Connection Name**
   empty.

This adds `DATABASE_URL` to the project by itself. It is Neon's pooled string, which is the right
one for the API. Leaving out Preview keeps test deployments of other branches, such as Dependabot's,
away from the real database. Their pages load without room data.

## 3. Give GitHub the database address

The `Refresh schedule` workflow creates the tables and loads the schedule. It needs the **direct**
string, because Neon advises against running migrations through its pooler.

1. In Vercel, open **Storage**, the database, then **Open in Neon**.
2. Tap **Connect**, turn **Connection pooling** off, and copy the string. Its host must not
   contain `-pooler`.
3. In the GitHub repository, open **Settings, Secrets and variables, Actions** and tap
   **New repository secret**. Name it `DATABASE_URL` and paste the string.

The string contains the database password. Paste it only into GitHub's secret form.

## 4. Load the schedule and redeploy

1. On GitHub, open **Actions, Refresh schedule, Run workflow**. Wait for the green tick.
2. In Vercel, open **Deployments**, then the menu on the newest one, and tap **Redeploy**. A new
   variable only reaches deployments made after it was added.

## 5. Check it

Use the address under **Domains** in the Vercel project. Other generated addresses ask visitors to log
in to Vercel.

- `/api/health` returns `{"status":"ok"}`. This only shows that the API runs. It checks the database
  too when sent `Authorization: Bearer` with `CRON_SECRET`, so visitors can't keep the database awake.
- `/api/v1/metadata` shows `"is_demo": false` and `"is_stale": false`.
- `/?date=2027-02-03&time=10:30` lists rooms. Before January 27, 2027 the home page has no classes
  to check for "now" and offers the first class day instead.
- Add the site to the home screen on an iPhone and an Android phone. Check the icon, the status bar
  colour, that no browser bars show, and that reopening it later loads a fresh list.
- Check-ins only work while a room is scheduled free, so try one once classes start.

## What runs by itself

- **Deployments:** every push to `main` goes live.
- **The daily refresh** runs through Vercel Schedules at about 5:10 AM, once `CRON_SECRET` is set. Vercel
  [doesn't retry failed runs](https://vercel.com/docs/schedules/concepts), so a second one at about
  6:10 AM acts only if the first didn't work. A failed refresh keeps the existing schedule.
- **The backup** is the `Refresh schedule` workflow on GitHub, later each day. It acts only if there
  was no refresh in the last 20 hours. It also loads the schedule for the first time and can be run by
  hand.
- **Notifications** run every 30 minutes from 7 AM to 10 PM through Vercel Schedules (in beta). Each
  run also passes a new schedule and the usage totals between the store and the database. They do
  nothing until `CRON_SECRET` is set.
- **Migrations:** the refresh also runs when a push to `main` changes `backend/migrations/`. The new
  API can be live a minute or two before it finishes.

GitHub pauses scheduled workflows in public repositories after 60 days without activity, which stops
only the backup. Vercel's docs mention no such pause for its schedules, and the free plan allows
[5,000 runs a month](https://vercel.com/docs/schedules/limits), of which this uses about 1,000. The site
shows a notice once data is older than `TERPSPACE_STALE_AFTER_HOURS` (48 by default).

## Free plan limits to watch

- **Database hours.** Neon's free plan has 100 compute hours a month, about 400 hours at the
  smallest size. The database sleeps after 5 minutes without queries. Without the
  [check-in store](#check-in-store), any open TerpSpace page keeps it awake, and steady use all day
  could run out before the month ends. With the store, mostly alert runs and the daily refresh wake
  it. Check usage under **Storage** in Vercel.
- **Store commands.** Upstash's free plan has 500,000 commands a month
  ([billing](https://upstash.com/docs/redis/overall/billing)). Visitors share one reading every 15
  seconds, so the number of open pages hardly matters. One copy of the API busy 15 hours a day needs
  an estimated 115,000 a month, and Vercel may run several copies at busy times. A check-in is about
  9 commands. If the store stops answering, student counts and check-ins are unavailable and rooms
  still load. What Upstash does at the limit wasn't confirmed.
- **Region.** The Hobby plan allows one function region. `vercel.json` uses `cle1`. If the database
  is somewhere else, change `regions` to match.

## Settings

| Variable | Where | Value |
|---|---|---|
| `DATABASE_URL` | Vercel | Added by the Neon integration (pooled) |
| `DATABASE_URL` | GitHub Actions secret | The direct string |
| `API_DATABASE_URL` | Vercel, Production only | Optional, see [Security settings](#security-settings) |
| `CRON_SECRET` | Vercel, Production only | Optional, see [Notifications](#notifications) |
| `KV_REST_API_URL`, `KV_REST_API_TOKEN` | Vercel, Production only | Optional, added by the Upstash integration, see [Check-in store](#check-in-store) |
| `BOOKINGS` | Vercel, Production only | Optional, see [Room bookings](#room-bookings) |
| `TERPSPACE_TERM` | Vercel, and a GitHub Actions variable | Optional, defaults to `202701` |

Don't set `TERPSPACE_FIXED_NOW`: it freezes the clock.

## Check-in store

Optional. It lets the database sleep while people use the site. Until it is set up, everything uses
the database.

1. Open [Upstash for Redis on the Vercel Marketplace](https://vercel.com/marketplace/upstash/upstash-kv)
   and tap **Install**.
2. Choose the **Free** plan and the region nearest to Ohio. If it offers
   eviction, leave that off.
3. Connect it to the `terpspace` project. Tick **Production** only, and leave any prefix empty. This
   adds `KV_REST_API_URL` and `KV_REST_API_TOKEN` to the project by itself, with a few others that
   TerpSpace doesn't use.
4. In **Deployments**, redeploy the newest one.
5. Open a room page. It should show a student count, not "Student count unavailable".

Check-ins made before the switch aren't moved. To go back, disconnect the store and redeploy.

## Notifications

1. Make a random value of 32 or more letters and digits with a password manager.
2. In Vercel, open the project's **Settings, Environment Variables** and add it as `CRON_SECRET`, for
   **Production** only, marked sensitive. Keep it out of the repository and chats.
3. Redeploy. The Favorites page now offers notifications.

Vercel sends the value with each scheduled run, so nobody else can start one. The key that signs
alerts is derived from it. Changing it later stops alerts for everyone until they turn them off and
on again. To stop all alerts, delete the variable and redeploy.

Each run wakes the database for about 5 minutes, or roughly 20 of the 100 free compute hours a month
at the smallest size.

## Snow days and other closures

The site only knows closures that are in the calendar. To mark another one, in a phone browser too:

1. Open [Close or reopen a day](https://github.com/IneshB/terpspace/actions/workflows/closed-day.yml) on
   GitHub and tap **Run workflow**. A bookmark helps.
2. Leave **close** selected. For the day, type `today`, `tomorrow` or a date like `2027-02-10`. The reason
   is shown to visitors.
3. Tap the green **Run workflow** and wait for the tick.

That day then lists no free rooms, takes no check-ins and sends no alerts, and says the university is
closed. During the day it reaches the site within about an hour. One set overnight shows by about
7:30 AM. To make it faster, open the project's **Schedules** in Vercel, select
`favorite-room-alerts` and choose **Run Schedule**: the site follows within 10 minutes.

To undo it, run it again with **reopen** and the same day. Daily refreshes keep closed days. The list of
closed days appears in the run's summary, which is public like the repository.

## Usage totals

The site counts searches in daily totals. To read them, in a phone browser too:

1. In Vercel, open **Storage**, the database, then **Open in Neon**.
2. Open **SQL Editor**, paste `SELECT * FROM usage_report;` and run it.

With the check-in store, new totals appear here after the next alert run, so by 7 AM for searches made
at night.

It lists each total for the last 7 days and for all time. For one row per day, use
`SELECT * FROM usage_counts ORDER BY day DESC, measure, label;`. Opening the room list counts as a
search, and your own visits are included.

## Room bookings

The import from 25Live is off. No published rule was found that allows or forbids automated reading,
so ask the university first. Then add an environment variable in Vercel, for **Production** only, and
redeploy:

- `BOOKINGS` set to `on` imports the next two weeks with each daily refresh, in three requests.
- `BOOKINGS` set to `off` deletes the stored bookings at the next refresh and stops importing.

To apply a change at once, run `daily-refresh` under **Schedules** in Vercel, at least 3 hours after the
last refresh. A failed or doubtful import fails the run and keeps the last good bookings.

## Security settings

These can only be changed by the account owner.

**Vercel firewall.** Limits how fast one address can call the API. In the project, open **Firewall,
Configure, New Rule**. If **Request Path** starts with `/api/`, then **Rate Limit**: fixed window,
60 seconds, 1,000 requests, key **IP**, action 429. Save, then **Review Changes, Publish**. Keep the
number high: campus Wi-Fi can put many students behind one address, and each open page makes about
2 requests a minute. The free plan allows one such rule.

**A database login with fewer rights.** The Neon integration gives the API the owner's login. To use
one that can only read the schedule, change check-ins and notification sign-ups, and add to the usage totals:

1. In the Neon console, open **SQL Editor**, paste `scripts/api-role.sql` with your own long random
   password of letters and digits, and run it. Don't save the password in the repository.
2. Copy the **pooled** connection string and replace its user with `terpspace_api` and its password
   with yours.
3. Add it in Vercel as `API_DATABASE_URL`, Production only, marked sensitive. Redeploy and check
   that rooms still load.

**GitHub.** In **Settings, Advanced Security**, turn on Dependabot alerts and security updates. In
**Settings, Rules**, add a ruleset for `main` that blocks deletion and force pushes.

**Accounts.** Use two-factor sign-in on GitHub, Vercel, Neon and Upstash. A GitHub login can publish to the
live site.

## Hosting somewhere else

`backend/Dockerfile` runs the API on any container host. Building the image hasn't been tested. If
the API and website have different addresses, set `NEXT_PUBLIC_API_BASE_URL` for the website build
and `TERPSPACE_CORS_ORIGINS` on the API.

## New term

1. Add the term's dates and exceptions to `backend/app/data/calendar.json` from the
   [Provost calendar](https://provost.umd.edu/calendar).
2. Recheck `backend/app/data/hours.json` against its source pages.
3. Set `TERPSPACE_TERM` in Vercel and GitHub, run the refresh, then redeploy.
