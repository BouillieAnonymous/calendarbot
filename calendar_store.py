from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from scheduling import DAY_MINUTES, Event


class CalendarChanged(ValueError):
    pass


def calendar_date(value):
    try:
        day = date.fromisoformat(value)
    except (TypeError, ValueError) as error:
        raise ValueError("Choose a date in YYYY-MM-DD format.") from error
    if value != day.isoformat():
        raise ValueError("Choose a date in YYYY-MM-DD format.")
    return value


class CalendarStore:
    def __init__(self, path: Path, seed):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.zone = ZoneInfo(seed["timezone"])
        with closing(self.connect()) as connection, connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS days (
                    day TEXT PRIMARY KEY,
                    revision INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY,
                    day TEXT NOT NULL REFERENCES days(day),
                    title TEXT NOT NULL,
                    starts_at_utc TEXT NOT NULL,
                    ends_at_utc TEXT NOT NULL,
                    deadline_at_utc TEXT NOT NULL,
                    time_zone TEXT NOT NULL,
                    importance INTEGER NOT NULL CHECK (importance BETWEEN 0 AND 100),
                    fixed INTEGER NOT NULL,
                    protected INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    location TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS events_on_day ON events(day, starts_at_utc);
            """)
            connection.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(events)")}
            if "location" not in columns:
                connection.execute("ALTER TABLE events ADD COLUMN location TEXT NOT NULL DEFAULT ''")
            inserted = connection.execute("INSERT OR IGNORE INTO days VALUES (?, 0)", (seed["date"],))
            if inserted.rowcount:
                self.write_events(connection, seed["date"], [Event.from_json(e) for e in seed["events"]], set())

    def connect(self):
        connection = sqlite3.connect(self.path)
        connection.execute("PRAGMA foreign_keys = ON")
        connection.row_factory = sqlite3.Row
        return connection

    def today(self):
        return datetime.now(self.zone).date().isoformat()

    def read(self, day):
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN")
            row = connection.execute("SELECT revision FROM days WHERE day = ?", (day,)).fetchone()
            entries = connection.execute(
                "SELECT * FROM events WHERE day = ? ORDER BY starts_at_utc", (day,)
            ).fetchall()
        events = []
        protected = set()
        start_of_day = datetime.combine(date.fromisoformat(day), time.min)
        for entry in entries:
            zone = ZoneInfo(entry["time_zone"])
            start, end, deadline = (
                int((datetime.fromisoformat(entry[field]).astimezone(zone).replace(tzinfo=None)
                     - start_of_day).total_seconds() // 60)
                for field in ("starts_at_utc", "ends_at_utc", "deadline_at_utc")
            )
            events.append(Event(entry["id"], entry["title"], end - start, deadline, entry["importance"],
                                start, bool(entry["fixed"]), entry["kind"], entry["location"]))
            if entry["protected"]:
                protected.add(entry["id"])
        return (row["revision"] if row else 0), events, protected

    def save(self, day, revision, events, protected):
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("INSERT OR IGNORE INTO days VALUES (?, 0)", (day,))
            changed = connection.execute(
                "UPDATE days SET revision = revision + 1 WHERE day = ? AND revision = ?", (day, revision)
            )
            if not changed.rowcount:
                raise CalendarChanged("This day changed. The latest events have been loaded.")
            connection.execute("DELETE FROM events WHERE day = ?", (day,))
            self.write_events(connection, day, events, protected)
        return revision + 1

    def as_utc(self, day, minute):
        midnight = datetime.combine(date.fromisoformat(day), time.min, self.zone)
        try:
            local = midnight + timedelta(minutes=minute)
        except OverflowError as error:
            raise ValueError("That event extends beyond the calendar's supported dates.") from error
        utc = local.astimezone(timezone.utc)
        if utc.astimezone(self.zone) != local:
            raise ValueError("That time does not exist on this day because the clocks change.")
        return utc.isoformat(timespec="minutes")

    def clock_gap(self, day):
        midnight = datetime.combine(date.fromisoformat(day), time.min, self.zone)
        if (midnight + timedelta(minutes=DAY_MINUTES - 1)).utcoffset() <= midnight.utcoffset():
            return None
        missing = []
        for minute in range(DAY_MINUTES):
            local = midnight + timedelta(minutes=minute)
            if local.astimezone(timezone.utc).astimezone(self.zone) != local:
                missing.append(minute)
        # The first missing minute cannot be used as an end time either.
        return range(max(0, missing[0] - 1), missing[-1] + 1) if missing else None

    def write_events(self, connection, day, events, protected):
        connection.executemany(
            """INSERT INTO events (id, day, title, starts_at_utc, ends_at_utc, deadline_at_utc,
                                   time_zone, importance, fixed, protected, kind, location)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [(e.id, day, e.title, self.as_utc(day, e.start), self.as_utc(day, e.end),
              self.as_utc(day, e.deadline), self.zone.key, e.importance, e.fixed, e.id in protected,
              e.kind, e.location) for e in events],
        )
