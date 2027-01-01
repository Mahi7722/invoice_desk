// Small helpers. Text always goes in as text, never as HTML, because invoices come from outsiders.

export function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "style") Object.assign(el.style, value);
    else if (key === "vars") for (const [k, v] of Object.entries(value)) el.style.setProperty(k, v);
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? "" : value);
  }
  add(el, kids);
  return el;
}

export function add(el, kids) {
  for (const kid of [kids].flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

export const swap = (el, ...kids) => add((el.replaceChildren(), el), kids);

const SHAPES = {
  pass: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  note: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 7.8v.2"/>',
  review: '<path d="M12 5v8.5M12 18v.2"/>',
  reviewFull: '<path d="M12 3.5 2.8 19.5h18.4z"/><path d="M12 10v4.5M12 17v.2"/>',
  fail: '<path d="m6.5 6.5 11 11M17.5 6.5l-11 11"/>',
  tick: '<circle cx="12" cy="12" r="9"/><path d="m8 12.3 2.8 2.8L16.2 9.5"/>',
  cross: '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6M15 9l-6 6"/>',
  down: '<path d="m6 9.5 6 6 6-6"/>',
  mail: '<rect x="3.5" y="5.5" width="17" height="13" rx="1.5"/><path d="m4 7 8 6 8-6"/>',
  sheet: '<rect x="4" y="4" width="16" height="16" rx="1.5"/><path d="M4 9.5h16M4 14.8h16M10 9.5V20"/>',
  refresh: '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3L19.5 9"/><path d="M19.5 4.5V9H15"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  chat: '<path d="M4 5.5h16v11H11l-4.5 3.5v-3.5H4z"/><path d="M8 9.5h8M8 12.8h5"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5.3l3.4 2"/>',
  eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
  eyeOff: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/><path d="m4.5 3.5 15 17"/>',
  scan: '<path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16"/><path d="M8.5 9h7M8.5 12h7M8.5 15h4"/>',
  bill: '<path d="M6 3.5h12v17l-3-1.8-3 1.8-3-1.8-3 1.8z"/><path d="M9 8h6M9 11.5h6"/>',
  shop: '<path d="M4.5 11v8.5h15V11"/><path d="M3 9.5 5 4.5h14l2 5a3 3 0 0 1-6 0 3 3 0 0 1-6 0 3 3 0 0 1-6 0z"/><path d="M10 19.5v-4.5h4v4.5"/>',
  find: '<circle cx="10.5" cy="10.5" r="6.3"/><path d="m15.3 15.3 5 5"/>',
  compare: '<path d="M4 8.5h15M15.5 5 19 8.5 15.5 12M20 15.5H5M8.5 12 5 15.5 8.5 19"/>',
  box: '<path d="m4 7.8 8-4.3 8 4.3v8.4l-8 4.3-8-4.3z"/><path d="m4 7.8 8 4.4 8-4.4M12 12.2v8.3"/>',
  stamp: '<path d="M9.7 13.5c0-2-1.9-3.1-1.9-5.6a4.2 4.2 0 0 1 8.4 0c0 2.5-1.9 3.6-1.9 5.6"/><path d="M5 17c0-2 1.4-3.5 3.4-3.5h7.2c2 0 3.4 1.5 3.4 3.5zM5 20.5h14"/>',
  download: '<path d="M12 4v11.5M7.5 11l4.5 4.5 4.5-4.5M4.5 19.5h15"/>',
  upload: '<path d="M12 16V4.5M7.5 9 12 4.5 16.5 9"/><path d="M4.5 15v4.5h15V15"/>',
};
export function icon(name, cls = "") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  if (cls) svg.setAttribute("class", cls);
  svg.innerHTML = `<g fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">${SHAPES[name] || ""}</g>`;
  return svg;
}
export const STATUS = {
  approved: { word: "Approved", icon: "tick" },
  review: { word: "Needs review", icon: "reviewFull" },
  waiting: { word: "On hold", icon: "clock" },
  rejected: { word: "Rejected", icon: "cross" },
};
// An invoice that only waits for the warehouse isn't Finance's to answer, so it gets its own word and colour.
export const stateOf = (x) => (x.status === "review" && x.issue === "not_received" ? "waiting" : x.status);
export const stateTag = (status) => h("span", { class: `state ${status}` }, icon(STATUS[status].icon), STATUS[status].word);

export function inr(n) {
  if (n === null || n === undefined) return "Not given";
  return "₹" + Number(n).toLocaleString("en-IN", { minimumFractionDigits: Number.isInteger(+Number(n).toFixed(2)) ? 0 : 2, maximumFractionDigits: 2 });
}
export function shortInr(n) {
  if (n >= 1e7) return `₹${(n / 1e7).toFixed(2)} crore`;
  if (n >= 1e5) return `₹${(n / 1e5).toFixed(2)} lakh`;
  return inr(Math.round(n));
}
export const count = (n) => Number(n).toLocaleString("en-IN");
const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
export const niceDate = (iso) => (iso ? day.format(new Date(iso.length === 10 ? iso + "T12:00:00" : iso)).replace("Sept", "Sep") : "Not given");
export const clock = (iso) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
export function when(iso) {
  const d = new Date(iso), today = new Date();
  return d.toDateString() === today.toDateString() ? `Today, ${clock(iso)}` : `${d.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}, ${clock(iso)}`;
}
export function ago(iso) {
  if (!iso) return "";
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m} minute${m === 1 ? "" : "s"} ago`;
  if (m < 60 * 24) { const n = Math.round(m / 60); return `${n} hour${n === 1 ? "" : "s"} ago`; }
  const d = Math.round(m / 1440);
  return d < 7 ? `${d} day${d === 1 ? "" : "s"} ago` : niceDate(iso);
}
export const shortDay = (iso) => niceDate(iso).replace(/ \d{4}$/, "");
export const many = (n, word, words = word + "s") => `${count(n)} ${n === 1 ? word : words}`;
export const localDay = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
export const post = (url, body) => getJSON(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });

export const seconds = (ms) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : ms >= 1 ? `${Math.round(ms)} ms` : "under 1 ms");

export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
export const wait = (ms) => new Promise((done) => setTimeout(done, calm() ? 0 : ms));

let opening = 0;
export async function getJSON(url, options) {
  let r;
  // On a slow connection, a thin moving line under the menu shows that the page is on its way.
  const page = /^\/api\/(today|runs|records|warehouse)/.test(url) && !options, line = page && setTimeout(() => document.body.classList.add("loading"), 450);
  if (page) opening += 1;
  try { r = await fetch(url, options); } catch { throw new Error("Can't reach the server. Check your connection and try again."); } finally {
    if (page) { clearTimeout(line); opening -= 1; if (!opening) document.body.classList.remove("loading"); }
  }
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(body.error || "The server didn't answer properly. Try again."), { status: r.status });
  return body;
}
