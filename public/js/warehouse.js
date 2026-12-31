// The Warehouse's own page: what should arrive, what was counted. No prices here, and nothing about what was billed.
import { h, swap, icon, getJSON, post, count, many, niceDate } from "/js/dom.js";
import { INK, rubberStamp } from "/js/stamp.js";
import { cartons } from "/js/cartons.js";

const unit = (n, u) => `${count(n)} ${n === 1 ? u.replace(/s$/, "") : u}`;

export class Warehouse {
  constructor(root) { this.root = root; }
  close() { this.closed = true; }
  async open() {
    this.data = await getJSON("/api/warehouse");
    if (!this.closed) this.#draw();
  }

  #draw(said) {
    const { expected, done } = this.data, waiting = expected.filter((o) => o.invoice_waiting);
    this.art = cartons(expected.length ? expected.map((o) => o.id) : ["Counted", "Counted", "Counted"]);
    swap(this.root,
      h("section", { class: "bay" }, h("div", { class: "wrap" }, this.art, h("div", { class: "words" },
        h("h1", {}, expected.length ? `${many(expected.length, "delivery", "deliveries")} to count` : "Everything is counted"),
        h("p", { class: "lead" }, said || (waiting.length ? `Finance is waiting for ${waiting.map((o) => o.id).join(" and ")}. Count what's in front of you, then type it in.` : expected.length ? "Count what's in front of you, then type it in. Finance can't pay for goods until you do." : "Nothing is on its way right now."))))),
      h("div", { class: "wrap today" },
        expected.length ? h("section", { class: "docket" }, h("ul", { class: "arrivals" }, expected.map((o) => this.#arrival(o)))) : null,
        h("section", {}, h("h2", {}, "Already counted"), h("div", { class: "scroll" }, receipts(done)))));
    if (said) this.art.append(rubberStamp("COUNTED", new Date().toISOString(), INK.blue, { cls: "on-box" }));
  }

  #arrival(o) {
    const fold = h("div", { class: "tally", hidden: true });
    const open = h("button", { class: "btn primary", type: "button", "aria-expanded": "false", onclick: () => {
      fold.hidden = !fold.hidden;
      open.setAttribute("aria-expanded", String(!fold.hidden));
      open.textContent = fold.hidden ? "Count it" : "Close";
      if (!fold.hidden) { swap(fold, this.#form(o)); fold.querySelector("input").focus(); }
    } }, "Count it");
    return h("li", {}, h("div", { class: "line" }, h("div", {}, h("strong", {}, o.id), h("span", { class: "soft" }, o.vendor)),
      h("div", {}, o.lines.map((l) => h("div", {}, `${unit(l.ordered, l.unit)}, ${l.item}`, l.arrived ? h("small", {}, `${count(l.good)} already here in good condition, ${count(l.left)} still to come`) : null))),
      o.invoice_waiting ? h("span", { class: "flag" }, icon("mail"), "Invoice waiting") : h("span"), open), fold);
  }

  #form(o) {
    const problem = h("p", { class: "i-fail", role: "alert", hidden: true }), save = h("button", { class: "btn primary", type: "submit" }, "Save the count");
    const rows = o.lines.map((l, i) => {
      const box = (id, label, value) => h("label", { for: `${o.id}-${i}-${id}` }, label, h("input", { id: `${o.id}-${i}-${id}`, name: id, inputmode: "numeric", autocomplete: "off", value }));
      const arrived = box("arrived", "Arrived", ""), damaged = box("damaged", "Of those, damaged", "0"), good = h("output", {}, "");
      const sum = () => { const a = Number(arrived.querySelector("input").value.replace(/,/g, "")), d = Number(damaged.querySelector("input").value.replace(/,/g, "") || 0); good.textContent = arrived.querySelector("input").value && a >= d ? `${unit(a - d, l.unit)} in good condition${a < l.left ? `, ${count(l.left - a)} missing` : ""}` : ""; };
      const row = h("div", { class: "tally-row", oninput: sum }, h("div", {}, h("strong", {}, l.item), h("small", {}, `Expecting ${unit(l.left, l.unit)}`)), arrived, damaged, good);
      return { l, row, sum, read: () => ({ item: l.item, arrived: arrived.querySelector("input").value, damaged: damaged.querySelector("input").value }), fill: () => { arrived.querySelector("input").value = count(l.left); damaged.querySelector("input").value = "0"; sum(); } };
    });
    const note = h("input", { id: `${o.id}-note`, maxlength: 200, autocomplete: "off", placeholder: "Such as: one pallet was wet" });
    return h("form", { onsubmit: async (e) => {
      e.preventDefault();
      save.disabled = true; problem.hidden = true;
      try {
        const r = await post("/api/warehouse/count", { order: o.id, note: note.value, lines: rows.map((x) => x.read()) });
        this.data = r;
        const told = r.changed.map((c) => `Invoice ${c.invoice_number} was waiting for this. ${c.approved ? "It's approved now." : "Finance has been told."}`).join(" ");
        this.#draw(`Saved as ${r.saved.id}. ${told || "Finance can see it now."}`);
        scrollTo({ top: 0, behavior: "smooth" });
      } catch (x) { problem.textContent = x.message; problem.hidden = false; save.disabled = false; }
    } }, rows.map((x) => x.row), h("label", { for: note.id }, "Note (optional)", note), problem,
      h("div", { class: "row" }, save, h("button", { class: "btn", type: "button", onclick: () => rows.forEach((x) => x.fill()) }, "All arrived, none damaged")));
  }
}

// Finance sees the same list under Records.
export function receipts(done) {
  const th = (t) => h("th", {}, t);
  return h("table", { class: "ledger" }, h("thead", {}, h("tr", {}, ["Receipt", "Order", "What arrived", "Damaged", "Counted by", "Note"].map(th))), h("tbody", {}, done.map((r) => h("tr", {},
    h("td", {}, h("strong", { style: { fontWeight: 600 } }, r.id)), h("td", {}, r.po_id, h("small", {}, r.vendor)),
    h("td", {}, r.lines.map((l) => h("div", {}, l.ordered ? `${count(l.arrived)} of ${unit(l.ordered, l.unit)}` : count(l.arrived), h("small", {}, l.item)))),
    h("td", {}, r.lines.some((l) => l.damaged) ? r.lines.filter((l) => l.damaged).map((l) => h("div", { class: "i-review", style: { fontWeight: 500 } }, count(l.damaged))) : h("span", { class: "soft" }, "None")),
    h("td", {}, r.by, h("small", {}, niceDate(r.date))), h("td", { class: "soft" }, r.note || "")))));
}
