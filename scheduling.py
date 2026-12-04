from dataclasses import dataclass, replace
from functools import lru_cache
import re


LEGACY_SCORES = {"urgent": 95, "high": 75, "normal": 50, "low": 25}
DAY_MINUTES = 24 * 60


def importance_score(value):
    if type(value) is not int or not 0 <= value <= 100:
        raise ValueError("Importance must be a whole number from 0 to 100.")
    return value


def minutes(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d|24:00", value):
        raise ValueError("Use a 24-hour time such as 17:00.")
    hours, remainder = map(int, value.split(":"))
    return hours * 60 + remainder


def clock(value):
    return f"{value // 60:02d}:{value % 60:02d}"


@dataclass(frozen=True)
class Event:
    id: str
    title: str
    duration: int
    deadline: int
    importance: int
    start: int | None
    fixed: bool
    kind: str
    location: str = ""

    @property
    def end(self):
        return None if self.start is None else self.start + self.duration

    @classmethod
    def from_json(cls, data):
        start, end = minutes(data["start"]), minutes(data["end"])
        if (
            end <= start or type(data["fixed"]) is not bool
            or any(not isinstance(data[field], str) or not data[field].strip()
                   for field in ("id", "title", "kind"))
        ):
            raise ValueError("An event in the current calendar has invalid details.")
        score = data["importance"] if "importance" in data else LEGACY_SCORES[data["priority"]]
        return cls(data["id"], data["title"], end - start, minutes(data["deadline"]),
                   importance_score(score), start, data["fixed"], data["kind"], data.get("location", ""))

    def to_json(self):
        return dict(id=self.id, title=self.title, duration=self.duration, deadline=clock(self.deadline),
                    importance=self.importance, start=clock(self.start), end=clock(self.end),
                    fixed=self.fixed, kind=self.kind, location=self.location)


def overlaps(start, end, event):
    return start < event.end and event.start < end


def validate(events, day_start, day_end):
    ordered = sorted(events, key=lambda event: event.start)
    if len({event.id for event in ordered}) != len(ordered):
        raise ValueError("The calendar contains a duplicate event.")
    previous_end = day_start
    for event in ordered:
        if event.start < previous_end or event.end > min(event.deadline, day_end):
            raise ValueError(f"'{event.title}' conflicts with another event or exceeds its deadline.")
        previous_end = event.end
    return ordered


def earliest_fit(event, start, stops, day_end):
    for stop in stops:
        if start + event.duration <= stop.start:
            break
        start = max(start, stop.stop)
    if start + event.duration <= min(event.deadline, day_end):
        return start
    return None


def find_feasible_order(events, stops, day_start, day_end):
    # For the same remaining tasks, an earlier finish always leaves at least as many options.
    earliest_failed = {}

    @lru_cache(maxsize=None)
    def place(remaining, cursor):
        if not remaining:
            return ()
        if cursor >= earliest_failed.get(remaining, float("inf")):
            return None
        for index in remaining:
            event = events[index]
            start = earliest_fit(event, cursor, stops, day_end)
            if start is not None:
                updated = replace(event, start=start)
                rest = place(tuple(i for i in remaining if i != index), updated.end)
                if rest is not None:
                    return (updated, *rest)
        earliest_failed[remaining] = cursor
        return None

    return place(tuple(range(len(events))), day_start)


def replan(current, incoming, day_start, day_end, *, protected_ids=frozenset(), clock_gap=None):
    validate(current, 0, DAY_MINUTES)
    locked = [event for event in current if event.fixed or event.id in protected_ids]
    flexible = [event for event in current if not event.fixed and event.id not in protected_ids]
    if incoming.fixed:
        colliding = next((event for event in locked if overlaps(incoming.start, incoming.end, event)), None)
        if colliding:
            rule = "a fixed commitment" if colliding.fixed else "an event you protected"
            raise ValueError(f"The requested time overlaps with {colliding.title} "
                             f"({clock(colliding.start)}–{clock(colliding.end)}), {rule}.")
        locked.append(incoming)
    stops = [range(event.start, event.end) for event in locked]
    if clock_gap:
        stops.append(clock_gap)
    stops.sort(key=lambda slot: slot.start)
    if not incoming.fixed:
        if earliest_fit(incoming, day_start, stops, day_end) is None:
            blocking = [event.title for event in locked if event.start < incoming.deadline]
            if clock_gap and clock_gap.start < incoming.deadline:
                blocking.append("the daylight-saving time change")
            raise ValueError(
                f"No {incoming.duration}-minute slot is available by {clock(incoming.deadline)} "
                f"around: {', '.join(blocking)}."
            )
        flexible.append(incoming)
    reserved = sum(max(0, min(event.end, day_end) - max(event.start, day_start)) for event in locked)
    if reserved + sum(event.duration for event in flexible) > day_end - day_start:
        raise ValueError("There isn't enough time in today's planning window to fit every event. "
                         "Try a shorter task or a different day.")

    flexible.sort(key=lambda event: (-event.importance, event.deadline, event.id != incoming.id, event.id))
    proposed = locked.copy()
    for event in flexible:
        candidates = [
            start for start in range(day_start, min(event.deadline, day_end) - event.duration + 1)
            if all(not overlaps(start, start + event.duration, booked) for booked in proposed)
            and (not clock_gap or start >= clock_gap.stop or start + event.duration <= clock_gap.start)
        ]
        if not candidates:
            break
        if event.start is not None:
            start = min(candidates, key=lambda candidate: abs(candidate - event.start))
        else:
            start = min(candidates, key=lambda candidate: sum(
                overlaps(candidate, candidate + event.duration, other)
                for other in flexible if other.start is not None
            ))
        proposed.append(replace(event, start=start))
    else:
        return validate(proposed, 0, DAY_MINUTES)

    order = find_feasible_order(flexible, stops, day_start, day_end)
    if order is None:
        raise ValueError("No schedule fits every duration and deadline around your fixed and protected events. "
                         "Try a later deadline or a shorter task.")
    return validate([*locked, *order], 0, DAY_MINUTES)


def proposal_details(current, proposed, incoming, *, protected_ids=frozenset()):
    by_id = {event.id: event for event in proposed}
    added = by_id[incoming.id]
    changes = [{
        "id": added.id, "type": "added", "title": added.title,
        "after": f"{clock(added.start)}–{clock(added.end)}",
    }]
    for event in current:
        updated = by_id[event.id]
        if event.start != updated.start:
            changes.append({
                "id": event.id, "type": "moved", "title": event.title,
                "before": f"{clock(event.start)}–{clock(event.end)}",
                "after": f"{clock(updated.start)}–{clock(updated.end)}",
            })
    count = len(changes) - 1
    placement = (f"The requested time is {clock(added.start)}–{clock(added.end)}."
                 if added.fixed else f"The task is scheduled {clock(added.start)}–{clock(added.end)} "
                 f"and finishes by its {clock(added.deadline)} deadline.")
    moved = f"{count} flexible {'event moved' if count == 1 else 'events moved'}." if count else "Existing events keep their times."
    rules = "Fixed and protected events" if protected_ids else "Fixed commitments"
    return changes, f"{placement} {moved} {rules} stay in place and all deadlines are met."
