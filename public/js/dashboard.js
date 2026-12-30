// Every past run: totals, what's waiting for a person, and the full list.
import { h, swap, getJSON, inr, shortInr, count, when, stateTag } from "/js/dom.js";

const share = (a, b) => (b ? Math.round((a / b) * 100) : 0);
const sum = (rows, key) => rows.reduce((t, r) => t + (r[key] || 0), 0);

export async function dashboard(root) {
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
  const held = sum([...waiting, ...no], "total");
  const figure = (label, value, small) => h("div", {}, h("dt", {}, label), h("dd", {}, value, small ? h("small", {}, small) : null));
  const figs = h("dl", { class: "figs" },
    figure("Invoices checked", count(runs.length), `${count(runs.filter((r) => r.source === "upload").length)} uploaded, ${count(runs.filter((r) => r.source === "sample").length)} samples`),
    figure("Approved with no human work", `${share(alone.length, runs.length)}%`, `${count(alone.length)} of ${count(runs.length)}`),
    figure("Ready to pay", shortInr(sum(ok, "paid")), `${count(ok.length)} approved`),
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

  let pick = "all", words = "";
  const table = h("tbody");
  const chips = [["all", "All", runs], ["approved", "Approved", ok], ["review", "Needs review", waiting], ["rejected", "Rejected", no]].map(([id, label, set]) =>
    h("button", { class: "chip", type: "button", "aria-pressed": String(id === "all"), onclick: (e) => { pick = id; chips.forEach((c) => c.setAttribute("aria-pressed", String(c === e.currentTarget))); draw(); } }, `${label} ${count(set.length)}`));
  const find = h("input", { class: "find", type: "search", placeholder: "Find a vendor or invoice number", "aria-label": "Find a vendor or invoice number", oninput: (e) => { words = e.target.value.trim().toLowerCase(); draw(); } });
  const draw = () => {
    const rows = runs.filter((r) => (pick === "all" || r.status === pick) && (!words || `${r.vendor} ${r.invoice_number} ${r.name}`.toLowerCase().includes(words)));
    swap(table, rows.length ? rows.map((r) => {
      const link = `#/run/${r.id}`;
      return h("tr", { class: "go", onclick: () => { location.hash = link; } },
        h("td", { class: "figures" }, when(r.at)), h("td", {}, h("a", { href: link, onclick: (e) => e.stopPropagation() }, r.vendor || "Unknown vendor")), h("td", {}, r.invoice_number || "None"),
        h("td", { class: "num" }, r.currency && r.currency !== "INR" && r.total !== null ? `${r.currency} ${count(r.total)}` : inr(r.total)), h("td", {}, stateTag(r.status)),
        h("td", {}, r.status === "approved" ? (r.by === "person" ? (r.label === "Approved in part" ? "Part paid, by a person" : "Cleared by a person") : "Every check passed") : r.label),
        h("td", {}, r.source === "sample" ? "Sample" : "Upload"), h("td", { class: "num" }, `${r.seconds.toFixed(1)} s`));
    }) : h("tr", {}, h("td", { colspan: 8, class: "soft" }, "No runs match. Clear the search or pick another filter.")));
  };
  draw();
  swap(page, top, note, figs, h("div", { class: "split" }, left, right), h("div", { class: "filters" }, chips, find),
    h("div", { class: "scroll" }, h("table", { class: "ledger" }, h("caption", { class: "visually-hidden" }, "Every invoice checked"), h("thead", {}, h("tr", {}, ["Checked", "Vendor", "Invoice"].map((t) => h("th", {}, t)), h("th", { class: "num" }, "Total"), ["Decision", "Reason", "Source"].map((t) => h("th", {}, t)), h("th", { class: "num" }, "Time"))), table)));
}
