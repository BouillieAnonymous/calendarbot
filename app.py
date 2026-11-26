import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from scheduling import Event, PRIORITIES, minutes, proposal_details, replan


ROOT = Path(__file__).resolve().parent
CALENDAR = json.loads((ROOT / "calendar.json").read_text(encoding="utf-8"))
DAY_START, DAY_END = minutes(CALENDAR["start"]), minutes(CALENDAR["end"])
MODEL = os.getenv("CALENDARBOT_MODEL", "deepseek-flash")
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
EXAMPLES = {
    "urgent": "Add a 2-hour urgent assignment due by 17:00.",
    "no-room": "Add a 4-hour report due by 19:00.",
    "locked": "Add a 30-minute call at 17:30.",
}


def load_api_key():
    configured = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if configured:
        return configured
    try:
        document = (ROOT / "apikey.md").read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None
    candidates = set(re.findall(r"(?<![\w-])sk-[A-Za-z0-9_-]{15,}(?![\w-])", document))
    return candidates.pop() if len(candidates) == 1 else None


API_KEY = load_api_key()


def parse_example(text):
    duration = re.search(r"(\d+)\s*[- ]?\s*(hours?|hrs?|minutes?|mins?|小时|分钟)\b", text, re.I)
    if not duration:
        return None
    amount, unit = duration.groups()
    length = int(amount) * (60 if unit.lower().startswith("h") or unit == "小时" else 1)
    start = re.search(r"(?:\bat\s+|固定在\s*|从\s*)(\d{2}:\d{2})", text, re.I)
    deadline = re.search(r"(?:\bby\s+|\bbefore\s+|截止\s*|截至\s*)(\d{2}:\d{2})", text, re.I)
    if not (start or deadline):
        deadline = re.search(r"(\d{2}:\d{2})\s*(?:之前|前)", text)
    if not (start or deadline):
        return None
    title = re.sub(r"^(?:add|schedule|block)\s+(?:(?:a|an)\s+)?|^(?:添加|安排)\s*", "", text, flags=re.I)
    title = re.split(r"\s+(?:due\s+by|before|by|at)\s+\d{2}:\d{2}|(?:截止|截至|固定在|从)\s*\d{2}:\d{2}|\d{2}:\d{2}\s*(?:之前|前)", title, maxsplit=1, flags=re.I)[0]
    title = re.sub(r"(?:\bfor\s+)?" + re.escape(duration.group()), "", title, flags=re.I)
    title = re.sub(r"\b(?:urgent|high[- ]priority|low[- ]priority)\b[\s:,-]*|紧急|高优先级|低优先级", "", title, flags=re.I)
    title = title.strip(" .,，。:：-")
    if re.search(r"\burgent\b|紧急", text, re.I):
        priority = "urgent"
    elif re.search(r"\bhigh[- ]priority\b|高优先级", text, re.I):
        priority = "high"
    elif re.search(r"\blow[- ]priority\b|低优先级", text, re.I):
        priority = "low"
    else:
        priority = "normal"
    return {
        "title": title[:1].upper() + title[1:], "duration": length, "priority": priority,
        "start": start.group(1) if start else None,
        "deadline": deadline.group(1) if deadline else None,
    }


def parse_with_model(text):
    instruction = (
        f"Extract a single task for the demo day {CALENDAR['date']} in {CALENDAR['timezone']}. "
        "Respond with a JSON object containing title (string), duration (integer minutes), priority "
        "(urgent, high, normal or low), start (24-hour HH:MM for an explicit fixed start, otherwise "
        "null) and deadline (24-hour HH:MM or null). Do not infer missing duration or times. "
        "Return an object with only an error string if the request is ambiguous, refers to a different "
        "day, has multiple tasks, lacks a duration, or has neither a start nor a deadline. "
        'Example JSON for "Add a 45-minute report due by 19:00": '
        '{"title":"Report","duration":45,"priority":"normal","start":null,"deadline":"19:00"}.'
    )
    payload = {
        "model": MODEL, "response_format": {"type": "json_object"},
        "thinking": {"type": "disabled"}, "max_tokens": 400,
        "messages": [{"role": "system", "content": instruction}, {"role": "user", "content": text}],
    }
    request = Request(DEEPSEEK_URL,
                      data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json", "Authorization": f"Bearer {API_KEY}"})
    try:
        with urlopen(request, timeout=12) as response:
            result = json.load(response)
        return json.loads(result["choices"][0]["message"]["content"])
    except (URLError, TimeoutError, ValueError, TypeError, IndexError, KeyError) as error:
        raise ValueError("DeepSeek parsing is unavailable. Try a built-in scenario to keep the demo moving.") from error


def new_event(text, scenario):
    if scenario:
        fields, parser = parse_example(EXAMPLES[scenario]), "Demo scenario"
    elif API_KEY:
        fields, parser = parse_with_model(text), "DeepSeek parser"
    else:
        fields, parser = parse_example(text), "Local parser"
    if isinstance(fields, dict) and isinstance(fields.get("error"), str):
        raise ValueError(fields["error"][:240])
    if not isinstance(fields, dict):
        raise ValueError("Include a task, duration and a time, such as “Add a 45-minute report due by 19:00.”")
    title, length, priority = fields.get("title"), fields.get("duration"), fields.get("priority")
    if (not isinstance(title, str) or not 1 <= len(title.strip()) <= 100
            or type(length) is not int or length <= 0 or priority not in PRIORITIES):
        raise ValueError("A task needs a short title, a positive duration and a valid priority.")
    start = minutes(fields["start"]) if fields.get("start") is not None else None
    deadline = minutes(fields["deadline"]) if fields.get("deadline") is not None else None
    if start is None and deadline is None:
        raise ValueError("Give the task a deadline or a fixed start time.")
    deadline = min(deadline if deadline is not None else start + length, DAY_END)
    if start is not None and (start < DAY_START or start + length > deadline):
        raise ValueError("The fixed time must fit inside the planning window and finish before the deadline.")
    if deadline <= DAY_START or (start is None and DAY_START + length > deadline):
        raise ValueError("There isn't enough time to finish this task before its deadline.")
    return Event(uuid4().hex, title.strip(), length, deadline, priority, start, start is not None, "task"), parser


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
            if not isinstance(current, list) or not 1 <= len(current) <= 12:
                raise ValueError("This single-day demo supports up to 12 existing events.")
            events = [Event.from_json(event) for event in current]
            incoming, parser = new_event(text.strip(), scenario)
            proposed = replan(events, incoming, DAY_START, DAY_END)
            changes, reason = proposal_details(events, proposed, incoming)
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
