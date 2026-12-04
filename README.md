# Calendar Agent

Calendar Agent turns tasks, emails and notices into editable calendar drafts. When times overlap, it shows the conflict before you decide what to move. It saves changes to your local calendar after you approve the proposal.

## Quick start

Use Python 3.10 or newer. The built-in scenarios and emails with labeled dates and times work without an API key.

```bash
git clone https://github.com/BouillieAnonymous/calendarbot.git
cd calendarbot
python app.py
```

Open [Calendar Agent](http://127.0.0.1:8765/) while the server is running. If Python reports missing time-zone data, install it with `python -m pip install tzdata` and start the server again. To use another port, run `python app.py --port 8766`.

### Try the sample calendar

1. Open the [sample day](http://127.0.0.1:8765/?date=2026-11-26). The five sample events are created on the first run.
2. Choose **Fixed-event conflict**. The draft call and Gym appear together with **Overlap** markers. The app asks which event should move before anything is saved.
3. Change the call to **20:00**, choose **Preview schedule**, then **Accept changes**. Refresh to see the saved event.
4. Use **Choose date** to browse other days. To move a draft to another day, change **Event date** in its editor.

## Adding events

Type a task or paste an email or notice into the message box. Press **Enter** or **Send** to create drafts. Use **Shift+Enter** for a new line. The app detects the input type and lets you edit the title, date, start, end, duration, location and importance score before previewing.

```text
Subject: Lab induction
Date: Saturday 05 December 2026
Time: 1:30pm–3:30pm
Location: Room 12
```

This example produces an event from 13:30 to 15:30 in Europe/London. For a flexible task, try “Add a 45-minute report due by 19:00.”

- **Dates and times** — Schedule on any day of the week. Enter `00:00` as an end time or deadline to mean midnight at the end of the selected date.
- **Overlaps** — All overlapping drafts first appear on the calendar. Select a draft to adjust or discard it. If it overlaps a flexible event already on the calendar, preview moving that event before approving the change. Protect an existing event to keep its time.
- **Importance** — Review or change the suggested score from 0 to 100. The scheduler uses the score to order flexible tasks while respecting fixed times and deadlines.

## DeepSeek and local data

Set `DEEPSEEK_API_KEY` in the server process environment to parse free-form messages. The app can also read a single key from a local `apikey.md` file. The environment variable takes precedence. Set `CALENDARBOT_MODEL` to override the default `deepseek-flash` model.

Messages with supported, explicit date and time fields are parsed locally. For other messages, the app sends the submitted text, selected date, today's date and time zone to DeepSeek when configured. Saved events, importance scores and protection settings live in `private/calendar.sqlite3`. The database and local key files are ignored by Git. Unconfirmed drafts live in the current page until accepted, discarded or refreshed.

## Engineering architecture

```mermaid
flowchart LR
    Web["Browser"] -->|"Message"| API["Python HTTP API"]
    API --> Input["Input parser"]
    Input <-->|"Free-form text"| Model["DeepSeek"]
    Input -->|"Editable drafts"| Web
    Web -->|"Preview or approve"| API
    API <--> Engine["Deterministic scheduler"]
    API <-->|"Read and save"| Store["Local SQLite"]
    Seed["Sample JSON"] -->|"First run"| Store
```

| Layer | Implementation | Responsibility |
| --- | --- | --- |
| Browser | [`web/`](web/) | Capture messages, display drafts and overlaps, and collect approval. |
| HTTP API | [`app.py`](app.py) | Validate input, serve the UI and coordinate previews and saves. |
| Input parser | [`task_input.py`](task_input.py) | Detect the input type and extract up to six drafts from one message. |
| Scheduler | [`scheduling.py`](scheduling.py) | Enforce fixed times and deadlines, use importance to order flexible tasks, and explain changes. |
| Event storage | [`calendar_store.py`](calendar_store.py), [`calendar.json`](calendar.json) | Seed the sample date and save events by date, with UTC times and their original time zone. |

### API

| Endpoint | Purpose |
| --- | --- |
| `GET /api/calendar?date=YYYY-MM-DD` | Read the selected day's events and revision. The default is today in Europe/London. |
| `POST /api/draft` | Turn message text into editable drafts and identify the input type. |
| `POST /api/proposal` | Preview a draft against the saved events and protection settings. |
| `POST /api/accept` | Revalidate the proposal against the day's revision and save it in a transaction. |
| `POST /api/preferences` | Save an existing event's importance score or protection setting. |

The API returns HTTP 409 if the selected day has changed since the client loaded it and HTTP 422 when the requested schedule cannot satisfy the constraints.

## Current scope

The app runs on your device and plans one date at a time. It accepts pasted messages and supports up to 12 confirmed events per day. Inbox fetching, external calendar sync and events that extend past midnight into the next day are outside the current version.
