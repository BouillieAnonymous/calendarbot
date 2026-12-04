const get = (selector) => document.querySelector(selector);
const request = get("#request");
const feedback = get("#feedback");
const requestPanel = get(".request-panel");
const requestForm = get("#request-form");
const draftPanel = get("#draft-panel");
const draftForm = get("#draft-form");
const preview = get("#preview");
const proposalPanel = get("#proposal");
const scenarioButtons = [...document.querySelectorAll("[data-scenario]")];
const selectedDate = get("#calendar-date");
const previousDay = get("#previous-day");
const nextDay = get("#next-day");
const todayButton = get("#go-today");
const accept = get("#accept");
const reject = get("#reject");
const submit = get("#propose");
let demo;
let current = [];
let drafts = [];
let draft;
let proposal;
let busy = true;
const protectedIds = new Set();

function element(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function timeInMinutes(value) {
  const [hours, minutes] = value.split(":").map(Number);
  return hours * 60 + minutes;
}

function clockTime(minutes) {
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

function durationLabel(duration) {
  const hours = Math.floor(duration / 60);
  const minutes = duration % 60;
  return [hours && `${hours}h`, minutes && `${minutes}m`].filter(Boolean).join(" ") || "0h";
}

function overlaps(first, second) {
  return first.start && first.end && second.start && second.end
    && first.start < first.end && second.start < second.end
    && first.start < second.end && second.start < first.end;
}

function renderEvents(target, events, changes = [], editable = false) {
  const byId = new Map(changes.map((change) => [change.id, change]));
  const items = events.map((event) => {
    const row = element("li", "event");
    const time = element("span", "event-time", event.start && event.end
      ? `${event.start}–${event.end}` : (event.start || "Unscheduled"));
    const card = element("div", "event-card");
    card.dataset.kind = event.kind;
    const change = byId.get(event.id);
    const details = element("div", "event-meta");
    if (event.isDraft) {
      card.dataset.draft = "";
      details.append(element("strong", "", "Draft"), ` · Importance ${event.importance ?? "–"}/100`);
    } else if (change?.type === "moved") {
      details.append(element("strong", "", "Moved"), ` · Was ${change.before}`);
    } else if (change?.type === "added") {
      details.append(element("strong", "", "New"), event.fixed ? " · Fixed time" : ` · Due ${event.deadline}`);
    } else if (event.fixed) {
      details.textContent = "Fixed commitment";
    }
    if (!editable && !event.isDraft) {
      if (details.textContent) details.append(" · ");
      details.append(`Importance ${event.importance}/100`);
    }
    if (event.hasConflict) {
      card.dataset.conflict = "";
      if (details.textContent) details.append(" · ");
      details.append(element("strong", "conflict-label", "Overlap"));
    }
    const content = element("div", "event-content");
    content.append(element("p", "event-title", event.title), details);
    if (event.location) content.append(element("p", "event-meta", event.location));
    card.append(content);
    if (editable && !event.isDraft) {
      const controls = element("div", "event-controls");
      const scoreLabel = element("label", "importance-label", "Importance");
      const scoreInput = element("input", "importance-input");
      scoreInput.type = "number";
      scoreInput.min = "0";
      scoreInput.max = "100";
      scoreInput.required = true;
      scoreInput.value = event.importance;
      scoreInput.setAttribute("aria-label", `Importance for ${event.title}`);
      scoreInput.addEventListener("change", () => {
        if (scoreInput.checkValidity()) {
          if (scoreInput.valueAsNumber !== event.importance) {
            savePreference(event.id, {importance: scoreInput.valueAsNumber}, scoreInput.getAttribute("aria-label"));
          }
        } else {
          scoreInput.value = event.importance;
          showFeedback("Importance must be a whole number from 0 to 100.", true);
        }
      });
      scoreLabel.append(scoreInput);
      controls.append(scoreLabel);
      if (!event.fixed) {
        const protection = element("button", "protect-button");
        protection.type = "button";
        protection.setAttribute("aria-label", `Protect ${event.title}`);
        const updateProtection = () => {
          const active = protectedIds.has(event.id);
          protection.textContent = active ? "Protected" : "Protect";
          protection.setAttribute("aria-pressed", active);
        };
        protection.addEventListener("click", () => savePreference(
          event.id, {protected: !protectedIds.has(event.id)}, protection.getAttribute("aria-label"),
        ));
        updateProtection();
        controls.append(protection);
      }
      card.append(controls);
    }
    row.append(time, card);
    return row;
  });
  target.replaceChildren(...items);
}

function renderCalendar() {
  const booked = current.reduce((total, event) => total + timeInMinutes(event.end) - timeInMinutes(event.start), 0);
  get("#event-count").textContent = current.length;
  get("#booked").textContent = durationLabel(booked);
  get("#fixed-count").textContent = current.filter((event) => event.fixed).length;
  const visibleDrafts = drafts.filter((entry) => entry.date === demo.date);
  const conflicts = [];
  visibleDrafts.forEach((entry, index) => {
    for (const other of [...current, ...visibleDrafts.slice(index + 1)]) {
      if (overlaps(entry, other)) conflicts.push([entry, other]);
    }
  });
  const conflictingIds = new Set(conflicts.flat().map((event) => event.id));
  const events = [...current, ...visibleDrafts.map((entry) => ({...entry, kind: "task", isDraft: true}))]
    .sort((left, right) => (left.start ?? "").localeCompare(right.start ?? ""));
  renderEvents(get("#current-events"), events.map((event) => ({
    ...event, hasConflict: conflictingIds.has(event.id),
  })), [], true);
  get("#empty-day").hidden = events.length > 0;
  renderConflictNote(conflicts);
}

function renderConflictNote(conflicts) {
  const note = get("#conflict-note");
  note.hidden = conflicts.length === 0;
  note.replaceChildren();
  if (note.hidden) return;

  const pairs = element("ul", "");
  conflicts.forEach(([first, second]) => pairs.append(element("li", "",
    `${first.title || "Untitled event"} overlaps ${second.title || "Untitled event"}.`)));
  const selected = conflicts.find((pair) => pair.includes(draft));
  let guidance = "Select a draft to review its timing.";
  if (selected) {
    const other = selected.find((event) => event !== draft);
    if (drafts.includes(other)) {
      guidance = "Change the date or time of either draft, or discard one, before previewing.";
    } else if (other.fixed || protectedIds.has(other.id)) {
      guidance = `${other.title} is fixed or protected. Change the draft’s date or time, or discard it.`;
    } else {
      guidance = "Edit the draft, or preview moving the existing event.";
    }
  }
  note.append(element("strong", "", "Which event should move?"), pairs, element("p", "", guidance));
}

function showFeedback(message, isError = false) {
  feedback.textContent = message;
  feedback.classList.toggle("error", isError);
  feedback.hidden = !message;
}

function setBusy(nextBusy) {
  busy = nextBusy;
  submit.disabled = busy;
  [selectedDate, previousDay, nextDay, todayButton].forEach((control) => {
    control.disabled = busy;
  });
  accept.disabled = busy;
  reject.disabled = busy;
  request.readOnly = busy;
  scenarioButtons.forEach((button) => { button.disabled = busy; });
  document.querySelectorAll(".event-controls input, .protect-button, #draft-form input, .draft-choice, #discard, #preview").forEach((control) => {
    control.disabled = busy || Boolean(proposal);
  });
  submit.textContent = busy ? "Reading…" : "Send";
  preview.textContent = busy ? "Checking schedule…" : "Preview schedule";
}

function showStep() {
  requestPanel.hidden = Boolean(draft);
  draftPanel.hidden = !draft || Boolean(proposal);
  proposalPanel.hidden = !proposal;
  const draftDayNote = get("#draft-day-note");
  draftDayNote.hidden = !draft || draft.date === demo.date;
  if (!draftDayNote.hidden) draftDayNote.textContent = `Your draft is still scheduled for ${draft.date}.`;
  renderCalendar();
  renderDraftChoices();
  setBusy(busy);
}

async function requestJSON(path, payload) {
  let response;
  let result;
  try {
    response = await fetch(path, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload),
    });
    result = await response.json();
  } catch {
    throw new Error("Could not reach the calendar planner. Check that the local server is running.");
  }
  if (!response.ok) {
    const error = new Error(result.error || "The calendar planner could not complete the request.");
    error.status = response.status;
    throw error;
  }
  return result;
}

