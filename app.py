import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path

from scheduling import Event, minutes, proposal_details, replan
from task_input import API_KEY, EXAMPLES, new_event


ROOT = Path(__file__).resolve().parent
CALENDAR = json.loads((ROOT / "calendar.json").read_text(encoding="utf-8"))
DAY_START, DAY_END = minutes(CALENDAR["start"]), minutes(CALENDAR["end"])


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
        if self.path == "/api/calendar":
            self.send_json(200, {**CALENDAR, "examples": EXAMPLES, "model_enabled": bool(API_KEY)})
        else:
            super().do_GET()

    def do_POST(self):
        if self.path != "/api/proposal":
            self.send_json(404, {"error": "Unknown action."})
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if self.headers.get_content_type() != "application/json" or not 0 < size <= 24000:
                raise ValueError("The planner expects a JSON request under 24 KB.")
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("The planner expects a task and the current calendar.")
            text, scenario, current = payload.get("text"), payload.get("scenario"), payload.get("events")
            if not isinstance(text, str) or not 1 <= len(text.strip()) <= 400:
                raise ValueError("Enter a task of up to 400 characters.")
            if scenario is not None and (not isinstance(scenario, str) or EXAMPLES.get(scenario) != text):
                raise ValueError("Choose a built-in scenario or enter your own task.")
            if not isinstance(current, list) or not 1 <= len(current) < 12:
                raise ValueError("This single-day demo supports up to 12 events, including the new task.")
            protected = payload.get("protected_ids", [])
            if (
                not isinstance(protected, list) or len(protected) > len(current)
                or any(not isinstance(event_id, str) for event_id in protected)
            ):
                raise ValueError("Choose which existing events to protect.")
            events = [Event.from_json(event) for event in current]
            protected_ids = set(protected)
            if protected_ids - {event.id for event in events}:
                raise ValueError("A protected event is no longer in the current calendar.")
            incoming, parser = new_event(text.strip(), scenario, CALENDAR)
            proposed = replan(events, incoming, DAY_START, DAY_END, protected_ids=protected_ids)
            changes, reason = proposal_details(events, proposed, incoming, protected_ids=protected_ids)
        except (ValueError, KeyError, TypeError) as error:
            message = str(error) if type(error) is ValueError else "Some task or calendar details are invalid."
            self.send_json(422, {"error": message})
            return
        self.send_json(200, {
            "events": [event.to_json() for event in proposed], "changes": changes, "reason": reason,
            "parser": parser, "priority": incoming.priority,
        })


if __name__ == "__main__":
    command = argparse.ArgumentParser(description="Run the Calendar Agent demo.")
    command.add_argument("--port", type=int, default=8765)
    args = command.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), CalendarHandler) as server:
        print(f"Calendar Agent is ready at http://127.0.0.1:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
