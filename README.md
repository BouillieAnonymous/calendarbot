# Calendar Agent

A personal calendar agent that proposes a revised schedule when a new task comes in and applies it after you approve. The prototype works with a simulated single-day calendar.

## Run

Run `python app.py` with Python 3.10 or newer, then open [the local preview](http://127.0.0.1:8765). The app uses the Python standard library and local HTML, CSS and JavaScript.

1. Choose **Urgent assignment**. The proposal schedules the assignment from 15:00 to 17:00 and moves the coding block to 20:00–22:00.
2. Choose **Reject**, select **Protect** on **Personal coding project**, and retry the same request. The planner explains why the assignment no longer fits before its deadline.
3. Clear the protection and retry. Choose **Accept changes** to update the current calendar.
4. Use **Time is tight** and **Fixed-event conflict** to exercise other infeasible requests. **Reset demo** restores the sample schedule and clears your rules.

## Engineering architecture

```mermaid
flowchart LR
    Web["Browser · confirmed calendar and user rules"] --> API["Local Python HTTP API"]
    Seed["Sample calendar JSON"] --> API
    API --> Input["Task input · parse and validate"]
    Input --> DeepSeek["DeepSeek · structured task fields"]
    Input --> Engine["Python scheduler · plan and check constraints"]
    API --> Engine
    Engine --> Review["Browser · proposal diff and explanation"]
    Review -->|"Accept"| Web
```

| Layer | Implementation | Responsibility |
| --- | --- | --- |
| Review and approval | `web/` | Collect one task and optional event protections. Compare current and proposed schedules. Apply changes on acceptance. |
| HTTP API | `app.py` | Load the sample calendar, validate requests, and combine the task parser, scheduler and proposal response. |
| Task input | `task_input.py` | Convert DeepSeek JSON, a built-in scenario, or supported local text into a validated task. |
| Scheduling | `scheduling.py` | Place tasks deterministically, preserve fixed and protected events, enforce deadlines and durations, and build a change summary. |
| Calendar data | `calendar.json` | Define the sample events, planning window, demo date and time zone. |

### Request and approval flow

- `GET /api/calendar` returns the seed events, demo scenarios and parser availability.
- `POST /api/proposal` takes `text`, the browser's confirmed `events`, and optional `protected_ids` identifying events the user wants to keep in place. Built-in demos additionally specify a `scenario`.
- The scheduler treats fixed times, user protections, durations, deadlines and the planning window as hard constraints. It uses priority and deadlines to order flexible tasks, tries to keep their original times, and searches for another feasible ordering when the initial placement fails.
- A successful response contains the draft events, added or moved events, and an explanation. An infeasible request returns HTTP 422 with a reason. In either case, the confirmed calendar changes only when the user accepts a valid proposal.
- Confirmed events and user protections live in the current browser page. Refreshing or resetting the demo restores the original calendar.

### Future data sources

The scheduler consumes one event format with an ID, title, duration, deadline, priority, start time and fixed flag. A calendar adapter can normalize provider events into this format. An email adapter can send a user-selected message through task extraction and surface the resulting draft for review. The first version keeps external calendar and inbox connections out of the approval flow and uses the JSON calendar as its data source.

## Task input

Without a key, the local parser supports a single duration and a 24-hour deadline or fixed start in phrases such as “Add a 45-minute report due by 19:00” or “安排紧急复习 45分钟 截止 19:00”. The three scenario buttons work independently of API access.

For DeepSeek parsing, set `DEEPSEEK_API_KEY` in the server process environment or keep a single key in the local `apikey.md` file. The environment variable takes precedence. Both the local key file and `.env` files are ignored by Git. Optionally set `CALENDARBOT_MODEL` to override `deepseek-flash`.

The server sends the typed request and the simulated date and time zone to DeepSeek. It keeps the simulated calendar and scheduling logic local. Python places the parsed task and checks the final schedule for overlaps, fixed commitments and deadlines.
