// One invoice, either being checked live or opened again from the history.
import { h, add, swap, icon, STATUS, stateOf, inr, count, clock, seconds, wait, getJSON, post, niceDate, localDay } from "/js/dom.js";
import { Viewer } from "/js/viewer.js";

const STEPS = [["read", "Read the invoice"], ["invoice", "Check the invoice"], ["vendor", "Check the vendor"], ["order", "Find the purchase order"], ["compare", "Compare with the order"], ["delivery", "Check the delivery"], ["decide", "Decide"]];
const DOING = { read: "The AI is reading it", invoice: "Checking the details and sums", vendor: "Checking who sent it and where the money goes", order: "Looking for the order", compare: "Comparing it with the order and paid invoices", delivery: "Looking up what the warehouse counted", decide: "Making the decision" };

export class RunView {
  constructor(root, keep) {
    this.root = root;
    this.keep = keep; // true when the server has a database
    this.stop = new AbortController();
    this.steps = new Map();
    this.fields = null;
  }
  close() { this.stop.abort(); this.closed = true; }

  #frame(run, file) {
    if (this.fileUrl) run = { ...run, file_url: this.fileUrl };
    this.viewer = new Viewer(run.mail ? `${run.name}, from ${run.mail.name}` : run.name, file ? null : run.file_url);
    this.decision = h("section", { class: "decision", "aria-live": "polite" });
    this.list = h("ol", { class: "stages" }, STEPS.map(([key, title], i) => this.#step(key, title, i + 1)));
    this.after = h("div");
    this.trail = h("section", { class: "trail", "aria-label": "Checks" }, this.decision, h("h2", {}, "Every step", (this.score = h("small", { class: "score" }))), this.list, this.after);
    swap(this.root, h("div", { class: "run" }, this.viewer.root, this.trail));
    this.shown = this.viewer.open({ url: run.file_url, file, mime: run.mime });
  }

  // ---- Live
  async live(form, file) {
    let response;
    try {
      response = await fetch("/api/runs", { method: "POST", body: form, signal: this.stop.signal });
    } catch (problem) {
      if (problem.name === "AbortError") return;
      throw new Error("Can't reach the server. Check your connection and try again.");
    }
    if (!response.ok) throw new Error((await response.json().catch(() => ({}))).error || "The server didn't accept the file. Try again.");
    const steps = lines(response.body);
    for await (const step of steps) {
      if (this.closed) return;
      if (step.event === "start") {
        this.#frame(step.run, file);
        this.#busy(0);
        await this.shown;
      } else if (step.event === "working") {
        const i = STEPS.findIndex(([k]) => k === step.key);
        this.#busy(i);
        this.#paint(step.key, { status: "working", summary: DOING[step.key] + "…" });
        if (step.key === "read") this.viewer.scanning(true);
        else await wait(280);
      } else if (step.event === "stage") {
        if (step.fields) this.raw = step.fields;
        await this.#reveal(step.stage);
      } else if (step.event === "decision") {
        await wait(350);
        if (this.closed) return;
        this.run = step.run;
        history.replaceState(null, "", `#/run/${step.run.id}`);
        this.#settle(step.run, true);
      } else if (step.event === "error") {
        this.viewer?.scanning(false);
        swap(this.decision, h("p", { class: "headline" }, step.error), h("div", { class: "again" }, h("a", { class: "btn", href: "#/" }, "Back to today")));
      }
    }
    if (!this.run && !this.closed) throw new Error("The connection dropped before the check finished. Nothing was approved. Run it again.");
  }

  #busy(i) {
    swap(this.decision, h("p", { class: "verdict" }, "Checking this invoice"), h("p", { class: "next soft" }, `Step ${i + 1} of ${STEPS.length}. ${DOING[STEPS[i][0]]}.`),
      h("div", { class: "progress", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": String(STEPS.length), "aria-valuenow": String(i) }, STEPS.map((_, n) => h("i", { class: n < i ? "done" : n === i ? "now" : "" }))));
  }

  async #reveal(stage) {
    if (stage.key === "read") {
      this.viewer.scanning(false);
      this.fields = stage.extra;
      this.#paint(stage.key, { ...stage, status: "working" }, true);
      const facts = this.steps.get("read").body.querySelectorAll(".found > div"), list = stage.extra.fields || [];
      for (let i = 0; i < facts.length; i++) {
        if (this.closed) return;
        facts[i].classList.add("appear");
        facts[i].hidden = false;
        if (list[i].value) this.viewer.mark(list[i].field, this.raw);
        await wait(130);
      }
      await wait(500);
      this.viewer.quiet();
    } else if (stage.status !== "skipped") {
      this.#paint(stage.key, { ...stage, status: "working" }, true);
      for (const el of this.steps.get(stage.key).body.querySelectorAll("[data-step]")) {
        if (this.closed) return;
        el.classList.add("appear");
        el.hidden = false;
        const { field, result } = el.dataset;
        if (field) {
          this.viewer.mark(field, this.raw);
          if (result === "review" || result === "fail") this.viewer.tone(field, result);
          this.viewer.focus(field, true);
        }
        await wait(result === "review" || result === "fail" ? 560 : 135);
        if (field) this.viewer.focus(field, false);
        this.viewer.quiet();
      }
    }
    await wait(stage.key === "read" ? 400 : 320);
    this.#paint(stage.key, stage, false, stage.status === "review" || stage.status === "fail");
  }

  // ---- Finished
  async replay(run) {
    this.run = run;
    this.#frame(run);
    this.fields = run.stages[0].extra;
    this.#settle(run, false);
    await this.shown;
    if (this.closed) return;
    this.#marks(run);
    const now = stateOf(run.decision);
    this.viewer.stamp(now, run.audit.find((a) => a.what.startsWith(STATUS[now].word))?.at || run.at, false);
    if (run.payment) this.viewer.stampPaid(run.payment.paid_on, false);
  }

  #settle(run, landing) {
    this.raw = run.fields;
    for (const [key, step] of this.steps) step.li.hidden = !run.stages.some((s) => s.key === key); // Runs from before a step existed don't have it.
    for (const s of run.stages) this.#paint(s.key, s, false, s.status === "review" || s.status === "fail");
    const all = run.stages.flatMap((s) => s.checks), bad = all.filter((c) => ["review", "fail"].includes(c.result) && !c.settled).length;
    this.score.textContent = all.length > 1 ? (bad ? `${all.length} things checked, ${bad} ${bad === 1 ? "needs" : "need"} attention` : `${all.length} things checked, all fine`) : "";
    this.#decide(run);
    if (landing) {
      this.#marks(run);
      this.viewer.quiet();
      this.viewer.stamp(stateOf(run.decision), run.audit.at(-1).at);
      if (matchMedia("(min-width: 861px)").matches) scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  #marks(run) {
    if (!run.fields?.vendor_name && !run.fields?.total) return;
    for (const x of run.stages[0].extra.fields || []) if (x.value) this.viewer.mark(x.field, run.fields);
    this.viewer.quiet();
    for (const s of run.stages) for (const c of s.checks) {
      if (!c.field || !["review", "fail"].includes(c.result) || c.settled) continue;
      this.viewer.mark(c.field, run.fields);
      this.viewer.tone(c.field, c.result);
    }
  }

  #decide(run) {
    const d = run.decision, now = stateOf(d), s = STATUS[now], paid = run.payment;
    const reasonIcon = { approved: "pass", review: "reviewFull", waiting: "clock", rejected: "fail" }[now], tone = { approved: "i-pass", review: "i-review", waiting: "i-waiting", rejected: "i-fail" }[now];
    this.decision.className = `decision ${now}`;
    swap(this.decision,
      h("p", { class: "verdict" }, icon(s.icon), paid ? "Approved and paid" : s.word),
      h("p", { class: "headline" }, paid ? `Paid ${inr(d.pay.amount)} on ${niceDate(paid.paid_on)}` : d.headline),
      h("p", { class: "next" }, paid ? (paid.reference ? `Payment reference: ${paid.reference}` : "No payment reference was added.") : d.next),
      d.status === "approved" ? this.#payment(run) : null,
      d.reasons?.length ? h("ul", { class: "why" }, d.reasons.map((r) => h("li", {}, icon(reasonIcon, tone), h("span", {}, r)))) : null,
      d.question ? this.#ask(run) : null,
      d.email ? this.#letter(d, run) : null,
      d.question ? null : this.#ask(run));
    swap(this.after,
      h("h2", {}, "What happened"),
      h("ol", { class: "log" }, run.audit.map((a) => h("li", {}, h("time", { datetime: a.at }, clock(a.at)), h("span", {}, a.who), h("span", {}, a.what)))),
      h("div", { class: "again" }, h("a", { class: "btn primary", href: "#/" }, "Back to today"), h("a", { class: "btn", href: "#/dashboard" }, "See all runs")));
  }

  // Approved is not the same as paid, so the app asks.
  #payment(run) {
    const problem = h("p", { class: "i-fail", hidden: true, role: "alert" });
    const send = async (body, button) => {
      button.disabled = true;
      try {
        const next = await post(`/api/runs/${run.id}/paid`, { ...body, run: this.keep ? undefined : run });
        this.run = next;
        this.#decide(next);
        if (next.payment) this.viewer.stampPaid(next.payment.paid_on);
        else this.viewer.paidMark?.remove();
      } catch (e) {
        problem.textContent = e.message;
        problem.hidden = false;
        button.disabled = false;
      }
    };
    if (run.payment) return h("div", { class: "aside" }, h("button", { class: "linklike", type: "button", onclick: (e) => send({ undo: true }, e.currentTarget) }, "Undo, it wasn't paid"), problem);
    const day = h("input", { type: "date", id: "paid-on", value: localDay(), max: localDay(), required: true }), ref = h("input", { type: "text", id: "paid-ref", maxlength: 60, placeholder: "Such as a UTR number", autocomplete: "off" });
    return h("form", { class: "pay", onsubmit: (e) => { e.preventDefault(); send({ paid_on: day.value, reference: ref.value }, e.submitter || e.target.querySelector("button")); } },
      h("p", {}, "Has this been paid?"),
      h("div", { class: "row" }, h("label", { for: "paid-on" }, "Paid on", day), h("label", { for: "paid-ref", class: "grow" }, "Payment reference (optional)", ref), h("button", { class: "btn primary", type: "submit" }, "Mark as paid")), problem);
  }

  #ask(run) {
    const d = run.decision;
    if (!d.actions?.length) return null;
    const problem = h("p", { class: "i-fail", hidden: true });
    const press = async (action, row) => {
      if (action.id === "retry") return this.again?.();
      row.querySelectorAll("button").forEach((b) => (b.disabled = true));
      try {
        const next = await getJSON(`/api/runs/${run.id}/answer`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: action.id, run: this.keep ? undefined : run }) });
        this.run = next;
        this.viewer.marks.forEach((el) => el.classList.remove("review", "fail"));
        this.#settle(next, true);
      } catch (e) {
        problem.textContent = e.message;
        problem.hidden = false;
        row.querySelectorAll("button").forEach((b) => (b.disabled = false));
      }
    };
    const row = h("div", { class: "row" });
    if (d.issue === "not_received" && this.handoff) row.append(h("button", { class: "btn primary", type: "button", onclick: () => this.handoff() }, "Log in as Warehouse"));
    add(row, d.actions.map((a) => h("button", { class: `btn${a.primary ? " primary" : ""}${d.question || a.primary ? "" : " small"}`, type: "button", onclick: () => press(a, row) }, a.label)));
    return h("div", { class: d.question ? "ask" : "aside" }, d.question ? h("p", {}, d.question) : null, row, problem);
  }

  #letter(d, run) {
    const m = d.email, reply = run.reply || {}, done = (run.sent || []).find((x) => x.subject === m.subject), problem = h("p", { class: "i-fail", hidden: true, role: "alert" });
    const send = h("button", { class: "btn small primary", type: "button", onclick: async () => {
      send.disabled = true; send.textContent = "Sending…"; problem.hidden = true;
      try { this.run = await post(`/api/runs/${run.id}/send`); this.#decide(this.run); } catch (e) { problem.textContent = e.message; problem.hidden = false; send.disabled = false; send.textContent = "Send this email"; }
    } }, "Send this email");
    const copy = h("button", { class: "btn small", type: "button" }, "Copy email");
    copy.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(`${m.subject}\n\n${m.body}`); copy.textContent = "Copied"; } catch { copy.textContent = "Select the text to copy it"; }
      setTimeout(() => (copy.textContent = "Copy email"), 2200);
    });
    const whom = reply.can && run.mail && d.issue !== "bank_account" ? run.mail.name : run.vendor_name || "the vendor";
    return h("details", { class: "letter", open: d.status === "rejected" || !!done || (reply.can && d.status !== "approved") }, h("summary", {}, done ? `Email sent to ${done.to} at ${clock(done.at)}` : `Email to ${whom}, ready to send`),
      h("div", { class: "inside" }, h("dl", {}, h("dt", {}, "To"), h("dd", {}, reply.to || m.to || "No address on file"), h("dt", {}, "Subject"), h("dd", {}, m.subject)), h("pre", {}, m.body),
        h("div", { class: "row" }, reply.can && !done ? send : null, copy, m.to && !run.mail ? h("a", { class: "btn small", href: `mailto:${m.to}?subject=${encodeURIComponent(m.subject)}&body=${encodeURIComponent(m.body)}` }, "Open in your mail app") : null),
        run.mail && !reply.can && !done && reply.why ? h("p", { class: "soft", style: { marginTop: "10px", fontSize: "15px" } }, reply.why) : null, problem));
  }

  // ---- Steps
  #step(key, title, n) {
    const badge = h("span", { class: "badge" }, n), sum = h("span", { class: "sum" }), took = h("span", { class: "took" }), body = h("div", { class: "pad" }), ticks = h("ul", { class: "ticks" });
    const id = `step-${key}`, li = h("li", { class: "stage waiting" });
    const head = h("button", { type: "button", "aria-expanded": "false", "aria-controls": id, disabled: true }, badge, h("span", {}, h("span", { class: "name" }, title), sum), took, icon("down", "turn"));
    head.addEventListener("click", () => this.#open(key, !li.classList.contains("open")));
    head.querySelector(".turn").style.visibility = "hidden";
    add(li, [head, ticks, h("div", { class: "fold", id }, h("div", {}, body))]);
    this.steps.set(key, { li, head, badge, sum, took, body, ticks, n });
    return li;
  }
  #open(key, on) {
    const s = this.steps.get(key);
    s.li.classList.toggle("open", on);
    s.head.setAttribute("aria-expanded", String(on));
  }
  #paint(key, stage, building = false, open = building) {
    const s = this.steps.get(key), st = stage.status;
    s.li.className = `stage ${st}${st === "skipped" ? " waiting" : ""}`;
    swap(s.badge, st === "working" || st === "skipped" ? s.n : icon({ pass: "pass", note: "pass", review: "review", fail: "fail" }[st]));
    s.badge.setAttribute("aria-label", { working: "In progress", pass: "Passed", note: "Passed, with a note", review: "Needs review", fail: "Failed", skipped: "Skipped" }[st]);
    s.sum.textContent = building ? DOING[key] + "…" : stage.summary || "";
    s.took.textContent = key === "read" && !building && st !== "working" && stage.extra?.reading?.how === "live" ? `AI, ${seconds(stage.ms)}` : "";
    // The list of what was checked is always there. Open the step to read what was found.
    swap(s.ticks, building || st === "working" ? null : (stage.checks || []).map((c) => { const r = c.settled ? "pass" : c.result; return h("li", { class: r }, icon({ pass: "pass", note: "note", review: "reviewFull", fail: "fail" }[r], `i-${r}`), c.label, h("span", { class: "visually-hidden" }, { pass: ", fine", note: ", worth knowing", review: ", needs attention", fail: ", failed" }[r])); }));
    const parts = stage.checks ? this.#details(stage, building) : [];
    swap(s.body, parts);
    const has = parts.length > 0;
    s.head.disabled = !has;
    s.head.querySelector(".turn").style.visibility = has ? "" : "hidden";
    this.#open(key, has && open);
  }

  #link(el, field) {
    if (!field) return el;
    const on = (yes) => () => this.viewer.focus(field, yes);
    el.setAttribute("tabindex", "0");
    el.addEventListener("mouseenter", on(true));
    el.addEventListener("mouseleave", on(false));
    el.addEventListener("focus", on(true));
    el.addEventListener("blur", on(false));
    return el;
  }

  #details(stage, building) {
    const out = [];
    if (stage.key === "read" && stage.extra.fields?.length) {
      out.push(h("dl", { class: "found" }, stage.extra.fields.map((f) => this.#link(h("div", { class: ["lines", "notes"].includes(f.field) ? "wide" : "", hidden: building }, h("dt", {}, f.label),
        h("dd", { class: f.value ? "" : "none" }, f.value || "Not on the invoice", f.unsure ? h("span", { class: "soft" }, " (hard to read)") : null)), f.value && f.field !== "tax" ? f.field : null))));
      const r = stage.extra.reading;
      if (r?.note && r.how === "live") out.push(h("p", { class: "soft", style: { marginTop: "10px", fontSize: "15px" } }, `${r.note}, so ${r.reader} took over.`));
      if (r?.how !== "live" && r?.note) out.push(h("p", { class: "soft", style: { marginTop: "10px", fontSize: "15px" } }, r.note));
    }
    if (stage.checks?.length) out.push(h("ul", { class: "checks" }, stage.checks.map((c) => this.#check(c, building))));
    const x = stage.extra || {};
    if (x.repeat) out.push(this.#twins(x.repeat, building));
    if (x.usage) out.push(this.#usage(x.usage, building));
    if (x.candidates) out.push(this.#guesses(x.candidates, building));
    if (x.delivery?.rows?.length) out.push(this.#threeWay(x.delivery, building));
    return out;
  }
  #check(c, building) {
    const name = c.settled ? "pass" : { pass: "pass", note: "note", review: "reviewFull", fail: "fail" }[c.result], tone = c.settled ? "i-note" : `i-${c.result}`;
    const li = h("li", { hidden: building, "data-step": true, "data-field": c.field, "data-result": c.result }, icon(name, tone), h("b", {}, c.label), h("span", {}, c.text, c.settled ? h("span", { class: "soft" }, " Cleared by a person.") : null));
    if (c.found && c.expected && ["review", "fail"].includes(c.result)) li.append(h("div", { class: "pair" }, h("span", { class: "off" }, h("small", {}, c.names?.[0] || "On the invoice"), h("em", {}, c.found)), h("span", {}, h("small", {}, c.names?.[1] || "In our records"), h("em", {}, c.expected))));
    return this.#link(li, c.field);
  }
  #twins(r, building) {
    return h("div", { class: "evidence", hidden: building, "data-step": true }, h("h3", {}, `Side by side with ${r.entry.invoice_number}`),
      h("table", { class: "twins" }, h("thead", {}, h("tr", {}, h("th", {}, h("span", { class: "visually-hidden" }, "Detail")), h("th", {}, "This invoice"), h("th", {}, `Already ${r.settled}`))),
        h("tbody", {}, r.rows.map((x) => h("tr", { class: x.same ? "same" : "" }, h("th", { scope: "row" }, x.label), h("td", {}, x.this), h("td", {}, x.other, x.same ? " (same)" : ""))))));
  }
  #usage(u, building) {
    const full = Math.max(u.value, u.after) * 1.0, pct = (v) => `${(v / full) * 100}%`, within = Math.max(0, Math.min(u.this, u.value - u.before)), past = u.after > u.limit + 2 ? u.after - u.value : 0;
    const units = (n) => (u.unit && n !== null && n !== undefined ? ` (${count(n)} ${n === 1 ? u.unit.replace(/s$/, "") : u.unit})` : "");
    const solid = past ? within : Math.min(u.this, full - u.before);
    return h("div", { class: "evidence", hidden: building, "data-step": true }, h("h3", {}, `How much of ${u.order} is used`),
      h("div", { class: "usage", role: "img", "aria-label": `${inr(u.after)} billed of ${inr(u.value)}` },
        u.before ? h("i", { class: "before", style: { left: 0, width: pct(u.before) } }) : null,
        h("i", { class: "this", style: { left: `calc(${pct(u.before)} + ${u.before ? 2 : 0}px)`, width: `calc(${pct(solid)} - ${u.before ? 2 : 0}px)`, borderRadius: u.before ? "0" : "4px 0 0 4px" } }),
        past ? h("i", { class: "past", style: { left: `calc(${pct(u.value)} + 2px)`, right: 0 } }) : null,
        h("i", { class: `limit${u.value / full > 0.86 ? " end" : ""}`, style: { left: `calc(${pct(u.value)} - 1px)` } }, h("span", {}, `Order: ${inr(u.value)}${units(u.ordered)}`))),
      h("div", { class: "key" }, u.before ? h("span", { vars: { "--c": "#8d9db8" } }, `Billed before: ${inr(u.before)}${units(u.before_units)}`) : null, h("span", { vars: { "--c": "var(--stamp)" } }, `This invoice: ${inr(u.this)}${units(u.this_units)}`),
        past ? h("span", { vars: { "--c": "var(--hold)" } }, `Past the order: ${inr(past)}`) : null));
  }
  // Ordered, arrived, billed: the same scale, one under the other, so a gap is easy to see.
  #threeWay(d, building) {
    const unit = (n, u) => `${count(n)} ${n === 1 ? u.replace(/s$/, "") : u}`;
    return h("div", { class: "evidence", hidden: building, "data-step": true }, h("h3", {}, "Ordered, arrived and billed"), d.rows.map((r) => {
      const full = Math.max(r.ordered, r.arrived, r.billed, 1), pct = (n) => `${(n / full) * 100}%`, bar = (label, text, ...parts) => h("div", { class: "way" }, h("span", {}, label), h("span", { class: "track" }, parts.map(([cls, n]) => (n > 0 ? h("i", { class: cls, style: { width: pct(n) } }) : null))), h("span", {}, text));
      return h("div", { class: "ways" }, d.rows.length > 1 ? h("p", {}, r.item) : null, bar("Ordered", unit(r.ordered, r.unit), ["plain", r.ordered]),
        bar("Arrived", unit(r.arrived, r.unit) + (r.damaged ? `, ${count(r.damaged)} damaged` : ""), ["good", r.good], ["damaged", r.damaged]), bar("Billed", unit(r.billed, r.unit), ["billed", r.pay], ["excess", r.billed - r.pay]));
    }), d.receipts.map((r) => h("p", { class: "soft", style: { marginTop: "10px", fontSize: "15px" } }, `${r.id}, counted by ${r.by} on ${niceDate(r.date)}.${r.note ? ` "${r.note}"` : ""}`)));
  }
  #guesses(list, building) {
    return h("div", { class: "evidence", hidden: building, "data-step": true }, h("h3", {}, "Open orders for this vendor"), list.map((c, i) => h("div", { class: `guess${i === 0 ? " best" : ""}` },
      h("strong", {}, `${c.order}, ${c.title} (${inr(c.value)})`), h("span", { class: "track" }, h("i", { style: { width: `${c.score * 100}%` } })), h("span", {}, `${Math.round(c.score * 100)}%`))));
  }
}

// Reads the server's answer line by line as it arrives.
export async function* lines(body) {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  for (;;) {
    const { value, done } = await reader.read();
    rest += value || "";
    const parts = rest.split("\n");
    rest = parts.pop();
    for (const p of parts) if (p.trim()) yield JSON.parse(p);
    if (done) break;
  }
  if (rest.trim()) yield JSON.parse(rest);
}
