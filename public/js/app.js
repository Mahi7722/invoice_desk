// Decides which screen to show, and starts new runs.
import { h, swap, getJSON } from "/js/dom.js";
import { home } from "/js/home.js";
import { dashboard } from "/js/dashboard.js";
import { records } from "/js/records.js";
import { RunView } from "/js/run.js";

const view = document.getElementById("view");
let state, current, message = "", quiet = false;

function tab(name) {
  document.querySelectorAll("[data-tab]").forEach((a) => (a.dataset.tab === name ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
}

async function begin(choice) {
  current?.close();
  const form = new FormData();
  if (choice.sample) form.set("sample", choice.sample);
  else form.set("file", choice.file, choice.file.name);
  tab("home");
  scrollTo(0, 0);
  swap(view, h("div", { class: "wrap board" }, h("p", { class: "soft" }, "Opening the invoice…")));
  const run = (current = new RunView(view, state.history_lasting));
  run.again = () => begin(choice);
  quiet = true;
  if (location.hash !== "#/run/new") location.hash = "#/run/new";
  setTimeout(() => (quiet = false), 60);
  try {
    await run.live(form, choice.file);
  } catch (problem) {
    if (run.closed) return;
    message = problem.message;
    location.hash = "#/";
  }
}

async function route() {
  if (quiet) return;
  const [, page = "", arg] = location.hash.split("/");
  current?.close();
  current = null;
  scrollTo(0, 0);
  try {
    if (page === "dashboard") { tab("dashboard"); document.title = "Dashboard, Invoice Desk"; await dashboard(view); }
    else if (page === "records") { tab("records"); document.title = "Records, Invoice Desk"; await records(view, arg); }
    else if (page === "run" && arg && arg !== "new") {
      tab("dashboard");
      document.title = "Invoice Desk";
      const run = (current = new RunView(view, state.history_lasting));
      await run.replay(await getJSON(`/api/runs/${encodeURIComponent(arg)}`));
    } else {
      tab("home");
      document.title = "Invoice Desk";
      swap(view, home(state, begin, message));
      message = "";
    }
  } catch (problem) {
    swap(view, h("div", { class: "wrap board" }, h("h1", {}, "This page didn't load"), h("p", { style: { margin: "10px 0 18px" } }, problem.message), h("a", { class: "btn", href: "#/" }, "Go to the tray")));
  }
}

// The small light in the corner: is everything connected?
function healthLight() {
  const box = document.getElementById("health"), all = state.ai_ready && state.history_lasting;
  const word = !state.ai_ready ? "AI reader not connected" : all ? "All connected" : "History not saved";
  const button = h("button", { type: "button", "aria-expanded": "false" }, h("span", { class: `lamp ${!state.ai_ready ? "off" : all ? "on" : "part"}` }), h("span", {}, word));
  const result = h("p", { class: "soft", hidden: true, style: { marginTop: "10px", fontSize: "15px" } });
  const test = h("button", { class: "btn small", type: "button", onclick: async () => {
    test.disabled = true; test.textContent = "Testing…"; result.hidden = false; result.textContent = "Asking the AI for a one-word answer.";
    try { const { ai_test } = await getJSON("/api/health?ai=1"); result.textContent = ai_test.message; } catch (e) { result.textContent = e.message; }
    test.disabled = false; test.textContent = "Test the AI reader";
  } }, "Test the AI reader");
  const row = (on, title, text, otherwise = "off") => h("li", {}, h("span", { class: `lamp ${on ? "on" : otherwise}` }), h("div", {}, title, h("div", { class: "soft" }, text)));
  const panel = h("div", { class: "panel", hidden: true }, h("h3", {}, "What's connected"), h("ul", {},
    row(state.ai_ready, "AI reader", state.ai_ready ? `${state.ai_model}, with backups if it's busy` : "Add GEMINI_API_KEY in Vercel, then deploy again"),
    row(state.history_lasting, "Run history", state.history_lasting ? "Saved in the Upstash database" : "Temporary. Connect Upstash in Vercel to keep it", "part")), test, result);
  const toggle = (on) => { panel.hidden = !on; button.setAttribute("aria-expanded", String(on)); };
  button.addEventListener("click", (e) => { e.stopPropagation(); toggle(panel.hidden); });
  panel.addEventListener("click", (e) => e.stopPropagation());
  document.addEventListener("click", () => toggle(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggle(false); });
  swap(box, button, panel);
}

// Clicking the tab you're already on starts that screen again.
document.querySelector(".bar").addEventListener("click", (e) => { const a = e.target.closest("a"); if (a && a.getAttribute("href") === location.hash) route(); });
addEventListener("hashchange", route);

try {
  state = await getJSON("/api/state");
  healthLight();
  await route();
} catch (problem) {
  swap(view, h("div", { class: "wrap board" }, h("h1", {}, "Invoice Desk didn't start"), h("p", { style: { marginTop: "10px" } }, problem.message)));
}
