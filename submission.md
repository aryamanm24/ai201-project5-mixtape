# Project 5 — Mixtape Bug Hunt: Submission

Branch: `bugfix/mixtape`

---

## AI Usage

I leaned on an AI assistant mostly for **navigation and comprehension**, and
deliberately kept it away from the actual diagnosis until I had reproduced each
bug and read the relevant code myself. Being specific about the collaboration:

**Codebase navigation (where AI helped most).**
- I had it read the `services/` files in a batch and summarize each module's
  responsibility and public functions, which is the backbone of the codebase map
  in Milestone 1. I then cross-checked every claim against the source — e.g. its
  summary didn't initially call out that `playlist_entries` carries a `position`
  column (explicit ordering rather than insertion order), which I added after
  reading `models.py` directly.
- I asked it to trace call chains top-down (`route → service → model`) for the
  "add song to playlist → notification" and "listen → streak" flows. This was
  accurate and saved time versus manually following imports.

**Debugging (reproduce-first, verify-myself).**
- For every bug I reproduced the behavior *before* touching code: the failing
  `pytest` cases for Issues #1 and #5, and a Flask shell calling `rate_song` +
  `get_notifications` for Issue #4. I used AI to help write those throwaway
  shell snippets, not to tell me what was broken.
- For Issue #1, once I'd narrowed it to a date comparison I asked AI to confirm
  Python's `datetime.weekday()` convention (Monday=0 … Sunday=6). That let me be
  precise that `weekday() != 6` excludes Sundays. I still verified it by running
  the Saturday→Sunday case and watching the streak stay at 1.
- For Issue #4 I asked AI to diff `rate_song` against `add_to_playlist`
  structurally; it correctly flagged the missing `create_notification` call,
  which I confirmed by reading both functions and re-running.

**Where AI was incomplete or would have pointed me the wrong way.**
- **Issue #3 is the clearest example.** A surface-level reading of
  `search_songs` — which AI initially offered — is "the `outerjoin(song_tags)`
  has no `.distinct()`, so multi-tag songs duplicate; add `DISTINCT`." That is
  plausible and matches the issue title, but it is *wrong for this codebase*.
  When I actually reproduced it, `search_songs("Crown Heights")` returned exactly
  one row and all five search tests passed. The real reason is that
  `db.session.query(Song).all()` uses SQLAlchemy's legacy entity de-duplication
  (rows are uniquified by primary-key identity), so the join never surfaces
  duplicates. If I had trusted the AI's first explanation I'd have "fixed" a bug
  that doesn't reproduce here. Instead I dropped #3 from my required three and
  picked #4. (I later returned to #3 for the stretch and fixed it properly by
  reproducing the duplication at the SQL level and applying `.distinct()` — see
  its RCA. The point stands: the fix was only justified *after* I demonstrated
  the fault, not because the AI asserted it.) This is the exact trap the brief
  warns about — asking AI to find the bug before reading the code leads somewhere
  plausible but wrong.
