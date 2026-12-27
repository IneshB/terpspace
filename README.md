# TerpSpace

TerpSpace helps University of Maryland, College Park students find classrooms that are scheduled
to be free, now or at a time they choose.

Published class schedules are turned into a timeline for each room, then checked against the
academic calendar and published classroom hours. The site always says "scheduled free", because a
gap in the timetable doesn't mean a room is empty, unlocked or open to you.

This is an independent student project. It is not affiliated with or endorsed by the University of
Maryland.

**Live site:** <https://terpspace-two.vercel.app>, with real Spring 2027 data that refreshes daily.
Before classes start on January 27, 2027, pick a date in the term to see rooms.

## Screenshots

Real Spring 2027 schedule data, with the clock set to Wednesday, February 3, 2027. The student
counts are samples added for the pictures.

| Find a room | Room page |
|---|---|
| ![Room list on a phone](docs/images/home-phone.png) | ![Room timeline on a phone](docs/images/room-phone.png) |

![Room list on a computer](docs/images/home-desktop.png)

![Room page on a computer](docs/images/room-desktop.png)

| Campus map | Favorites |
|---|---|
| ![Campus map on a phone](docs/images/map-phone.png) | ![Favorite rooms on a phone](docs/images/favorites-phone.png) |

![Campus map on a computer](docs/images/map-desktop.png)

## Features

- Rooms scheduled free now, longest first, with search and filters for building and length
- The same search for any date and time in the term
- A "May not be usable" label on rooms that look like labs or department rooms, which are listed last
- A page per room with its day timeline, weekly classes and access hours
- A campus map with free-room counts, linked to a building list
- Favorite rooms, saved in your browser
- Optional notifications shortly before a favorite room is scheduled free, with a
  minimum length you choose
- Check-ins: say which room you're in, and see how many students are in each free room
- Can be added to a phone's home screen and opened like an app
- Distance sorting that keeps your location in the browser
- Clear answers for snow days, spring break, finals, weekends and dates outside the term, instead of guesses
- Notices when data is old, incomplete or demo data

## Check-ins

Open a room that is scheduled free and choose **I'm in this room**. No account is needed.

- **One room at a time.** Each browser has one check-in, enforced where they are stored.
  Checking in somewhere else moves you.
- **It ends** when you leave, after two hours, or when the room's free time ends, whichever is
  first.
- **It never affects availability.** Counts come from their own endpoint and are stored apart from the schedule. "Scheduled
  free" still comes only from the class schedule.
- **You have to be nearby.** The browser compares your location with the building's map point and
  allows 150 metres, plus up to 100 for an unsure reading. Readings vaguer than 200 metres don't
  count. The location is never sent or saved. Leaving doesn't need it.
- **Counts are self-reported.** Zero doesn't mean a room is empty. Someone using two browsers, or
  clearing site data, can be counted twice. The location check runs on the student's own device, so
  it stops casual fakes, but not someone who fakes a location or calls the API directly. The server
  limits new check-ins per network to 30 per room and 300 in total each hour.

## Notifications

