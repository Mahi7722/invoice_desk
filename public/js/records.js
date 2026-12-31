// The company's records, and three ways to keep them up to date: a connected sheet, an Excel file, or typing.
import { h, add, swap, getJSON, post, inr, count, many, ago, niceDate, icon } from "/js/dom.js";
import { receipts } from "/js/warehouse.js";

const TABS = [["orders", "Purchase orders"], ["vendors", "Vendors"], ["deliveries", "Deliveries"], ["paid", "Settled invoices"], ["rules", "Rules"]];
const KINDS = { orders: ["order", "orders"], vendors: ["vendor", "vendors"], paid: ["paid invoice", "paid invoices"] };
const ABOUT = {
  orders: "Invoices are compared with these orders, before tax.",
  vendors: "Only approved vendors can be paid, and only to the account on file.",
  deliveries: "What the warehouse counted. Only the Warehouse login can add to this, so nobody approves their own count.",
  paid: "New invoices are checked against this list to catch repeats. Approved uploads and emails are added to it.",
  rules: "These settings are our own assumptions. A real company would choose its own.",
};
const strong = (t) => h("strong", { style: { fontWeight: 600 } }, t);
const head = (...cols) => h("thead", {}, h("tr", {}, cols.map((c) => (Array.isArray(c) ? h("th", { class: "num" }, c[0]) : h("th", {}, c)))));
const grid = (...kids) => h("div", { class: "scroll" }, h("table", { class: "ledger" }, kids));

export class Records {
  constructor(root, tab, action, state) {
    Object.assign(this, { root, tab: ABOUT[tab] ? tab : "orders", action, state });
  }
  close() { this.closed = true; }
  async open() {
    this.data = await getJSON("/api/records");
    if (this.closed) return;
    this.source = h("section", { class: "source" });
    this.panel = h("section", { class: "work", hidden: true, "aria-live": "polite" });
    this.table = h("div");
    swap(this.root, h("div", { class: "wrap board" }, h("h1", {}, "Records"), this.source, this.panel,
      h("nav", { class: "tabs", "aria-label": "Records" }, TABS.map(([id, label]) => h("a", { href: `#/records/${id}`, "aria-current": String(id === this.tab) }, label))),
      h("p", { class: "soft", style: { marginTop: "18px" } }, ABOUT[this.tab]), this.table));
    const wanted = /^PO/i.test(this.action || "") ? this.action : null; // The helper links straight to one order.
    this.#draw(null, wanted ? [wanted] : []);
    if (wanted) this.table.querySelector(".fresh")?.scrollIntoView({ block: "center" });
    if (this.action === "update") this.#upload();
    if (this.action === "connect") this.#connect();
    if (this.action === "add") this.#order();
  }

