// Every past run: totals, what's waiting for a person, and the full list.
import { h, swap, getJSON, inr, shortInr, count, when, shortDay, stateOf, stateTag } from "/js/dom.js";

const share = (a, b) => (b ? Math.round((a / b) * 100) : 0);
const sum = (rows, key) => rows.reduce((t, r) => t + (r[key] || 0), 0);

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
  const by = (s) => runs.filter((r) => r.status === s);
  const ok = by("approved"), waiting = by("review"), no = by("rejected"), alone = ok.filter((r) => r.by === "app");
  const held = sum([...waiting, ...no], "total"), settled = ok.filter((r) => r.paid_on), owed = ok.filter((r) => !r.paid_on).sort((a, b) => ((a.pay_by || "9") < (b.pay_by || "9") ? -1 : 1));
  const from = (s) => runs.filter((r) => r.source === s).length;
  const figure = (label, value, small) => h("div", {}, h("dt", {}, label), h("dd", {}, value, small ? h("small", {}, small) : null));
  const figs = h("dl", { class: "figs six" },
    figure("Invoices checked", count(runs.length), [[from("email"), "emailed"], [from("upload"), "uploaded"], [from("sample"), from("sample") === 1 ? "sample" : "samples"]].filter(([n]) => n).map(([n, w]) => `${count(n)} ${w}`).join(", ")),
    figure("Approved automatically", `${share(alone.length, runs.length)}%`, `${count(alone.length)} of ${count(runs.length)}`),
    figure("Approved, not paid", shortInr(sum(owed, "paid")), owed.length ? `${count(owed.length)} to pay${owed[0].pay_by ? `, next due ${shortDay(owed[0].pay_by)}` : ""}` : "nothing to pay"),
    figure("Paid", shortInr(sum(settled, "paid")), `${count(settled.length)} paid`),
    figure("Held back", shortInr(held), `${count(waiting.length)} waiting, ${count(no.length)} rejected`),
    figure("Average time", `${(sum(runs, "seconds") / runs.length).toFixed(1)} s`, "from upload to decision"));

  const reasons = Object.entries([...waiting, ...no].reduce((m, r) => ({ ...m, [r.label]: (m[r.label] || 0) + 1 }), {})).sort((a, b) => b[1] - a[1]);
  const most = reasons[0]?.[1] || 1;
  const left = h("section", {}, h("h2", {}, "Why invoices were held back"), reasons.length
    ? h("ul", { class: "bars" }, reasons.map(([label, n]) => h("li", { title: `${label}: ${n}` }, h("span", {}, label), h("span", { class: "track" }, h("i", { style: { width: `${(n / most) * 100}%` } })), h("span", {}, n))))
    : h("p", { class: "soft", style: { marginTop: "10px" } }, "Nothing has been held back so far."));
  const right = h("section", {}, h("h2", {}, "Waiting for a person"), waiting.length
    ? h("ul", { class: "todo" }, waiting.slice(0, 4).map((r) => h("li", {}, h("a", { href: `#/run/${r.id}` }, h("strong", {}, r.vendor || r.name), h("span", { class: "figures" }, inr(r.total)), h("span", { class: "soft" }, r.question || r.label)))),
      waiting.length > 4 ? h("li", { class: "soft" }, `And ${count(waiting.length - 4)} more in the list below.`) : null)
    : h("p", { class: "soft", style: { marginTop: "10px" } }, "Nothing is waiting."));

  const counting = waiting.filter((r) => stateOf(r) === "waiting"), sets = { all: runs, approved: ok, review: waiting.filter((r) => stateOf(r) === "review"), counting, rejected: no, owed, paid: settled };
  let pick = sets[start] ? start : "all", words = "";
  const table = h("tbody");
  const chips = [["all", "All"], ["review", "Needs review"], ["counting", "Waiting for the warehouse"], ["owed", "To pay"], ["paid", "Paid"], ["approved", "Approved"], ["rejected", "Rejected"]].map(([id, label]) =>
    h("button", { class: "chip", type: "button", "aria-pressed": String(id === pick), onclick: (e) => { pick = id; chips.forEach((c) => c.setAttribute("aria-pressed", String(c === e.currentTarget))); draw(); } }, `${label} ${count(sets[id].length)}`));
  const find = h("input", { class: "find", type: "search", placeholder: "Find a vendor or invoice number", "aria-label": "Find a vendor or invoice number", oninput: (e) => { words = e.target.value.trim().toLowerCase(); draw(); } });
  const draw = () => {
    const rows = sets[pick].filter((r) => (!words || `${r.vendor} ${r.invoice_number} ${r.name} ${r.from || ""}`.toLowerCase().includes(words)));
    swap(table, rows.length ? rows.map((r) => {
      const link = `#/run/${r.id}`;
      return h("tr", { class: "go", onclick: () => { location.hash = link; } },
        h("td", { class: "figures" }, when(r.at)), h("td", {}, h("a", { href: link, onclick: (e) => e.stopPropagation() }, r.vendor || "Unknown vendor")), h("td", {}, r.invoice_number || "None"),
        h("td", { class: "num" }, r.currency && r.currency !== "INR" && r.total !== null ? `${r.currency} ${count(r.total)}` : inr(r.total)), h("td", {}, stateTag(stateOf(r))),
        h("td", {}, r.status === "approved" ? (r.by === "person" ? (r.label === "Approved in part" ? "Part paid, by a person" : "Cleared by a person") : "Every check passed") : r.label),
        h("td", {}, r.status !== "approved" ? h("span", { class: "soft" }, "None") : r.paid_on ? `Paid ${shortDay(r.paid_on)}` : r.pay_by ? h("strong", { style: { fontWeight: 500 } }, `Due ${shortDay(r.pay_by)}`) : "Not paid yet"),
        h("td", {}, r.source === "sample" ? "Sample" : r.source === "email" ? `Email, ${r.from}` : "Upload"));
    }) : h("tr", {}, h("td", { colspan: 8, class: "soft" }, "No runs match. Clear the search or pick another filter.")));
  };
  draw();
  swap(page, top, note, figs, h("div", { class: "split" }, left, right), h("div", { class: "filters" }, chips, find),
    h("div", { class: "scroll" }, h("table", { class: "ledger" }, h("caption", { class: "visually-hidden" }, "Every invoice checked"), h("thead", {}, h("tr", {}, ["Checked", "Vendor", "Invoice"].map((t) => h("th", {}, t)), h("th", { class: "num" }, "Total"), ["Decision", "Reason", "Payment", "Source"].map((t) => h("th", {}, t)))), table)));
  if (start !== "all") page.querySelector(".filters").scrollIntoView({ block: "start" });
}
