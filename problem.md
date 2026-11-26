# Calendar Agent Project Brief

## 1. The problem

When a last-minute assignment, meeting, or other task disrupts the day, users have to decide what can move, when to move it, and whether their existing tasks can still be finished on time. Calendar Agent uses the day's available time, fixed commitments, and deadlines to propose a revised schedule for review. It updates the calendar only after the user approves.

**Question for the first version** — If a two-hour assignment arrives and is due by 17:00, how can we fit it into today's schedule, keep fixed commitments, meet every deadline, and move as few existing tasks as possible?

**One-line pitch** — A personal calendar agent that proposes a new plan when your day changes and applies it with your approval.

## 2. Demo data

The first version uses a sample calendar stored in `calendar.json`. The demo covers one day from 14:00 to 22:00 in the `Europe/London` time zone.

| Time | Event | Can move? | Deadline |
| --- | --- | --- | --- |
| 14:00–15:00 | Physics revision | Yes | 22:00 |
| 15:00–17:00 | Personal coding project | Yes | 22:00 |
| 17:00–18:30 | Gym | No | 18:30 |
| 18:30–19:00 | Dinner | No | 19:00 |
| 19:00–20:00 | Internship application | Yes | 20:00 |

Each task has a `title`, a `duration` in minutes, a `deadline` for completion, a `priority`, scheduled `start` and `end` times, and a `fixed` flag. Users can submit a flexible task without a start time.

## 3. Web demo

1. Open the page to see the confirmed schedule for the day and which events are fixed.
2. Click **Urgent assignment** or enter “Add a 2-hour urgent assignment due by 17:00.”
3. Compare **Current calendar** and **Proposed calendar**. The example proposal schedules the assignment from 15:00 to 17:00 and moves the coding project to 20:00–22:00. The page highlights added and moved events and explains how the changes meet deadlines and preserve fixed commitments.
4. Click **Accept changes** to apply the proposal to the demo calendar. Click **Reject** to dismiss the proposal and keep the original schedule.

## 4. Scheduling rules

- The LLM extracts task details from natural language. If the duration is missing, or the user gives neither a deadline nor a fixed start time, ask for the missing information. The demo buttons use preset inputs and work without access to the model.
- Python proposes a schedule using priorities, deadlines, and available time. Priority determines the order in which the scheduler considers flexible tasks. Fixed times, task durations, and deadlines are hard constraints.
- The proposal must pass deterministic checks. Every event fits within the demo window, events never overlap, fixed events keep their original time slots, and every task finishes by its deadline.
- If no valid schedule exists, the page explains the cause, such as insufficient time, an early deadline, or a conflict with a fixed event. The user can revise the request and try again.

## 5. Acceptance criteria

| Scenario | Action | Expected result |
| --- | --- | --- |
| Urgent task | Add a two-hour assignment due by 17:00 | A valid proposal highlights the added and moved events |
| Not enough time | Add a four-hour report due by 19:00 | The page explains that the duration cannot fit before the deadline around fixed commitments |
| Fixed-event conflict | Add a 30-minute call starting at 17:30 | The page identifies the conflict with Gym |
| User approval | Try rejecting and accepting a valid proposal | Rejection preserves the original schedule. Acceptance updates the current calendar |

## 6. First-version scope

The first version focuses on replanning a single day. Calendar sync, task extraction from email, long-term memory, and background monitoring are future features. Calendar Agent can serve as the first module of a broader personal AI agent.

Two open questions for the next revision:

- **Audience and scenario** — Should the main demo show a student receiving a last-minute assignment?
- **Scheduling trade-offs** — When the day is full, should users be able to choose a task to postpone, or should the app just suggest shortening the new task or extending its deadline?

Workflow reference: [Intro to Vibe Coding](https://thewriting.dev/intro-to-vibe-coding/).
