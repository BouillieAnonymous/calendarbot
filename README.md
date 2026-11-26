# Calendar Agent

A single-day browser prototype for dynamically replanning a sample calendar after an unexpected task arrives.

## Run

Run `python app.py` with Python 3.10 or newer, then open [the local preview](http://127.0.0.1:8765). The app uses the Python standard library and local HTML, CSS and JavaScript.

Choose **Urgent assignment** to see the 15:00–17:00 task insert before its deadline and the coding block move to 20:00–22:00. **Reject** keeps the original calendar. **Accept changes** updates the demo calendar in the current page. **Time is tight** and **Fixed-event conflict** exercise the two failure cases. **Reset demo** restores the five sample events.

## Task input

Without a key, the local parser supports a single duration and a 24-hour deadline or fixed start in phrases such as “Add a 45-minute report due by 19:00” or “安排紧急复习 45分钟 截止 19:00”. The three scenario buttons work independently of API access.

For DeepSeek parsing, set `DEEPSEEK_API_KEY` in the server process environment or keep a single key in the local `apikey.md` file. The environment variable takes precedence. Both the local key file and `.env` files are ignored by Git. Optionally set `CALENDARBOT_MODEL` to override `deepseek-flash`.

The server sends the typed request and the simulated date and time zone to DeepSeek. It keeps the simulated calendar and scheduling logic local. Python places the parsed task and checks the final schedule for overlaps, fixed commitments and deadlines.

## Files

| File | Role |
| --- | --- |
| `calendar.json` | Demo date, planning window and seed events |
| `scheduling.py` | Deterministic task placement, validation and explanation |
| `app.py` | Task parsing and local HTTP interface |
| `web/` | Schedule comparison and approval interface |

The calendar is simulated. Accepted changes last until the page reloads or the demo is reset.