const draftFields = Object.fromEntries(["date", "title", "duration", "importance", "start", "end", "deadline", "location"]
  .map((name) => [name, get(`#draft-${name}`)]));
const inputLabels = {task: "Task", email: "Email", notice: "Notice"};

function fillDraftForm() {
  for (const [name, field] of Object.entries(draftFields)) {
    field.value = draft[name] === "24:00" && field.type === "time" ? "00:00" : (draft[name] ?? "");
  }
}

function renderDraftChoices() {
  const container = get("#draft-choices");
  container.hidden = drafts.length < 2;
  container.replaceChildren(...drafts.map((entry) => {
    const button = element("button", "quiet-button draft-choice",
      `${entry.title || "Untitled event"} · ${entry.date}`);
    button.type = "button";
    button.disabled = busy;
    button.setAttribute("aria-pressed", entry === draft);
    button.addEventListener("click", async () => {
      draft = entry;
      fillDraftForm();
      await changeDay(entry.date);
      showFeedback("");
      showStep();
      draftFields.title.focus();
    });
    return button;
  }));
}

function removeActiveDraft() {
  drafts = drafts.filter((entry) => entry !== draft);
  draft = drafts[0];
  if (draft) fillDraftForm();
  else request.value = "";
}

async function addDraft(scenario = null) {
  const text = request.value.trim();
  if (busy || !text) return;
  showFeedback("");
  setBusy(true);
  try {
    const result = await requestJSON("/api/draft", {text, scenario, date: demo.date});
    const extracted = (result.drafts || [result.draft]).map((entry, index) => ({...entry, id: `draft-${index}`}));
    if (extracted[0].date !== demo.date) await fetchDay(extracted[0].date);
    drafts = extracted;
    draft = drafts[0];
    fillDraftForm();
    get("#draft-source").textContent = `${inputLabels[result.input_type] || "Task"} · ${result.parser}`;
  } catch (error) {
    showFeedback(error.message, true);
  } finally {
    setBusy(false);
  }
  showStep();
  if (draft) draftFields.title.focus();
}

requestForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!request.value.trim()) return showFeedback("Enter a task, email or notice.", true);
  addDraft();
});

request.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  if (!busy) requestForm.requestSubmit();
});

scenarioButtons.forEach((button) => button.addEventListener("click", () => {
  const scenario = button.dataset.scenario;
  request.value = demo.examples[scenario];
  addDraft(scenario);
}));

draftForm.addEventListener("input", (event) => {
  if (event.target === draftFields.date) return;
  if (event.target === draftFields.end && draftFields.start.value && draftFields.end.value) {
    const end = timeInMinutes(draftFields.end.value) || 1440;
    const length = end - timeInMinutes(draftFields.start.value);
    draftFields.duration.value = length > 0 ? length : "";
  } else if (event.target === draftFields.start || event.target === draftFields.duration) {
    const duration = draftFields.duration.valueAsNumber;
    const end = draftFields.start.value && timeInMinutes(draftFields.start.value) + duration;
    draftFields.end.value = duration > 0 && end && end <= 1440 ? clockTime(end % 1440) : "";
  }
  draft.title = draftFields.title.value.trim();
  draft.duration = draftFields.duration.valueAsNumber || null;
  draft.importance = draftFields.importance.value === "" ? null : draftFields.importance.valueAsNumber;
  draft.start = draftFields.start.value || null;
  draft.end = draftFields.end.value === "00:00" ? "24:00" : (draftFields.end.value || null);
  draft.deadline = draftFields.deadline.value === "00:00" ? "24:00" : (draftFields.deadline.value || null);
  draft.location = draftFields.location.value.trim();
  renderCalendar();
  renderDraftChoices();
  showFeedback("");
});

draftForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy || !draft) return;
  showFeedback("");
  setBusy(true);
  try {
    if (demo.date !== draft.date) await fetchDay(draft.date);
    if (drafts.some((entry) => entry !== draft && entry.date === draft.date && overlaps(draft, entry))) {
      throw new Error("Choose which draft to move or discard before previewing.");
    }
    proposal = await requestJSON("/api/proposal", {draft, date: demo.date, revision: demo.revision});
    get("#reason").textContent = proposal.reason;
    get("#proposal-source").textContent = `Importance ${proposal.importance}/100`;
    renderEvents(get("#proposed-events"), proposal.events, proposal.changes);
  } catch (error) {
    await showSaveError(error);
  } finally {
    setBusy(false);
  }
  showStep();
  if (proposal) proposalPanel.focus();
});

