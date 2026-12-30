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
  rejected: { word: "Rejected", icon: "cross" },
};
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
export const seconds = (ms) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : ms >= 1 ? `${Math.round(ms)} ms` : "under 1 ms");

export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
export const wait = (ms) => new Promise((done) => setTimeout(done, calm() ? 0 : ms));

export async function getJSON(url, options) {
  let r;
  try { r = await fetch(url, options); } catch { throw new Error("Can't reach the server. Check your connection and try again."); }
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.error || "The server didn't answer properly. Try again.");
  return body;
}
