// Lets people in, decides which screen to show, and starts new runs.
import { h, swap, getJSON, post } from "/js/dom.js";
import { login } from "/js/login.js";
import { Warehouse } from "/js/warehouse.js";
import { Helper } from "/js/helper.js";
import { Today } from "/js/home.js";
import { dashboard } from "/js/dashboard.js";
import { Records } from "/js/records.js";
import { RunView } from "/js/run.js";

const view = document.getElementById("view"), helper = new Helper();
let state, current, message = "", quiet = false;
const remember = { get: (k) => { try { return sessionStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { v === null ? sessionStorage.removeItem(k) : sessionStorage.setItem(k, v); } catch { /* Private windows may refuse. */ } } };

function tab(name) {
  document.querySelectorAll("[data-tab]").forEach((a) => (a.dataset.tab === name ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
}

async function begin(choice) {
  current?.close();
  const form = new FormData();
  if (choice.sample) form.set("sample", choice.sample);
  else if (choice.mail) form.set("mail", choice.mail);
  else form.set("file", choice.file, choice.file.name);
  tab("home");
  scrollTo(0, 0);
  swap(view, h("div", { class: "wrap board" }, h("p", { class: "soft" }, "Opening the invoice…")));
  const run = (current = new RunView(view, state.history_lasting));
  if (choice.mail) run.fileUrl = `/api/inbox/${choice.mail}/file`;
  run.again = () => begin(choice);
  run.handoff = () => leave("warehouse");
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
  if (quiet || !state?.me) return;
  const [, page = "", arg, more] = location.hash.split("/");
  current?.close();
  current = null;
  scrollTo(0, 0);
  try {
    if (state.me.role === "warehouse") { document.title = "Warehouse, Invoice Desk"; await (current = new Warehouse(view)).open(); return; }
    if (page === "dashboard") { tab("dashboard"); document.title = "Dashboard, Invoice Desk"; await dashboard(view, arg); }
    else if (page === "records") { tab("records"); document.title = "Records, Invoice Desk"; await (current = new Records(view, arg, more, state)).open(); }
    else if (page === "run" && arg && arg !== "new") {
      tab("dashboard");
      document.title = "Invoice Desk";
      const run = (current = new RunView(view, state.history_lasting));
      run.handoff = () => leave("warehouse");
      await run.replay(await getJSON(`/api/runs/${encodeURIComponent(arg)}`));
    } else {
      tab("home");
      document.title = "Invoice Desk";
      const said = message;
      message = "";
      await (current = new Today(view, state, begin, said)).open();
    }
  } catch (problem) {
    if (problem.status === 401) return door();
    swap(view, h("div", { class: "wrap board" }, h("h1", {}, "This page didn't load"), h("p", { style: { margin: "10px 0 18px" } }, problem.message), h("a", { class: "btn", href: "#/" }, "Go to today")));
  }
}

// The small light in the corner: is everything connected?
function healthLight() {
  const box = document.getElementById("health"), all = state.ai_ready && state.history_lasting && state.inbox;
  const word = !state.ai_ready ? "AI reader not connected" : all ? "All connected" : !state.history_lasting ? "History not saved" : "Inbox not connected";
  const button = h("button", { type: "button", "aria-expanded": "false" }, h("span", { class: `lamp ${!state.ai_ready ? "off" : all ? "on" : "part"}` }), h("span", {}, word));
  const result = h("p", { class: "soft", hidden: true, style: { marginTop: "10px", fontSize: "15px" } });
  const test = h("button", { class: "btn small", type: "button", onclick: async () => {
    test.disabled = true; test.textContent = "Testing…"; result.hidden = false; result.textContent = "Asking the AI for a one-word answer.";
    try { const { ai_test } = await getJSON("/api/health?ai=1"); result.textContent = ai_test.message; } catch (e) { result.textContent = e.message; }
    test.disabled = false; test.textContent = "Test the AI reader";
  } }, "Test the AI reader");
  const fresh = h("button", { class: "linklike", type: "button", style: { marginTop: "14px", fontSize: "15px" }, onclick: async () => {
    if (!confirm("Clear every past run and count, and put the emailed invoices back as new? The company records stay as they are.")) return;
    try { await post("/api/runs/clear"); toggle(false); route(); } catch (e) { result.hidden = false; result.textContent = e.message; }
  } }, "Start fresh: clear every past run");
  const row = (on, title, text, otherwise = "off") => h("li", {}, h("span", { class: `lamp ${on ? "on" : otherwise}` }), h("div", {}, title, h("div", { class: "soft" }, text)));
  const panel = h("div", { class: "panel", hidden: true }, h("h3", {}, "What's connected"), h("ul", {},
    row(state.ai_ready, "AI reader", state.ai_ready ? `${state.ai_model}, with backups if it's busy` : "Add GEMINI_API_KEY in Vercel, then deploy again"),
    row(state.history_lasting, "Run history", state.history_lasting ? "Saved in the Upstash database" : "Temporary. Connect Upstash in Vercel to keep it", "part"),
    row(state.inbox, "Shared inbox", state.inbox ? state.inbox_address : "Add INBOX_EMAIL and INBOX_PASSWORD in Vercel, then deploy again", "part")), test, result, fresh);
  const toggle = (on) => { panel.hidden = !on; button.setAttribute("aria-expanded", String(on)); };
  button.addEventListener("click", (e) => { e.stopPropagation(); toggle(panel.hidden); });
  panel.addEventListener("click", (e) => e.stopPropagation());
  document.addEventListener("click", () => toggle(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggle(false); });
  swap(box, button, panel);
}

// ---- Coming in and going out
function door(first) {
  current?.close();
  current = null;
  state.me = null;
  document.body.className = "outside";
  helper.leave();
  document.title = "Log in, Invoice Desk";
  scrollTo(0, 0);
  login(view, state, (me) => { state.me = me; enter(); }, first);
}
async function leave(next) {
  remember.set(`desk.${state.me.role}`, location.hash);
  await post("/api/logout").catch(() => {});
  door(next);
}
async function enter() {
  const finance = state.me.role === "finance";
  document.body.className = state.me.role;
  swap(document.getElementById("who"), h("span", {}, state.me.name, h("small", {}, state.me.title)), h("button", { type: "button", onclick: () => leave(finance ? "warehouse" : "finance") }, "Log out"));
  helper.enter(state.me.role);
  if (finance) healthLight();
  else swap(document.getElementById("health"));
  // Come back to the page this login left, such as the invoice that was waiting for the warehouse.
  const back = remember.get(`desk.${state.me.role}`);
  remember.set(`desk.${state.me.role}`, null);
  const to = finance && /^#\/(run\/[0-9a-f]+|dashboard|records)/.test(back || "") ? back : finance && /^#\/(run\/[0-9a-f]+|dashboard|records)/.test(location.hash) ? location.hash : "#/";
  if (location.hash !== to) { quiet = true; location.hash = to; setTimeout(() => (quiet = false), 60); await new Promise((r) => setTimeout(r, 70)); }
  await route();
  if (!finance) return;
  // A connected sheet is the main copy, so match it each time Finance opens the site.
  getJSON("/api/today").then(async ({ records }) => { if (records.source.kind === "sheet") { const r = await post("/api/records/refresh"); if (r.changes.length && current?.open && !current.busy && !(current instanceof RunView)) route(); } }).catch(() => {});
}

// Clicking the tab you're already on starts that screen again.
document.querySelector(".bar").addEventListener("click", (e) => { const a = e.target.closest("a"); if (a && a.getAttribute("href") === location.hash) route(); });
addEventListener("hashchange", route);

try {
  state = await getJSON("/api/state");
  // "New" means it arrived after the last time this browser had the site open.
  try { state.since = localStorage.getItem("desk.last"); localStorage.setItem("desk.last", new Date().toISOString()); } catch { state.since = null; }
  if (state.me) await enter();
  else door();
} catch (problem) {
  swap(view, h("div", { class: "wrap board" }, h("h1", {}, "Invoice Desk didn't start"), h("p", { style: { marginTop: "10px" } }, problem.message)));
}