  #draw(said, fresh = []) {
    this.fresh = new Set(fresh);
    const s = this.data.source, sheet = s.kind === "sheet", at = this.data.updated_at;
    const act = (name, label, fn, cls = "small") => h("button", { class: `btn ${cls}`, type: "button", onclick: fn }, icon(name), label);
    const refresh = sheet ? act("refresh", "Refresh", async () => {
      refresh.disabled = true;
      try { const r = await post("/api/records/refresh"); this.data = r; this.#draw(r.changes.length ? `Refreshed. ${r.changes.slice(0, 3).join(". ")}${r.changes.length > 3 ? `. And ${r.changes.length - 3} more` : ""}.` : "Refreshed. Nothing had changed.", r.changes.map((c) => c.split(/:| added$/)[0])); } catch (e) { this.#draw(e.message); }
    }, "small primary") : null;
    swap(this.source,
      h("div", {}, h("p", {}, "These records come from ", sheet ? h("a", { href: s.url, target: "_blank", rel: "noopener" }, `your Google Sheet, ${s.name}`) : strong("the built-in demo company"), s.added?.length ? `, plus ${s.added.join(" and ")}` : "", at ? h("span", { class: "soft" }, `. Updated ${ago(at)}`) : "", "."),
        !sheet && s.added?.length ? h("p", { class: "soft" }, "This demo is shared, so changes clear themselves after 6 hours.") : null,
        said ? h("p", { class: "said", role: "status" }, said) : null),
      h("div", { class: "row" }, refresh, act("sheet", sheet ? "Change sheet" : "Connect a Google Sheet", () => this.#connect()), act("upload", "Upload Excel", () => this.#upload()), act("plus", "Add an order", () => this.#order()),
        sheet || s.added?.length ? h("button", { class: "linklike", type: "button", onclick: async () => { this.data = await post("/api/records/restore"); this.#shut(); this.#draw("The demo records are back."); } }, "Restore demo records") : null));
    swap(this.table, this["_" + this.tab](this.data));
  }
  #show(...kids) { swap(this.panel, kids); this.panel.hidden = false; this.panel.scrollIntoView({ block: "nearest", behavior: "smooth" }); this.panel.querySelector("input, button")?.focus({ preventScroll: true }); }
  #shut() { this.panel.hidden = true; swap(this.panel); }
  #cancel(label = "Cancel") { return h("button", { class: "btn", type: "button", onclick: () => this.#shut() }, label); }

  // ---- Google Sheet
  #connect() {
    const link = h("input", { type: "url", id: "sheet-link", placeholder: "https://docs.google.com/spreadsheets/d/…", required: true, autocomplete: "off" }), problem = h("p", { class: "i-fail", role: "alert", hidden: true });
    this.#show(h("h2", {}, "Connect a Google Sheet"), h("p", {}, "The sheet becomes the main copy. Whenever you open this site or press Refresh, the records match it."),
      h("ol", { class: "todo-steps" }, h("li", {}, "Start from our ", h("a", { href: "/files/orchid-vale-records.xlsx" }, "ready-made file"), " or use your own. Open it in Google Sheets."), h("li", {}, "Click Share, and set it to \"Anyone with the link\"."), h("li", {}, "Paste the link here.")),
      h("form", { class: "row", onsubmit: (e) => { e.preventDefault(); problem.hidden = true; this.#read(() => post("/api/records/preview", { sheet: link.value }), problem, e.submitter); } },
        h("label", { for: "sheet-link", class: "grow" }, "Link to the sheet", link), h("button", { class: "btn primary", type: "submit" }, "Read the sheet"), this.#cancel()), problem);
  }

  // ---- Excel or CSV
  #upload() {
    const problem = h("p", { class: "i-fail", role: "alert", hidden: true });
    const send = (file) => { if (!file) return; problem.hidden = true; const form = new FormData(); form.set("file", file, file.name); this.#read(() => getJSON("/api/records/preview", { method: "POST", body: form }), problem); };
    const chooser = h("input", { type: "file", accept: ".xlsx,.csv", class: "visually-hidden", tabindex: "-1", "aria-hidden": "true", onchange: (e) => send(e.target.files[0]) });
    const box = h("div", { class: "dropbox", ondragover: (e) => { e.preventDefault(); e.stopPropagation(); box.classList.add("over"); }, ondragleave: () => box.classList.remove("over"), ondrop: (e) => { e.preventDefault(); e.stopPropagation(); box.classList.remove("over"); send(e.dataTransfer.files[0]); } },
      h("p", {}, strong("Drop an Excel or CSV file here"), h("span", { class: "soft" }, " Orders, vendors or paid invoices, with any headings.")), h("button", { class: "btn primary", type: "button", onclick: () => chooser.click() }, "Choose a file"), chooser);
    this.#show(h("h2", {}, "Upload Excel"), h("p", {}, "The AI works out which column is which. Then plain code copies the values, so the AI can't change an amount. Nothing is saved until you've seen what would change."), box,
      h("div", { class: "row" }, h("button", { class: "btn", type: "button", onclick: async () => { const r = await fetch("/files/messy-orders-example.xlsx"); send(new File([await r.blob()], "messy-orders-example.xlsx")); } }, "Try an untidy example"), this.#cancel()), problem);
  }

  async #read(job, problem, button) {
    const note = h("p", { class: "soft", role: "status" }, "Reading the rows and matching the columns…");
    problem.before(note);
    this.panel.querySelectorAll("button").forEach((b) => (b.disabled = true));
    try { this.#preview(await job()); } catch (e) { note.remove(); problem.textContent = e.message; problem.hidden = false; this.panel.querySelectorAll("button").forEach((b) => (b.disabled = false)); button?.focus(); }
  }

  #preview(p) {
    const part = (r) => {
      const [one, more] = KINDS[r.kind], bits = [[r.new.length, "new"], [r.changed.length, "changed"], [r.gone.length, "removed"], [r.same, "the same"]].filter(([n]) => n).map(([n, w]) => `${n} ${w}`);
      return h("section", { class: "batch" }, h("h3", {}, `${many(r.found, one, more)} in "${r.sheet}": ${bits.join(", ") || "nothing usable"}`),
        r.new.length ? h("p", {}, strong("New: "), r.new.slice(0, 14).join(", "), r.new.length > 14 ? ` and ${r.new.length - 14} more` : "") : null,
        r.changed.length ? h("ul", {}, r.changed.slice(0, 8).map((c) => h("li", {}, strong(`${c.name}: `), c.what.join("; ")))) : null,
        r.gone.length ? h("p", {}, strong("Not in the sheet, so removed: "), r.gone.slice(0, 14).join(", ")) : null,
        r.problem_count ? h("div", { class: "trouble" }, h("p", {}, strong(`${many(r.problem_count, "row")} will be left out`)), h("ul", {}, r.problems.map((x) => h("li", {}, `Row ${x.row}. ${x.text}`)))) : null,
        h("details", { open: r.how !== "headings" }, h("summary", {}, r.how === "headings" ? "How the columns were matched" : `${r.how} matched these columns`),
          h("table", { class: "twins" }, h("thead", {}, h("tr", {}, h("th", {}, "Heading in your file"), h("th", {}, "Used as"))), h("tbody", {}, r.columns.map((c) => h("tr", {}, h("td", {}, c.heading || "(blank)"), h("th", { scope: "row" }, c.field)))))));
    };
    const save = h("button", { class: "btn primary", type: "button", onclick: async () => {
      save.disabled = true;
      try { this.data = await post("/api/records/save", { token: p.token }); this.#shut(); this.#draw(p.replace ? "Connected. The records now match your sheet." : "Saved. New invoices are checked against these records.", p.report.flatMap((r) => [...r.new, ...r.changed.map((c) => c.name)])); } catch (e) { save.disabled = false; save.after(h("p", { class: "i-fail" }, e.message)); }
    } }, p.replace ? "Connect this sheet" : "Save these records");
    this.#show(h("h2", {}, `Here's what would change`), h("p", { class: "soft" }, `From ${p.source.name}. Nothing is saved yet.`), p.report.map(part), p.skipped.length ? h("p", { class: "soft" }, `Skipped because they hold something else: ${p.skipped.join(", ")}.`) : null, h("div", { class: "row" }, save, this.#cancel()));
  }

  // ---- One order by hand
  #order(o) {
    const problem = h("p", { class: "i-fail", role: "alert", hidden: true }), rows = h("div", { class: "order-lines" });
    const field = (label, input, cls = "") => h("label", { class: cls }, label, input);
    const line = (l = {}) => { const row = h("div", { class: "order-line" }, field("Item", h("input", { name: "item", value: l.item || "", autocomplete: "off" }), "grow"), field("Quantity", h("input", { name: "quantity", inputmode: "decimal", value: l.quantity ?? "", autocomplete: "off" })), field("Unit", h("input", { name: "unit", value: l.unit || "", placeholder: "pcs", autocomplete: "off" })), field("Unit price (₹)", h("input", { name: "unit_price", inputmode: "decimal", value: l.unit_price ?? "", autocomplete: "off" }))); rows.append(row); return row; };
    (o?.lines || [{}]).forEach(line);
    const number = h("input", { name: "order_number", value: o?.id || "", placeholder: "PO-7008", readonly: !!o, autocomplete: "off" });
    const vendor = h("select", { name: "vendor_id", required: true }, o ? null : h("option", { value: "" }, "Choose one"), this.data.vendors.filter((v) => v.status === "approved" || v.id === o?.vendor_id).map((v) => h("option", { value: v.id, selected: v.id === o?.vendor_id }, v.name)));
    const status = h("select", { name: "status" }, ["open", "closed"].map((s) => h("option", { value: s, selected: o?.status === s }, s === "open" ? "Open" : "Closed")));
    const sort = h("select", { name: "kind" }, [["goods", "Goods"], ["service", "Service"]].map(([v, t]) => h("option", { value: v, selected: o?.kind === v }, t)));
    this.#show(h("h2", {}, o ? `Change ${o.id}` : "Add an order"), h("form", { class: "order-form", onsubmit: async (e) => {
      e.preventDefault(); problem.hidden = true;
      const lines = [...rows.children].map((r) => Object.fromEntries([...r.querySelectorAll("input")].map((i) => [i.name, i.value])));
      try { const r = await post("/api/records/order", { order_number: number.value, vendor_id: vendor.value, kind: sort.value, status: status.value, lines }); this.data = r; this.#shut(); this.#draw(`${r.saved} is saved. New invoices are checked against it.${r.source.kind === "sheet" ? " Add it to your sheet too, or the next refresh will remove it." : ""}`, [r.saved]); } catch (x) { problem.textContent = x.message; problem.hidden = false; }
    } }, h("div", { class: "row" }, field("Order number", number), field("Vendor", vendor, "grow"), field("Type", sort), field("Status", status)), rows,
      h("button", { class: "linklike", type: "button", onclick: () => line().querySelector("input").focus() }, "Add another item"), problem, h("div", { class: "row" }, h("button", { class: "btn primary", type: "submit" }, o ? "Save the change" : "Save the order"), this.#cancel())));
  }

  // ---- The tables
  _orders(d) {
    const list = [...d.orders].sort((a, b) => this.fresh.has(b.id) - this.fresh.has(a.id));
    return grid(head("Order", "Vendor", "What was ordered", ["Value before tax"], "Billed so far", ["Left"], ""), h("tbody", {}, list.map((o) => h("tr", { class: this.fresh.has(o.id) ? "fresh" : "" },
      h("td", {}, strong(o.id), this.fresh.has(o.id) && this.action !== o.id ? h("span", { class: "justnow" }, "Just updated") : null, h("small", {}, o.status === "closed" ? "Closed" : o.raised ? `Raised ${niceDate(o.raised)}` : "Open"), o.kind ? h("small", {}, o.kind === "service" ? "Service" : "Goods") : null), h("td", {}, o.vendor),
      h("td", {}, o.lines.map((l) => h("div", {}, `${count(l.quantity)} ${l.unit}, ${l.item}`, h("small", {}, `at ${inr(l.unit_price)}`)))), h("td", { class: "num" }, inr(o.value)),
      h("td", {}, o.billed ? inr(o.billed) : "Nothing yet", h("div", { class: "meter", role: "img", "aria-label": `${Math.round((o.billed / o.value) * 100)}% billed` }, h("i", { style: { width: `${Math.min(100, (o.billed / o.value) * 100)}%` } })), o.invoices.length ? h("small", { style: { marginTop: "5px" } }, o.invoices.map((i) => i.invoice_number).join(", ")) : null),
      h("td", { class: "num" }, inr(Math.max(0, o.value - o.billed))), h("td", {}, h("button", { class: "linklike", type: "button", "aria-label": `Change ${o.id}`, onclick: () => this.#order(o) }, "Change"))))));
  }
  _vendors(d) {
    return grid(head("Vendor", "Supplies", "Status", "Bank account on file", "Who to call"), h("tbody", {}, d.vendors.map((v) => h("tr", {},
      h("td", {}, strong(v.name), v.gstin ? h("small", {}, `GST ${v.gstin}`) : null, h("small", {}, v.e_invoice ? "Needs an IRN" : v.e_invoice === false ? "No IRN needed" : "")), h("td", {}, v.supplies || ""),
      h("td", {}, h("span", { class: `state ${v.status === "approved" ? "approved" : "rejected"}` }, icon(v.status === "approved" ? "tick" : "cross"), v.status === "approved" ? "Approved" : "Blocked"), v.blocked_reason ? h("small", {}, v.blocked_reason) : null),
      h("td", { class: "figures" }, v.bank?.account || "None", h("small", {}, v.bank?.name || "")), h("td", { class: "figures" }, v.contact || "", h("small", {}, v.phone || ""))))));
  }
  _deliveries(d) { return h("div", { class: "scroll" }, receipts(d.deliveries)); }
  _paid(d) {
    return grid(head("Invoice", "Vendor", "Order", "For", ["Total"], "Settled"), h("tbody", {}, d.paid.map((p) => h("tr", {},
      h("td", {}, strong(p.invoice_number)), h("td", {}, p.vendor), h("td", {}, p.po_id || "None"), h("td", {}, p.service_period || niceDate(p.invoice_date)), h("td", { class: "num" }, inr(p.total)), h("td", {}, `${p.status === "paid" ? "Paid" : "Approved"} ${niceDate(p.settled_on)}`)))));
  }
  _rules(d) {
    return grid(head("Rule", "Setting", "Why"), h("tbody", {}, d.rules.map((r) => h("tr", {}, h("td", {}, strong(r.name)), h("td", { style: { whiteSpace: "nowrap" } }, r.value), h("td", {}, r.why)))));
  }
}
