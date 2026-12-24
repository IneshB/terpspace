# Data sources

Observed on 24 December 2026 for semester `202701` (Spring 2027).

## Summary

| Need | Source | Used for |
|---|---|---|
| Sections, meeting times, rooms | [umd.io API](https://api.umd.io/v1) | Primary source |
| Building coordinates | umd.io `/map/buildings` | Names and coordinates |
| Dates of sections that don't run all term | [Registrar non-standard dates](https://registrar.umd.edu/non-standard-dates) | Half-semester and 12-week classes |
| Term dates, break, finals | [Provost calendar](https://provost.umd.edu/calendar), matched against the [academic catalog](https://academiccatalog.umd.edu/about-university/academic-calendar/semester-calendar/) | `backend/app/data/calendar.json` |
| Classroom hours | [Registrar event guidelines (2/2025)](https://registrar.umd.edu/sites/default/files/2025-03/event-reservations-in-GPCs-guidelines.pdf), [Provost classroom page](https://provost.umd.edu/resources/classroom-search), [ESJ page](https://provost.umd.edu/resources/esj) | `backend/app/data/hours.json` |
| Second opinion | [Jupiterp API](https://api.jupiterp.com) | Cross-check only, never stored |

## umd.io

`beta.umd.io` is documentation; the API is at `https://api.umd.io/v1`. No key is needed. The
documentation doesn't state a rate limit. Data is scraped by umd.io from Testudo.

- `GET /courses/sections?semester=202701&per_page=100&page=N` returned 7,693 sections over 77
  pages. `X-Total-Count` gives the total, which is how a partial fetch is detected.
- Fields used: `section_id`, `course`, `semester`, and per meeting `days`, `start_time`,
  `end_time`, `building`, `room`, `classtype`. Instructor names and seat counts are ignored.
- One section can have several meeting patterns, each its own entry.
- `classtype` is blank, `Discussion` or `Lab`. Online meetings have room `ONLINE` and no building.
- Days look like `MWF`, `TuTh` or `TBA`; times look like `10:00am`.
- `GET /map/buildings` returned 421 entries, 108 with a code.

**Missing:** meeting start and end dates, building hours, capacity, room features, and any
"last scraped" time. Responses allow caching for 24 hours, so data can trail Testudo by a day or
more.

### Building codes

Some codes used in the schedule aren't on umd.io's map. Five are resolved by hand in
`backend/app/data/buildings.json`, each with its evidence. The rest stay unresolved, and their
rooms are not listed.

## Registrar non-standard dates

The Spring 2027 page was dated 12/02/26 and listed 497 sections. 352 match a umd.io section, and
188 of those have a real room. It is an HTML page, so the parser rejects any layout it doesn't
recognize. If the page is unavailable, ingestion continues and keeps the dates it already had.

## Jupiterp

Marked pre-release, and `/sections` documents no term filter, so it isn't suitable as the main
source. All 6,258 sections with room meetings in both sources matched exactly. Six more were only
in umd.io. Both read Testudo, so agreement shows correct parsing, not that Testudo is right.

Run it with `uv run python -m app.cli crosscheck`.

## Which rooms are listed

A room is listed unless it has a hold reason:

| Reason | Meaning | Rooms |
|---|---|---|
| (listed) | | 562 |
| `lab_only` | Only used for labs | 102 |
| `unverified_location` | Building code can't be matched to a campus building | 24 |
| `off_campus` | Shady Grove or DC sites | 23 |
| `residence_hall` | In a residence hall | 6 |
| `incomplete_schedule` | Has a class with no published time, so its gaps mean nothing | 4 |

A further 291 class meetings have a time but no room yet. Each will take up some room once it is
assigned, so results before the semester are likely to change.

## Hours

- The registrar says general purpose classrooms (GPCs) are unlocked 7 AM to 10 PM on weekdays,
  and on weekends only for approved events. The Provost's page lists weekends and university
  holidays as closed.
- Cambridge Community Center is 7 AM to 4 PM on weekdays. ESJ publishes 7 AM to 10 PM on weekdays.
- 25Live marks which rooms are GPCs, but TerpSpace doesn't use that yet. For every other
  building the hours are therefore applied as a general limit and labelled as not confirmed.

## Can students study in an empty classroom?

**Unverified.** No clear rule was found. ESJ's guidelines say GPCs "are used for class
instruction, study, or other like activity", but that text is about what can be booked. The site
says so rather than implying permission.

## Refresh

Once a day, with at most four requests at a time and retries with backoff. A refresh is rejected,
leaving existing data in place, if the section count doesn't match `X-Total-Count`, if more than
5% of meetings can't be read, or if meetings drop by more than 20%.

## Club and department bookings

Researched on December 24, 2026. The import is built and tested but **off**.

- **Rules for student groups:** the [Stamp](https://stamp.umd.edu/host_event/how_reserve_space) lets
  them book classrooms while classes are in session, 5 to 10 PM on weekdays and 8 AM to 10 PM on
  weekends.
- **Stamp eCalendar** (`ecalendar.umd.edu`) returned an error page to every automated visit, so it
  isn't used.
- **25Live** (`25live.collegenet.com/pro/umd`) is the classroom booking system. Its guest view opens
  without a login and includes student group bookings. No terms and no `robots.txt` were found that
  allow or forbid automated reading. Because nothing says either way, the scheduled import stays off
  until the university agrees.
- **What is requested:** one room list and one request per week of bookings, in the "minimal" form
  that leaves out event names and people. Only room, start and end are stored. Cancelled bookings
  are ignored.
- **Coverage:** 327 of the 562 listed rooms. The rest are always shown as not checked.
- **Comparison, February 1 to 14, 2027:** 12,385 of 12,403 known classes were in 25Live too. For
  Wednesday, February 3, it removed 28 of 303 rooms free at 10:30 AM and 30 of 463 at 6:30 PM.
- **Safety:** an import is refused if it has no bookings, loses more than 10% of the rooms, or holds
  fewer than 90% of the known classes. The previous bookings then stay.

## Map

Map pictures come from OpenStreetMap's own tile servers under their
[usage policy](https://operations.osmfoundation.org/policies/tiles/): with attribution, normal
browser caching and no bulk loading. Building positions come from umd.io.

## Final exams and room features

Checked on December 24, 2026. Neither is imported.

- **Final exams:** Testudo's [exam page](https://app.testudo.umd.edu/soc/exam/202701) says the Spring
  2027 schedule isn't available until mid-semester. The Fall 2026 pages list a day, time and room per
  section, so an import should be possible once Spring is published. Until then finals week has no
  answer.
- **Room features:** the Provost and Registrar publish seats and classroom technology only through
  25Live, so this waits for the same permission as bookings. No source for outlets was found.

## Not covered

Final exams, maintenance and temporary closures aren't in any of these sources.

## Check against Testudo

On 24 December 2026, 20 listed rooms (six chosen, 14 random) were compared with Testudo's Schedule
of Classes pages for the 214 courses that use them. All 868 weekly slots matched on section, room,
day and time. The check covers courses already linked to those rooms, so it would not find a course
missing from umd.io altogether.
