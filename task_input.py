import json
import os
from pathlib import Path
import re
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from scheduling import Event, PRIORITIES, minutes


ROOT = Path(__file__).resolve().parent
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
    duration = re.search(r"(\d+)\s*[- ]?\s*(hours?\b|hrs?\b|minutes?\b|mins?\b|小时|分钟)", text, re.I)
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


def parse_with_model(text, calendar):
    instruction = (
        f"Extract a single task for the demo day {calendar['date']} in {calendar['timezone']}. "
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


def new_event(text, scenario, calendar):
    day_start, day_end = minutes(calendar["start"]), minutes(calendar["end"])
    if scenario:
        fields, parser = parse_example(EXAMPLES[scenario]), "Demo scenario"
    elif API_KEY:
        fields, parser = parse_with_model(text, calendar), "DeepSeek parser"
    else:
        fields, parser = parse_example(text), "Local parser"
    if isinstance(fields, dict) and isinstance(fields.get("error"), str):
        raise ValueError(fields["error"][:240])
    if not isinstance(fields, dict):
        raise ValueError("Include a task, duration and a time, such as “Add a 45-minute report due by 19:00.”")
    title, length, priority = fields.get("title"), fields.get("duration"), fields.get("priority")
    if (not isinstance(title, str) or not 1 <= len(title.strip()) <= 100
            or type(length) is not int or length <= 0 or not isinstance(priority, str) or priority not in PRIORITIES):
        raise ValueError("A task needs a short title, a positive duration and a valid priority.")
    start = minutes(fields["start"]) if fields.get("start") is not None else None
    deadline = minutes(fields["deadline"]) if fields.get("deadline") is not None else None
    if start is None and deadline is None:
        raise ValueError("Give the task a deadline or a fixed start time.")
    deadline = min(deadline if deadline is not None else start + length, day_end)
    if start is not None and (start < day_start or start + length > deadline):
        raise ValueError("The fixed time must fit inside the planning window and finish before the deadline.")
    if deadline <= day_start or (start is None and day_start + length > deadline):
        raise ValueError("There isn't enough time to finish this task before its deadline.")
    return Event(uuid4().hex, title.strip(), length, deadline, priority, start, start is not None, "task"), parser