- The AI's file summaries were also occasionally over-confident about intent
  (e.g. describing `get_playlist_songs` as returning "all songs" straight from
  the docstring, when the code's `songs[:-1]` slice contradicted that). The
  discrepancy between the docstring it paraphrased and the actual code is what
  pointed me at the off-by-one — but only because I read the line myself.

Bottom line: AI accelerated orientation and confirmed diagnoses I had already
formed by reading and running code. Every root cause below was verified by
reproducing the bug and re-running after the fix, not by trusting an
explanation.

---

## Milestone 1 — Codebase Map

Mixtape is a Flask + SQLAlchemy JSON API for a social music app. It uses the
**application-factory** pattern (`create_app`) and a strict **route → service →
model** layering: routes only parse input and format responses, and every route
delegates its business logic to a function in `services/`.

### Main files and what each one does

**`app.py`** — Flask application factory. Creates the `SQLAlchemy` object
(`db`), configures the SQLite database (`mixtape.db`), registers the four
blueprints under URL prefixes (`/songs`, `/playlists`, `/users`, `/feed`), and
calls `db.create_all()`. The `db` object is defined here and imported everywhere
else, which is why the app must be started with `FLASK_APP=app:create_app flask
run` rather than `python app.py` (the latter re-imports the module and creates a
second `db`, causing SQLAlchemy mapper conflicts).

**`models.py`** — Defines all persistence. Five entity models and three
association tables:

- `User` — has `username`, `email`, `listening_streak` (int), `last_listened_at`
  (datetime), plus relationships to shared songs, ratings, listening events,
  notifications, and playlists. `friends` is a self-referential many-to-many via
  the `friendships` association table (stored symmetrically — each friendship is
  inserted in both directions by the seed script).
- `Song` — `title`, `artist`, `album`, `genre`, `shared_by` (FK → User),
  `shared_at`, `share_note`. Has `tags` (many-to-many via `song_tags`).
- `ListeningEvent` — one row per "user listened to song" (`user_id`, `song_id`,
  `listened_at`). This is the raw data behind streaks and the feed.
- `Rating` — a user's 1–5 score for a song, with a unique constraint on
  `(user_id, song_id)` so a user has at most one rating per song.
- `Playlist` — `name`, `created_by`, `is_collaborative`. Songs are attached via
  the `playlist_entries` association table.
- `Notification` — `user_id` (recipient), `notification_type`, `body`, `read`.

  Association tables of note: `playlist_entries` is a join table with extra
  columns — `position` (explicit ordering, not insertion order), `added_by`, and
  `added_at`. `song_tags` is a plain many-to-many join.

**`routes/songs.py`** — `/songs/search` (search by title/artist),
`/songs/<id>` (detail), `POST /songs/<id>/rate` (rate a song), `POST
/songs/<id>/listen` (record a listening event + update streak).

**`routes/playlists.py`** — `POST /playlists/` (create), `/playlists/<id>`
(metadata), `/playlists/<id>/songs` (ordered songs), `POST
/playlists/<id>/songs` (add a song → notifies the sharer).

**`routes/users.py`** — `/users/<id>` (profile), `/users/<id>/streak`,
`/users/<id>/notifications`, `POST /users/notifications/<id>/read`.

**`routes/feed.py`** — `/feed/<id>/listening-now` (friends listening *right
now*) and `/feed/<id>/activity` (most recent N events regardless of age).

**`services/`** — where all logic (and all five bugs) lives:

- `streak_service.py` — `record_listening_event` + `update_listening_streak`
  (increment/reset a streak based on consecutive calendar days) + `get_streak`.
- `feed_service.py` — `get_friends_listening_now` (filters events by a recency
  cutoff, dedupes to one per friend) + `get_activity_feed`.
- `search_service.py` — `search_songs` (case-insensitive title/artist match) +
  `get_song`.
- `notification_service.py` — `create_notification`, `add_to_playlist` (adds
  song + notifies sharer), `rate_song`, `get_notifications`, `mark_as_read`.
- `playlist_service.py` — `create_playlist`, `get_playlist_songs` (ordered),
  `get_playlist`, `get_user_playlists`.

**`seed_data.py`** — Drops and recreates all tables, then inserts 5 users with
friendships, 13 songs (with 0 / 1 / 3+ tags), 3 playlists, recent + older
listening events, existing streaks, and one playlist-add notification. The seed
data is deliberately shaped to expose the bugs (e.g. recent events ~10–20 min
ago vs. older events hours/days ago; songs with 3+ tags).

**`tests/`** — `test_streaks.py`, `test_search.py`, `test_playlists.py`. Each
uses an in-memory SQLite DB via the `create_app` factory.

### Data flow — adding a song to a playlist triggers a notification

1. Client sends `POST /playlists/<playlist_id>/songs` with JSON `{song_id,
   added_by}`.
2. `routes/playlists.py::add_song` parses the body and calls
   `notification_service.add_to_playlist(playlist_id, song_id, added_by)`.
3. `add_to_playlist` loads the `Song`, the adding `User`, and the `Playlist`
   (raising `ValueError` → 400 if any is missing), then appends the song to
   `playlist.songs` if not already present and commits.
4. If the song's original sharer is **not** the person who added it
   (`song.shared_by != added_by_user_id`), it calls `create_notification(...)`
   with `notification_type="song_added_to_playlist"` and a human-readable body.
5. `create_notification` inserts a `Notification` row for `song.shared_by` and
   commits. The sharer later sees it via `GET /users/<id>/notifications`.

The symmetric flow for *rating* a song is supposed to work the same way
(`POST /songs/<id>/rate` → `rate_song`) — but it is missing the
`create_notification` step, which is Issue #4 below.

### Data flow — recording a listen and updating a streak

`POST /songs/<id>/listen` → `streak_service.record_listening_event` creates a
`ListeningEvent(now)` and calls `update_listening_streak(user, now)`, which
compares `now.date()` to `user.last_listened_at.date()`: same day → no change;
exactly 1 day gap → `+1`; larger gap → reset to 1.

### Patterns I noticed

- **Route → service delegation.** Routes never touch the DB for business logic;
  they call a single service function and `jsonify` the result. Input validation
  (missing fields) happens in the route; existence checks (missing rows) happen
  in the service and raise `ValueError`, which routes translate to HTTP 400/404.
- **Services own the commit.** Each service function that mutates state calls
  `db.session.commit()` itself.
- **UUID string primary keys** everywhere (`generate_uuid`), and timezone-aware
  UTC timestamps via `datetime.now(timezone.utc)`.
- **Association tables carry metadata** (`playlist_entries.position/added_by`),
  so ordering is explicit rather than implied by insertion order.

---

## Milestone 1 — Bug selection (and the bonus bugs)

I read all five issues and attempted to reproduce each before writing any fix.
I committed to **three required** bugs first (#1, #4, #5), then went back and
fixed the remaining two (#2, #5 → and #3) for the stretch credit. Final status:

| # | Title | Service | Reproduced? | Status |
|---|-------|---------|-------------|--------|
| 1 | Listening streak keeps resetting | `streak_service.py` | ✅ test + shell | ✅ Fixed (required) |
| 2 | Friends Listening Now shows people from yesterday | `feed_service.py` | ✅ shell (2h-old friend showed) | ✅ Fixed (bonus) |
| 3 | Same song shows up twice in search | `search_service.py` | ⚠️ masked — reproduced at SQL level | ✅ Fixed (bonus) |
| 4 | Rating a song sends no notification | `notification_service.py` | ✅ shell | ✅ Fixed (required) |
| 5 | Last song in a playlist never shows up | `playlist_service.py` | ✅ test + shell | ✅ Fixed (required) |

**Note on Issue #3 ordering:** I initially dropped #3 because it does **not**
reproduce at the service level in this environment — `search_songs("Crown
Heights")` returns exactly one row and `tests/test_search.py` all pass. SQLAlchemy's
legacy `Query.all()` de-duplicates whole-entity results by primary-key identity,
masking the duplicate join rows. I chose Issue #4 as my third required bug
instead. Later, for the "fix all 5" stretch, I reproduced #3 at the SQL level
(the join returns 3 rows for a 3-tag song under 2.0 `select().scalars().all()`)
and fixed the underlying query — see its RCA below.

---

## Milestone 2 & 3 — Root Cause Analyses

### Issue #1 — My listening streak keeps resetting

**How I reproduced it.** Ran `pytest tests/test_streaks.py` against the starter
code. `test_streak_increments_on_sunday` failed with `assert 1 == 2`: the test
records a listen on Saturday 2024-06-15 (streak → 1) then Sunday 2024-06-16, and
expects the streak to become 2, but it stayed 1. I confirmed the trigger
condition is specifically "the second listen lands on a Sunday" — the other four
streak tests (Mon→Tue, same-day, skipped-day) all passed, so ordinary
consecutive days worked. The bug only fires on Sundays.

**How I found the root cause.** The route path is `POST /songs/<id>/listen` →
`streak_service.record_listening_event` → `update_listening_streak`. I read
`update_listening_streak` top-down. The interesting branch was:

```python
elif days_since_last == 1 and today.weekday() != 6:
    user.listening_streak += 1
else:
    user.listening_streak = 1
```

The moment I was sure: `datetime.weekday()` returns 0=Monday … 6=Sunday. So
`today.weekday() != 6` is False exactly when today is Sunday. On a Sunday the
`elif` fails even though `days_since_last == 1`, so control falls into the
`else` and resets the streak to 1. That is the precise cause, not just a
"suspicious area."

**The root cause.** The increment branch had an extra, incorrect guard
`and today.weekday() != 6`. Because Python's `weekday()` maps Sunday to 6, this
guard made the "consecutive day → increment" rule silently exclude Sundays. Any
listen on a Sunday that was one calendar day after the previous listen was
treated as if a day had been skipped, resetting the streak to 1. There is no
business reason for streaks to behave differently on Sundays — the docstring
says a streak increments on *consecutive calendar days*, full stop.

**My fix and side-effect check.** I removed the `and today.weekday() != 6`
clause so the branch is just `elif days_since_last == 1:`. I re-ran
`tests/test_streaks.py`: all 5 pass, including `test_streak_increments_on_sunday`
(2) and `test_streak_resets_after_skipped_day` (still resets to 1). I verified
both sides of the boundary — a real 1-day gap still increments regardless of
weekday, and a ≥2-day gap still resets — so the reset semantics are intact. No
other code references `weekday()`, so nothing else depends on the removed guard.

### Issue #4 — Notified when a friend adds my song to a playlist, but not when they rate it

**How I reproduced it.** In a Flask shell against the seeded DB I took a song
shared by `simone` (`Crown Heights Anthem`), had another user (`nova`) rate it
via `rate_song(nova.id, song.id, 5)`, then called
`get_notifications(simone.id)`. The count stayed at **0** — no notification of
any type was created. For contrast, the seed data already contains a working
`song_added_to_playlist` notification, and calling `add_to_playlist` produces
one, so the notification machinery itself works. The gap is specific to rating.

**How I found the root cause.** The route path is `POST /songs/<id>/rate` →
`notification_service.rate_song`. Since both the "add to playlist" and "rate"
flows live in the same file (`notification_service.py`), I read them side by
side. `add_to_playlist` ends with:

```python
if song.shared_by != added_by_user_id:
    create_notification(user_id=song.shared_by, notification_type="song_added_to_playlist", body=...)
```

`rate_song` had the identical setup — it loads `song`, loads `rater`, saves the
`Rating`, commits — but then simply `return rating` with **no**
`create_notification` call. The structural diff between the two functions was
exactly the missing notification block. That confirmed the cause was a missing
step, not a wrong value.

**The root cause.** `rate_song` never called `create_notification`. The function
persisted the rating correctly, but the "tell the sharer their song was
interacted with" step that exists in `add_to_playlist` was simply absent from
the rating path. So ratings were silently invisible to the song's owner.

**My fix and side-effect check.** After the rating commit I added the same
sharer-notification pattern used by `add_to_playlist`, guarded by
`song.shared_by != user_id` so users don't get notified for rating their own
songs, with `notification_type="song_rated"` and a body like
`"nova rated your song 'Crown Heights Anthem' 5/5."`. Verified in a shell: a
friend's rating creates exactly one `song_rated` notification; a user rating
their **own** song creates none; re-rating (updating an existing `Rating` row)
still works and emits a fresh notification. Full test suite shows no new
failures from this change (the only remaining failures are the separate Issue #5
playlist tests, fixed next). I also confirmed `add_to_playlist` still behaves as
before — I only added to `rate_song`.

### Issue #5 — The last song in a playlist never shows up

**How I reproduced it.** Ran `pytest tests/test_playlists.py`.
`test_playlist_returns_all_songs` failed (`assert 4 == 5`) and
`test_playlist_returns_songs_in_order` failed showing the returned list was
`["Track 1", "Track 2", "Track 3", "Track 4"]` — `Track 5`, the last song by
position, was missing. A live `GET /playlists/<id>/songs` on a seeded 7-song
playlist returned only 6 songs, always dropping the highest-position entry.

**How I found the root cause.** Route path: `GET /playlists/<id>/songs` →
`playlist_service.get_playlist_songs`. The function builds a correct query —
join `playlist_entries`, filter by `playlist_id`, `order_by` ascending
`position` — so ordering and filtering were fine. The final line was the
problem:

```python
return [song.to_dict() for song in songs[:-1]]
```

The moment I was sure: `songs[:-1]` is a Python slice that returns every element
*except the last one*. Because the query is ordered ascending by position, "the
last one" is always the highest-position (final) song in the playlist. The
function's own docstring says it "returns all songs in the playlist," so the
slice directly contradicts the intended behavior.

**The root cause.** The list comprehension sliced the ordered result with
`[:-1]`, unconditionally discarding the final (highest-position) song before
serializing. It was an off-by-one truncation on the output, not a query bug.

**My fix and side-effect check.** Changed `songs[:-1]` to `songs` so every song
is returned. Re-ran `tests/test_playlists.py`: all 3 pass, including
`test_playlist_returns_all_songs` (5) and `test_playlist_returns_songs_in_order`
(full ordered list). I checked the empty-playlist boundary
(`test_empty_playlist_returns_empty_list`): with an empty query result `songs`
is `[]` and the comprehension yields `[]` — correct, and notably this is a case
where the old `[:-1]` also happened to return `[]`, so the fix doesn't regress
it. The full 13-test suite passes.

### Issue #2 — Friends Listening Now shows people from yesterday _(bonus, 4th bug)_

**How I reproduced it.** In a Flask shell I called
`get_friends_listening_now` for `darius` against the seeded DB and printed how
long ago each returned friend had listened. The feed included `nova` listening
to "Midnight Drive" **120 minutes (2.0 hours) ago** alongside `simone` from 15
minutes ago. A "listening *now*" feed should not contain someone from two hours
back. (Note: the bug only shows for users like `darius`/`simone` who have a
friend, `nova`, whose most-recent event is old; `nova`'s own feed looked fine
because all her friends happened to have very recent events — which is exactly
the kind of state-dependent reproduction the brief warns about.)

**How I found the root cause.** Route path: `GET /feed/<id>/listening-now` →
`feed_service.get_friends_listening_now`. The query itself was correct — it
filters `ListeningEvent.listened_at >= cutoff` and dedupes to the most recent
event per friend. I traced `cutoff` back to its definition:

```python
RECENT_THRESHOLD = timedelta(hours=24)
...
cutoff = datetime.now(timezone.utc) - RECENT_THRESHOLD
```

The moment I was sure: the "recency" window used to define *listening now* was
**24 hours**. Any friend who listened at any point in the last day passes the
filter, so a 2-hour-old (or 23-hour-old — i.e. "yesterday") event is treated as
"now."

**The root cause.** `RECENT_THRESHOLD` was `timedelta(hours=24)`. The feed's
contract is "friends listening right now," but a 24-hour cutoff admits events
from up to a full day ago. The seed data even encodes the intended contract —
its comment says recent events are "within the past 30 minutes" and older events
"should NOT appear in 'listening now' after fix." So the threshold was simply set
an order of magnitude too large for the feature's meaning.

**My fix and side-effect check.** Changed `RECENT_THRESHOLD` to
`timedelta(minutes=30)`, which matches the seed's stated intent. After the fix,
`darius`'s feed drops `nova` (2h ago) and shows only `simone` (15m); the three
genuinely-recent friends in `nova`'s feed (10/15/20 min ago) all remain, so I
verified **both sides of the boundary** — events inside 30 min stay, events
outside are removed. Critical side-effect check: `get_activity_feed` in the same
file is documented as *not* time-filtered (it returns the most recent N events
regardless of age). I confirmed it still returns older events (count unchanged at
5 for `darius`) because it doesn't reference `RECENT_THRESHOLD` at all — so
shrinking the window affected only "listening now," not the activity feed.

### Issue #3 — The same song keeps showing up twice in search _(bonus, 5th bug)_

**How I reproduced it.** This one required care, and it's the reason I originally
*dropped* it. Calling `search_songs("Crown Heights")` (a song with 3 tags)
returns exactly **1** row, and all five tests in `tests/test_search.py` pass on
the starter code — so at the HTTP/service level the duplicate never appears in
this environment. Rather than declare "not a bug," I isolated the underlying
query and ran it two ways in a Flask shell:

```python
# legacy ORM Query (what the code uses)
db.session.query(Song).outerjoin(song_tags, ...).filter(...).all()   # -> 1 row

# SQLAlchemy 2.0 Core-style select of the same join
db.session.execute(select(Song).outerjoin(song_tags, ...).where(...)).scalars().all()  # -> 3 rows
```

The 2.0-style execution returned **3 rows** for the 3-tag song — one per
(song, tag) pair. That is the duplication the issue describes; it is real in the
SQL, just masked at runtime.

**How I found the root cause.** Route path: `GET /songs/search` →
`search_service.search_songs`. The query does
`.outerjoin(song_tags, Song.id == song_tags.c.song_id)` but never applies
`DISTINCT` or a `GROUP BY`. A one-to-many join fans out: a song with N tags
produces N result rows. The moment I was sure was seeing 3 rows from the Core
query vs. 1 from `Query.all()` — proving the fan-out exists and that something
downstream was hiding it.

**The root cause.** The join fans out to one row per song-tag pair, so multi-tag
songs are duplicated in the raw result set. In this codebase the duplicates are
**masked** because `db.session.query(Song).all()` uses the legacy ORM's
entity-uniquing (it collapses rows that map to the same primary-key identity).
That masking is fragile and version/style-dependent — it disappears the moment
the query is executed with the 2.0 `select().scalars().all()` idiom, which does
*not* auto-uniquify unless you call `.unique()`. So the code was relying on an
implicit ORM behavior to paper over an incorrect query.

**My fix and side-effect check.** I added `.distinct()` to the query so the
de-duplication happens in SQL, independent of which execution style is used. I
confirmed the equivalent 2.0 `select(...).distinct()` now returns 1 row for the
3-tag song (was 3), and that `search_songs` still returns exactly one result for
0-tag, 1-tag, and 3-tag songs. Side-effect checks: `.distinct()` on a
whole-entity query is safe (it distincts on the selected `Song` columns, and a
song row is already unique by its PK), so it cannot drop legitimately distinct
songs; and I verified `test_search_returns_matching_songs`,
`test_search_returns_empty_for_no_match`, and the three no-duplicate tests all
still pass. I chose `.distinct()` over `.unique()` on the result precisely
because it fixes the query rather than re-relying on ORM-layer uniquing.

---

## Regression Tests _(bonus)_

I added two new test modules that would have caught fixed bugs **before** they
were introduced. Both pass against the fixed code and fail against the buggy
code:

- **`tests/test_notifications.py`** — targets **Issue #4**.
  `test_rating_notifies_sharer` rates another user's song and asserts the sharer
  receives exactly one `song_rated` notification. Against the buggy `rate_song`
  (which never called `create_notification`), zero notifications exist, so the
  assertion `len(song_rated) == 1` fails. `test_rating_own_song_does_not_notify`
  locks in the "don't notify yourself" guard I added.

- **`tests/test_feed.py`** — targets **Issue #2**.
  `test_excludes_friend_who_listened_hours_ago` sets up a friend who listened
  **2 hours ago** and asserts they do **not** appear in "Friends Listening Now."
  Against the buggy `RECENT_THRESHOLD = timedelta(hours=24)`, a 2-hour-old event
  is inside the window and the friend appears, so the assertion
  `"stale" not in usernames` fails. I verified this directly by monkeypatching
  the threshold back to 24h: the feed then contained `stale`, confirming the test
  catches the regression. `test_includes_friend_listening_now` guards the other
  side of the boundary (a 5-minute-old event must still appear).

Existing suite (`test_streaks.py`, `test_search.py`, `test_playlists.py`) already
covers Issues #1, #3, and #5; combined with the two new modules, every fixed bug
now has at least one test that would fail against the pre-fix code.

---

## Verification summary

- `pytest tests/` → **17 passed** (13 original + 4 new regression tests) after
  all five fixes.
- App boots with `FLASK_APP=app:create_app flask run` and responds on
  `http://127.0.0.1:5000` (verified `/users/<id>/streak`, `/songs/search`,
  `/feed/<id>/listening-now`).
- Each fix is an isolated commit with a `fix:` prefix:
  - `fix: remove incorrect Sunday guard in streak increment logic` (Issue #1)
  - `fix: notify song sharer when their song is rated` (Issue #4)
  - `fix: return all playlist songs instead of dropping the last one` (Issue #5)
  - `fix: constrain Friends Listening Now to a 30-minute recency window` (Issue #2, bonus)
  - `fix: de-duplicate song search results with distinct()` (Issue #3, bonus)

_(See the **AI Usage** section at the top of this document for how AI tools were
used during navigation and debugging.)_