Star some rooms, open **Favorites** and choose **Turn on**. On an iPhone this only works after adding
TerpSpace to the home screen and opening it from there. It is on for the live site. On your
own copy, set `CRON_SECRET` as described in the [deployment guide](docs/deployment.md#notifications).

- **When:** a job runs every 30 minutes from 7 AM to 10 PM. It announces favorite rooms whose class
  ends within about 45 minutes, if they are then scheduled free long enough. You choose how long,
  from 30 minutes to 2 hours, and it starts at 45 minutes. Several rooms share one notification.
- **What it's based on:** the class schedule, and each alert says so. Check-ins never cause one.
- **Turning it off:** the same page. The browser's address and room list are deleted right away, or
  after 120 days without a visit.

## Club and department bookings

A class schedule doesn't show that a club booked a room. The university's booking system, 25Live, has
a guest view that does. TerpSpace can import it, but the import is **switched off** until the
university confirms that automated reading is welcome. While it is off, the site says bookings
aren't checked.

When it is on, booked rooms show as "Booked" and never as free. Only room and times are requested
and stored, never event names or people. It covers the next two weeks for 327 of the 562 listed
rooms. Details are in [docs/data-sources.md](docs/data-sources.md#club-and-department-bookings).

Students can't report a room as taken, because someone could do that to keep it for themselves.

## Use it like an app

<img src="docs/images/app-icon.png" alt="TerpSpace app icon" width="96">

<img src="docs/images/install-tip.png" alt="Tip showing how to add TerpSpace to the home screen" width="300">

On a phone, the site shows a small tip that explains this once and stays closed after you close it:

- **iPhone:** tap Share, then Add to Home Screen.
- **Android:** open the browser menu, then tap Add to Home screen or Install app.

It then has its own icon and opens without browser bars. This needs an HTTPS address. It still needs
a connection, because nothing is saved for offline use: an old copy could show a room as free when it
isn't. On an iPhone, the installed app and Safari keep separate data, so someone who checks in
from both is counted twice.

## How it works

```mermaid
flowchart LR
  umdio[umd.io API<br/>sections, rooms, buildings] --> ingest
  registrar[UMD registrar<br/>half-semester dates] --> ingest
  curated[Curated files<br/>calendar, hours, codes] --> ingest
  ingest[Ingestion<br/>validate, normalize, upsert] --> db[(PostgreSQL)]
  db --> engine[Availability engine]
  engine --> api[FastAPI]
  api --> web[Next.js site]
  web -- check-ins --> api
  api <-. check-ins, schedule copy .-> store[(Upstash Redis<br/>optional)]
  live25[25Live bookings<br/>off by default] -.-> ingest
  api -- alerts --> phones[Browser push services]
  osm[OpenStreetMap tiles] --> web
  jupiterp[Jupiterp API] -. cross-check .-> db
```

- **Ingestion** fetches and checks everything before writing, in one transaction. Partial, empty or
  sharply smaller responses are rejected and the previous schedule stays.
- **The engine** (`backend/app/availability/engine.py`) is pure functions. It splits a day into
  half-open segments, so the timeline and the "free now" answer always agree.
- **The API** answers from a copy of the term's schedule and never calls upstream sources. During the
  day a new import reaches every visitor within about 45 minutes.
- **The optional store** holds check-ins and the schedule copy, so open pages don't keep the database
  awake. Without it, both come from PostgreSQL. If it fails, rooms still load and student counts are
  shown as unavailable.

| Part | Built with |
|---|---|
| Frontend | Next.js, React, TypeScript, Tailwind CSS, Leaflet, Lucide |
| Backend | Python 3.12, FastAPI, Pydantic, SQLAlchemy, Alembic |
| Database | PostgreSQL 16 |
| Tests | Pytest, Vitest, Playwright, axe |

## Run it locally

You need [uv](https://docs.astral.sh/uv/), Node.js 22 and PostgreSQL 16. Docker is the easiest way
to get PostgreSQL:

```bash
docker compose up -d db
```

Without Docker, create a `terpspace` role and database yourself, and set `DATABASE_URL` in `.env`
(see `.env.example`).

```bash
cd backend
uv sync
uv run alembic upgrade head
uv run python -m app.cli seed-demo      # or: ingest, for the full live schedule
uv run uvicorn app.main:app --reload    # API docs at http://localhost:8000/api/docs
```

```bash
cd frontend
npm ci
npm run dev                             # http://localhost:3000
```

Before the term starts, "now" has no classes to check. Pick a date from January 27, 2027, or set
`TERPSPACE_FIXED_NOW=2027-02-03T10:30` in `.env` to pin the API's clock during development.

### Demo mode

`seed-demo` loads a saved excerpt of real data for six buildings. It needs no network or API keys,
and the site labels it as demo data. It refuses to overwrite a live schedule.

### Commands

Run these in `backend/`:

| Command | What it does |
|---|---|
| `uv run python -m app.cli ingest` | Refresh from umd.io. Safe to repeat. |
| `uv run python -m app.cli bookings` | Import room bookings. `--clear` deletes them. See the note above first. |
| `uv run python -m app.cli close-day tomorrow --reason "Snow day"` | Mark a day as closed. `reopen-day` undoes it |
| `uv run python -m app.cli seed-demo` | Load demo data |
| `uv run python -m app.cli crosscheck` | Compare stored meetings with Jupiterp |
| `uv run python -m scripts.build_demo_fixture` | Rebuild the demo file from live data |

### Configuration

| Variable | Used by | Meaning |
|---|---|---|
| `DATABASE_URL` | API, ingestion | PostgreSQL connection string |
| `TERPSPACE_TERM` | API, ingestion | Semester, `202701` for Spring 2027 |
| `TERPSPACE_CORS_ORIGINS` | API | Allowed website addresses, comma-separated |
| `TERPSPACE_STALE_AFTER_HOURS` | API | When to show the old-data notice |
| `CRON_SECRET` | API | Turns on notifications. A random value of 32 characters or more |
| `KV_REST_API_URL`, `KV_REST_API_TOKEN` | API | Optional: the Upstash Redis store. `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` work too |
| `BOOKINGS` | API | Optional: `on` imports room bookings with the daily refresh. See the note above first |
| `TERPSPACE_FIXED_NOW` | API | Development only: pin the clock |
| `NEXT_PUBLIC_API_BASE_URL` | Frontend | API address, if it isn't `localhost:8000` in development or the website's own address in production |

The live sources need no API keys. umd.io is the schedule provider; another can be added by
implementing `ScheduleProvider` in `backend/app/providers/base.py`.

## Tests

```bash
cd backend && uv run ruff check . && uv run pytest
cd frontend && npm run lint && npm run typecheck && npm test
cd frontend && npx playwright install chromium && npm run e2e
```

Tests use saved data and make no outside calls. Backend tests erase `terpspace_test`, and browser
tests use `terpspace_e2e`. Docker Compose creates both.

## Data quality

Checked on December 24, 2026. Details are in [docs/data-sources.md](docs/data-sources.md).

- All 7,693 Spring 2027 sections were imported, giving 562 listed rooms.
- 20 rooms were compared with Testudo's own pages: all 868 weekly class slots matched.
- All 6,258 sections that also have rooms in Jupiterp matched.

This shows the import is faithful to the published schedule. It doesn't show whether rooms are
empty in practice.

## Known limitations

- Exams and maintenance aren't in the data. Club and department bookings aren't either
  while that import is off, so a room shown as free can be booked. In one February week, 25Live had
  about 870 bookings in listed rooms that the class schedule doesn't show.
- Adding the site to a home screen, the map, favorites and turning on notifications have been tried on
  a real phone. A real alert and a real check-in haven't, because classes start on January 27. Alerts can arrive up to 15 minutes later than
  planned, which the timing allows for.
- 291 class meetings had no room assigned yet, so results will change before the term.
- Hours are published for ESJ and Cambridge Community Center. Every other building uses the
  general classroom hours, labelled as unconfirmed.
- Student counts can be wrong or faked, as described under Check-ins. A change someone else makes can
  take up to 45 seconds to show.
- The Upstash store is tested against a stand-in and a local Redis server, not yet against Upstash.
- Which rooms are general purpose classrooms isn't public, so some listed rooms may belong to a
  department and be locked. The "May not be usable" label is a guess from the class schedule: at least
  half the weekly classes are labs, there are only one or two, or there are up to five and all from
  one subject. On December 27, 2026 that was 119 of 562 rooms. It can miss some and mark others
  wrongly.
- Seats and room features are shown as unknown.
- Weather closures aren't detected. The site owner marks them by hand, see
  [docs/deployment.md](docs/deployment.md#snow-days-and-other-closures).
- The check-in location check uses simulated locations in tests. Accuracy inside real buildings
  hasn't been measured.
- Phone layouts are tested in emulated Chromium, not in automated tests on
  real devices or Safari.

## Privacy and responsible use

- No accounts and no tracking. Location is optional and never leaves the browser.
- A check-in stores a hash of a random ID kept in the browser, the room and two times. The ID is
  made on the first check-in. Nothing links it to a name. Ended check-ins are deleted the next time
  anyone checks in, or by the daily refresh. With the optional store they are kept by Upstash, and
  deleted at the latest three hours after the last check-in on campus. Room counts are public, so a count of 1 shows that
  someone may be alone.
- To stop one person inventing a crowd, new check-ins are counted per network for up to an hour,
  under a keyed hash that can't be turned back into an address without the database password. The
  app never stores addresses itself. The hosting company handles them to deliver pages.
- Favorites stay in the browser. Safari on an iPhone or iPad can erase them after a week without a
  visit, so the first star there shows a tip to use the home screen app, which keeps its own list. If you turn on notifications, the server stores the list with the
  browser's push address and keys, not linked to a check-in or a name. Alerts pass through Apple,
  Google, Mozilla or Microsoft, encrypted so they can't read them.
- The map page loads pictures from OpenStreetMap, which sees your network address, this site's
  address and the area you view. Other pages contact nobody else.
- The site keeps daily totals of searches by hour, now or another time, size of the result, building
  picked and rooms added to favorites. These are separate counters, so they can't be joined into one
  visit. No IDs, addresses, locations or typed text are kept with them. To stop one network inflating
  them, it is counted for up to an hour in the same hashed way as check-ins. Browsers that send Global
  Privacy Control aren't counted. Only the site owner can see the totals. They show how often something
  was used, not how many people used it or whether a building is busy.
- Instructor names and enrolment numbers are not stored.
- No clear university rule was found on studying in empty classrooms. The site says this is
  unverified. Don't enter locked rooms, and leave if a class or staff need the space.

## Deployment

TerpSpace is set up to run as one Vercel project with a Neon database, on free plans. Follow
[docs/deployment.md](docs/deployment.md) step by step.

## Roadmap

Not built yet:

- **Club and department bookings:** switch on the import once the university agrees.
- **Room details:** 25Live lists seats and technology, so this waits for the same permission.
- **Final exams:** import the exam schedule so finals week can be answered. The university publishes it on
  Testudo around the middle of the semester.
- **Reliability estimates:** only after enough data exists to test them offline. Until then no
  probability is shown.

## License

[MIT](LICENSE)
