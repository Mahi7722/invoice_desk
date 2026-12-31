// The helper: a small panel that finds invoices, orders and pages. It can look, but it can't change anything.
import { h, add, swap, icon, post } from "/js/dom.js";

const HELLO = {
  finance: ["What do we still have to pay?", "How much is left on PO-7002?", "Which invoices need my answer?", "What is an IRN?"],
  warehouse: ["What is still to come?", "Did all the glass jars arrive?", "How do I count a delivery?"],
};

export class Helper {
  constructor() {
    this.log = h("div", { class: "talk", "aria-live": "polite" });
    this.box = h("input", { type: "text", id: "ask-box", maxlength: 300, autocomplete: "off", placeholder: "Type a number or a question" });
    this.send = h("button", { class: "btn primary", type: "submit" }, "Ask");
    this.panel = h("aside", { class: "helper", hidden: true, "aria-label": "Ask Invoice Desk" },
      h("div", { class: "helper-top" }, h("h2", {}, "Ask Invoice Desk"), h("button", { type: "button", class: "linklike", onclick: () => this.open(false) }, "Close")),
      this.log, h("form", { onsubmit: (e) => { e.preventDefault(); this.#ask(this.box.value); } }, h("label", { class: "visually-hidden", for: "ask-box" }, "Your question"), this.box, this.send));
    this.tab = h("button", { class: "helper-tab", type: "button", hidden: true, "aria-expanded": "false", onclick: () => this.open(true) }, icon("chat"), "Ask");
    this.panel.addEventListener("keydown", (e) => { if (e.key === "Escape") this.open(false); });
    document.body.append(this.tab, this.panel);
  }

  // A new login starts a new chat, so the Warehouse never sees what Finance asked.
  enter(role) {
    this.role = role;
    this.asked = [];
    this.tab.hidden = false;
    this.panel.hidden = true;
    swap(this.log, this.#say({ text: role === "finance" ? "Type an invoice or order number and I'll open it. Or ask a question." : "Ask me what's still to come, or what was counted.", cards: [], ideas: HELLO[role] }));
  }
  leave() { this.tab.hidden = true; this.panel.hidden = true; }
  open(on) {
    this.panel.hidden = !on;
    this.tab.hidden = on;
    this.tab.setAttribute("aria-expanded", String(on));
    (on ? this.box : this.tab).focus();
  }

  async #ask(question) {
    question = question.trim();
    if (!question || this.busy) return;
    this.busy = this.send.disabled = true;
    this.box.value = "";
    const dots = h("p", { class: "thinking" }, "Looking", h("i"), h("i"), h("i"));
    this.log.append(h("p", { class: "mine" }, question), dots);
    this.#down();
    let reply;
    try { reply = await post("/api/ask", { question, earlier: this.asked.slice(-3) }); } catch (e) { reply = { text: e.message, cards: [] }; }
    this.asked.push(question);
    dots.replaceWith(this.#say(reply));
    this.busy = this.send.disabled = false;
    this.#down();
    this.box.focus();
  }
  #down() { this.log.scrollTo({ top: this.log.scrollHeight }); }

  #say(r) {
    const close = () => { if (matchMedia("(max-width: 860px)").matches) this.open(false); };
    return h("div", { class: "said-back" }, h("p", {}, r.text),
      r.cards.map((c) => add(h(c.link ? "a" : "div", { class: `found-card ${c.tone || ""}`, href: c.link, onclick: close }), [h("strong", {}, c.title), h("span", {}, c.text)])),
      r.go ? h("a", { class: "btn small", href: r.go.link, onclick: close }, r.go.label) : null,
      r.ideas ? h("div", { class: "ideas" }, r.ideas.map((q) => h("button", { type: "button", onclick: () => this.#ask(q) }, q))) : null);
  }
}
