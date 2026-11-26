const get = (selector) => document.querySelector(selector);
const request = get("#request");
const feedback = get("#feedback");
const requestPanel = get(".request-panel");
const proposalPanel = get("#proposal");
const scenarioButtons = [...document.querySelectorAll("[data-scenario]")];
const reset = get("#reset");
const submit = get("#propose");
let demo;
let current = [];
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

function durationLabel(duration) {
  const hours = Math.floor(duration / 60);
  const minutes = duration % 60;
  return [hours && `${hours}h`, minutes && `${minutes}m`].filter(Boolean).join(" ") || "0h";
}

function renderEvents(target, events, changes = [], editable = false) {
  const byId = new Map(changes.map((change) => [change.id, change]));
  const items = events.map((event) => {
    const row = element("li", "event");
    const time = element("span", "event-time", `${event.start}–${event.end}`);
    const card = element("div", "event-card");
    card.dataset.kind = event.kind;
    const change = byId.get(event.id);
    const details = element("div", "event-meta");
    if (change?.type === "moved") {
      details.append(element("strong", "", "Moved"), ` · Was ${change.before}`);
    } else if (change?.type === "added") {
      details.append(element("strong", "", "New"), event.fixed ? " · Fixed time" : ` · Due ${event.deadline}`);
    } else {
      details.textContent = event.fixed ? "Fixed commitment" : `${event.priority[0].toUpperCase()}${event.priority.slice(1)} priority`;
    }
    const content = element("div", "event-content");
    content.append(element("p", "event-title", event.title), details);
    card.append(content);
    if (editable && !event.fixed) {
      const protection = element("button", "protect-button");
      protection.type = "button";
      protection.setAttribute("aria-label", `Protect ${event.title}`);
      const updateProtection = () => {
        const active = protectedIds.has(event.id);
        protection.textContent = active ? "Protected" : "Protect";
        protection.setAttribute("aria-pressed", active);
      };
      protection.addEventListener("click", () => {
        if (protectedIds.has(event.id)) {
          protectedIds.delete(event.id);
        } else {
          protectedIds.add(event.id);
        }
        updateProtection();
        showFeedback("");
      });
      updateProtection();
      protection.disabled = busy || Boolean(proposal);
      card.append(protection);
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
  renderEvents(get("#current-events"), current, [], true);
}

function showFeedback(message, isError = false) {
  feedback.textContent = message;
  feedback.classList.toggle("error", isError);
  feedback.hidden = !message;
}

function setBusy(nextBusy) {
  busy = nextBusy;
  submit.disabled = busy;
  reset.disabled = busy;
  request.readOnly = busy;
  scenarioButtons.forEach((button) => { button.disabled = busy; });
  document.querySelectorAll(".protect-button").forEach((button) => {
    button.disabled = busy || Boolean(proposal);
  });
  submit.textContent = busy ? "Checking schedule…" : "Generate proposal";
}

function closeProposal() {
  proposal = undefined;
  proposalPanel.hidden = true;
  requestPanel.hidden = false;
  setBusy(false);
}

async function generateProposal(scenario = null) {
  const text = request.value.trim();
  if (!text || submit.disabled) return;
  showFeedback("");
  setBusy(true);
  let ready = false;
  try {
    const response = await fetch("/api/proposal", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({text, scenario, events: current, protected_ids: [...protectedIds]}),
    });
    const result = await response.json();
    if (!response.ok) {
      showFeedback(result.error || "The planner could not finish the proposal.", true);
      return;
    }
    proposal = result;
    get("#reason").textContent = proposal.reason;
    get("#proposal-source").textContent = `${proposal.parser} · ${proposal.priority} priority`;
    renderEvents(get("#proposed-events"), proposal.events, proposal.changes);
    ready = true;
  } catch {
    showFeedback("The planner could not be reached. Check that the local server is running.", true);
  } finally {
    setBusy(false);
  }
  if (ready) {
    proposalPanel.hidden = false;
    requestPanel.hidden = true;
    proposalPanel.focus();
  }
}

get("#request-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (!request.value.trim()) {
    showFeedback("Enter a task with a duration and a time.", true);
    return;
  }
  generateProposal();
});

scenarioButtons.forEach((button) => button.addEventListener("click", () => {
  const scenario = button.dataset.scenario;
  request.value = demo.examples[scenario];
  generateProposal(scenario);
}));

get("#reject").addEventListener("click", () => {
  closeProposal();
  showFeedback("Proposal rejected. Your calendar stays as it was.");
  submit.focus();
});

get("#accept").addEventListener("click", () => {
  if (!proposal) return;
  current = proposal.events;
  closeProposal();
  renderCalendar();
  request.value = "";
  showFeedback("Accepted. Your demo calendar has been updated.");
  request.focus();
});

reset.addEventListener("click", () => {
  closeProposal();
  current = demo.events;
  protectedIds.clear();
  request.value = "";
  renderCalendar();
  showFeedback("The original demo calendar has been restored.");
});

async function loadCalendar() {
  try {
    const response = await fetch("/api/calendar");
    if (!response.ok) throw new Error("Calendar unavailable");
    demo = await response.json();
    current = demo.events;
    const day = new Date(`${demo.date}T12:00:00Z`);
    get("#day-label").textContent = new Intl.DateTimeFormat("en-GB", {
      weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: demo.timezone,
    }).format(day);
    get("#window-label").textContent = `${demo.start}–${demo.end} · London time`;
    get("#parser-note").textContent = demo.model_enabled ? "Typed requests are sent to DeepSeek for parsing." : "";
    renderCalendar();
    setBusy(false);
  } catch {
    showFeedback("Could not load the demo calendar. Reload the page once the local server is running.", true);
  }
}

loadCalendar();
