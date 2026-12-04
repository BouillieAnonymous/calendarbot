import argparse
from dataclasses import replace
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from calendar_store import CalendarChanged, CalendarStore, calendar_date
from scheduling import importance_score, minutes, proposal_details, replan
from task_input import API_KEY, EXAMPLES, event_from_draft, extract_draft


ROOT = Path(__file__).resolve().parent
CALENDAR = json.loads((ROOT / "calendar.json").read_text(encoding="utf-8"))
DAY_START, DAY_END = minutes(CALENDAR["start"]), minutes(CALENDAR["end"])


def draft_from_request(payload, day, today):
    text, scenario, source = payload.get("text"), payload.get("scenario"), payload.get("source", "auto")
    if source not in ("auto", "task", "message"):
        raise ValueError("The input type is invalid.")
    limit = 4000
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= limit:
        raise ValueError(f"Enter text of up to {limit} characters.")
    text = text.strip()
    if scenario is not None and (
        source == "message" or not isinstance(scenario, str) or EXAMPLES.get(scenario) != text
    ):
        raise ValueError("Choose a built-in scenario or enter your own task.")
    return extract_draft(text, scenario, {**CALENDAR, "date": day, "today": today}, source)


def day_data(day, snapshot, today):
    revision, events, protected = snapshot
    return {
        "date": day, "today": today, "sample_date": CALENDAR["date"], "timezone": CALENDAR["timezone"],
        "start": CALENDAR["start"], "end": CALENDAR["end"], "revision": revision,
        "events": [event.to_json() for event in events], "protected_ids": sorted(protected),
        "examples": EXAMPLES, "model_enabled": bool(API_KEY),
    }


class CalendarServer(ThreadingHTTPServer):
    def __init__(self, port, database):
        self.store = CalendarStore(database, CALENDAR)
        super().__init__(("127.0.0.1", port), CalendarHandler)


class CalendarHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "web"), **kwargs)

    def send_json(self, status, data):
        encoded = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != "/api/calendar":
            return super().do_GET()
        store = self.server.store
        today = store.today()
        try:
            day = calendar_date(parse_qs(url.query, keep_blank_values=True).get("date", [today])[0])
        except ValueError as error:
            self.send_json(422, {"error": str(error)})
            return
        self.send_json(200, day_data(day, store.read(day), today))

    def do_POST(self):
        if self.path not in ("/api/draft", "/api/proposal", "/api/accept", "/api/preferences"):
            self.send_json(404, {"error": "Unknown action."})
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if self.headers.get_content_type() != "application/json" or not 0 < size <= 24000:
                raise ValueError("The planner expects a JSON request under 24 KB.")
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("The planner expects a task and the current calendar.")
            store = self.server.store
            today = store.today()
            day = calendar_date(payload.get("date", today))
            if self.path == "/api/draft":
                drafts, parser, input_type = draft_from_request(payload, day, today)
                self.send_json(200, {"draft": drafts[0], "drafts": drafts, "parser": parser, "input_type": input_type})
                return
            snapshot = store.read(day)
            revision, events, protected_ids = snapshot
            expected = payload.get("revision")
            if type(expected) is not int or expected != revision:
                raise CalendarChanged("This day changed. Review the latest events before trying again.")
            if self.path == "/api/preferences":
                events, protected_ids = self.update_preferences(payload, events, protected_ids)
                revision = store.save(day, revision, events, protected_ids)
                self.send_json(200, day_data(day, (revision, events, protected_ids), today))
                return
            if len(events) >= 12:
                raise ValueError("This single-day demo supports up to 12 events, including the new task.")
            draft = payload["draft"]
            if not isinstance(draft, dict) or calendar_date(draft.get("date")) != day:
                raise ValueError("The draft must belong to the selected day.")
            incoming = event_from_draft(draft, CALENDAR)
            if incoming.fixed:
                store.as_utc(day, incoming.start)
                store.as_utc(day, incoming.end)
                store.as_utc(day, incoming.deadline)
            proposed = replan(events, incoming, DAY_START, DAY_END, protected_ids=protected_ids,
                              clock_gap=store.clock_gap(day))
            if self.path == "/api/accept":
                revision = store.save(day, revision, proposed, protected_ids)
                self.send_json(200, day_data(day, (revision, proposed, protected_ids), today))
                return
            changes, reason = proposal_details(events, proposed, incoming, protected_ids=protected_ids)
        except CalendarChanged as error:
            self.send_json(409, {"error": str(error)})
            return
        except (ValueError, KeyError, TypeError) as error:
            message = str(error) if type(error) is ValueError else "Some task or calendar details are invalid."
            self.send_json(422, {"error": message})
            return
        self.send_json(200, {
            "events": [event.to_json() for event in proposed], "changes": changes, "reason": reason,
            "importance": incoming.importance,
        })

    @staticmethod
    def update_preferences(payload, events, protected):
        event = next((event for event in events if event.id == payload.get("event_id")), None)
        if event is None:
            raise CalendarChanged("That event is no longer on this day.")
        if "importance" in payload:
            updated = replace(event, importance=importance_score(payload["importance"]))
            return [updated if item.id == event.id else item for item in events], protected
        locked = payload.get("protected")
        if type(locked) is not bool or event.fixed:
            raise ValueError("Only flexible events can be protected or released.")
        if locked:
            protected.add(event.id)
        else:
            protected.discard(event.id)
        return events, protected


if __name__ == "__main__":
    command = argparse.ArgumentParser(description="Run the Calendar Agent demo.")
    command.add_argument("--port", type=int, default=8765)
    args = command.parse_args()
    with CalendarServer(args.port, ROOT / "private" / "calendar.sqlite3") as server:
        print(f"Calendar Agent is ready at http://127.0.0.1:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