get("#discard").addEventListener("click", () => {
  removeActiveDraft();
  showFeedback("");
  showStep();
  (draft ? draftFields.title : request).focus();
});

reject.addEventListener("click", () => {
  proposal = undefined;
  showStep();
  showFeedback("Proposal rejected. You can still edit or discard the draft.");
  preview.focus();
});

accept.addEventListener("click", async () => {
  if (busy || !proposal) return;
  setBusy(true);
  try {
    applyDay(await requestJSON("/api/accept", {draft, date: demo.date, revision: demo.revision}));
    proposal = undefined;
    removeActiveDraft();
    showFeedback("Accepted. Changes saved to your calendar.");
  } catch (error) {
    await showSaveError(error);
  } finally {
    busy = false;
    showStep();
  }
  (draft ? draftFields.title : request).focus();
});

function applyDay(data) {
  demo = data;
  current = data.events;
  protectedIds.clear();
  data.protected_ids.forEach((id) => protectedIds.add(id));
  selectedDate.value = data.date;
  const url = new URL(location.href);
  url.searchParams.set("date", data.date);
  history.replaceState(null, "", url);
  const day = new Date(`${data.date}T12:00:00Z`);
  get("#day-label").textContent = new Intl.DateTimeFormat("en-GB", {
    weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: data.timezone,
  }).format(day);
  get("#window-label").textContent = `24/7 · London time`;
}

async function fetchDay(date) {
  const query = date ? `?date=${encodeURIComponent(date)}` : "";
  const response = await fetch(`/api/calendar${query}`);
  if (!response.ok) throw new Error("Could not load the selected day.");
  applyDay(await response.json());
}

async function showSaveError(error) {
  if (error.status === 409) {
    proposal = undefined;
    try {
      await fetchDay(demo.date);
    } catch {
      showFeedback("Could not refresh the calendar. Reload the page and try again.", true);
      return;
    }
  }
  showFeedback(error.message, true);
}

async function savePreference(eventId, preference, controlLabel) {
  if (busy || proposal) return;
  setBusy(true);
  try {
    applyDay(await requestJSON("/api/preferences", {
      date: demo.date, revision: demo.revision, event_id: eventId, ...preference,
    }));
    showFeedback("Event settings saved.");
  } catch (error) {
    await showSaveError(error);
  } finally {
    busy = false;
    showStep();
  }
  const control = [...document.querySelectorAll(".event-controls [aria-label]")]
    .find((element) => element.getAttribute("aria-label") === controlLabel);
  control?.focus();
}

async function changeDay(target, retargetDraft = false) {
  if (busy || !target) return;
  if (target === demo.date && (!retargetDraft || target === draft.date)) return;
  setBusy(true);
  try {
    if (target !== demo.date) await fetchDay(target);
    if (retargetDraft) draft.date = demo.date;
    proposal = undefined;
    showFeedback("");
  } catch (error) {
    showFeedback(error.message || "Could not load the selected day.", true);
  } finally {
    selectedDate.value = demo.date;
    if (draft) draftFields.date.value = draft.date;
    busy = false;
    showStep();
  }
}

function adjacentDay(days) {
  const value = new Date(`${demo.date}T12:00:00Z`);
  value.setUTCDate(value.getUTCDate() + days);
  return value.toISOString().split("T")[0];
}

selectedDate.addEventListener("change", () => changeDay(selectedDate.value));
todayButton.addEventListener("click", () => changeDay(demo.today));
previousDay.addEventListener("click", () => changeDay(adjacentDay(-1)));
nextDay.addEventListener("click", () => changeDay(adjacentDay(1)));
draftFields.date.addEventListener("change", () => changeDay(draftFields.date.value, true));

async function loadCalendar() {
  try {
    await fetchDay(new URL(location.href).searchParams.get("date"));
    get("#parser-note").textContent = demo.model_enabled
      ? "Labeled dates and times are read locally. Other text may be sent to DeepSeek."
      : "Emails and notices can be read locally when they have separate Date and Time lines.";
    busy = false;
    showStep();
  } catch {
    showFeedback("Could not load the demo calendar. Reload the page once the local server is running.", true);
  }
}

loadCalendar();
