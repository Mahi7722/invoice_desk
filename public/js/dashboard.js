// Every past run: four totals and the full list.
import { h, swap, icon, getJSON, inr, shortInr, count, many, when, shortDay, stateOf, stateTag } from "/js/dom.js";

const share = (a, b) => (b ? Math.round((a / b) * 100) : 0);
const sum = (rows, key) => rows.reduce((t, r) => t + (r[key] || 0), 0);
const money = (rows, key) => sum(rows.filter((r) => (r.currency || "INR") === "INR"), key);

export async function dashboard(root, start = "all") {
  const { runs, lasting } = await getJSON("/api/runs");
  const page = h("div", { class: "wrap board" });
  swap(root, page);
  const top = h("div", { class: "top" }, h("h1", {}, "Dashboard"), h("a", { class: "btn primary", href: "#/" }, "Check an invoice"));
  const note = lasting ? null : h("p", { class: "notice" }, "These runs are in temporary memory and will disappear. Connect the Upstash database in Vercel to keep them.");
  if (!runs.length) {
    swap(page, top, note, h("div", { class: "empty" }, h("h2", {}, "No invoices checked yet"), h("p", { style: { marginTop: "6px" } }, "Run one of the samples and it will show up here with its decision and reasons."), h("a", { class: "btn", href: "#/" }, "Pick a sample")));
    return;
  }
  const invoices = runs.filter((r) => !r.again);  // Checking an invoice twice doesn't mean paying it twice, so the totals count it once.
  const by = (s) => invoices.filter((r) => r.status === s), speed = (sum(runs, "seconds") / runs.length).toFixed(1);
  const ok = by("approved"), waiting = by("review"), no = by("rejected"), alone = ok.filter((r) => r.by === "app");
  const settled = ok.filter((r) => r.paid_on), owed = ok.filter((r) => !r.paid_on).sort((a, b) => ((a.pay_by || "9") < (b.pay_by || "9") ? -1 : 1));
  const figure = (label, value, small) => h("div", {}, h("dt", {}, label), h("dd", {}, value, small ? h("small", {}, small) : null));
  const figs = h("dl", { class: "figs four" },
    figure("Invoices checked", count(invoices.length), runs.length > invoices.length ? `${count(runs.length)} checks, ${speed} s each` : `${speed} s each on average`),
    figure("Approved automatically", `${share(alone.length, invoices.length)}%`, `${count(alone.length)} of ${count(invoices.length)}`),
    figure("To pay", shortInr(money(owed, "paid")), owed.length ? `${many(owed.length, "invoice")}${owed[0].pay_by ? `, next due ${shortDay(owed[0].pay_by)}` : ""}` : null),
    figure("Held back", shortInr(money([...waiting, ...no], "total")), waiting.length + no.length ? [[waiting.length, "waiting"], [no.length, "rejected"]].filter(([n]) => n).map(([n, w]) => `${count(n)} ${w}`).join(", ") : null));

  const sets = { all: runs, review: waiting.filter((r) => stateOf(r) === "review"), counting: waiting.filter((r) => stateOf(r) === "waiting"), owed, paid: settled, rejected: no };
  let pick = sets[start] ? start : "all", words = "";
  const table = h("tbody");
  const chips = [["all", "All"], ["review", "Needs review"], ["counting", "On hold"], ["owed", "To pay"], ["paid", "Paid"], ["rejected", "Rejected"]].map(([id, label]) =>
    h("button", { class: "chip", type: "button", "aria-pressed": String(id === pick), onclick: (e) => { pick = id; chips.forEach((c) => c.setAttribute("aria-pressed", String(c === e.currentTarget))); draw(); } }, `${label} ${count(sets[id].length)}`));
  const find = h("input", { class: "find", type: "search", placeholder: "Find a vendor or invoice number", "aria-label": "Find a vendor or invoice number", oninput: (e) => { words = e.target.value.trim().toLowerCase(); draw(); } });
  // Downloads what's on screen: the same filter and the same search.
  const save = h("a", { class: "btn", download: "" }, icon("download"), "Export to Excel");
  const draw = () => {
    save.href = `/api/runs/export?show=${pick}&find=${encodeURIComponent(words)}`;
    const rows = sets[pick].filter((r) => (!words || `${r.vendor} ${r.invoice_number} ${r.name} ${r.from || ""}`.toLowerCase().includes(words)));
    save.hidden = !rows.length;
    swap(table, rows.length ? rows.map((r) => {
      const link = `#/run/${r.id}`;
      return h("tr", { class: "go", onclick: () => { location.hash = link; } },
        h("td", {}, h("a", { href: link, onclick: (e) => e.stopPropagation() }, r.vendor || "Unknown vendor"), h("small", {}, r.invoice_number || "No number")),
        h("td", { class: "num" }, r.currency && r.currency !== "INR" && r.total !== null ? `${r.currency} ${count(r.total)}` : inr(r.total)), h("td", {}, stateTag(stateOf(r))),
        h("td", {}, r.status === "approved" ? (r.by === "person" ? (r.label === "Approved in part" ? "Part paid, by a person" : "Cleared by a person") : "Every check passed") : r.label),
        h("td", {}, r.again ? h("span", { class: "soft" }, r.again === "later" ? "Checked again" : "Checked before") : r.status !== "approved" ? "" : r.paid_on ? `Paid ${shortDay(r.paid_on)}` : r.pay_by ? `Due ${shortDay(r.pay_by)}` : "Not paid yet"),
        h("td", { class: "figures" }, when(r.at), h("small", {}, r.source === "sample" ? "Sample" : r.source === "email" ? `Email, ${r.from}` : "Upload")));
    }) : h("tr", {}, h("td", { colspan: 6, class: "soft" }, "No runs match. Clear the search or pick another filter.")));
  };
  draw();
  swap(page, top, note, figs, h("div", { class: "filters" }, chips, find, save),
    h("div", { class: "scroll" }, h("table", { class: "ledger" }, h("caption", { class: "visually-hidden" }, "Every invoice checked"), h("thead", {}, h("tr", {}, h("th", {}, "Invoice"), h("th", { class: "num" }, "Total"), ["Decision", "Reason", "Payment", "Checked"].map((t) => h("th", {}, t)))), table)));
  if (start !== "all") page.querySelector(".filters").scrollIntoView({ block: "start" });
}
