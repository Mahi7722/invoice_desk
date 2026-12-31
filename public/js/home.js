// Today: what came in, what needs a person, what still has to be paid.
import { h, swap, icon, getJSON, post, inr, shortInr, many, ago, when, shortDay, stateTag, calm, wait } from "/js/dom.js";
import { firstPage } from "/js/viewer.js";
import { INK, rubberStamp } from "/js/stamp.js";
import { lines } from "/js/run.js";

const LIMIT = 4 * 1024 * 1024, EVERY = 30_000;
const STEPS = [
  ["Read", "Gemini turns the PDF or photo into plain fields. This is the only step that uses AI."],
  ["Check the invoice", "Is it complete, is it ours, and do the sums add up?"],
  ["Check the vendor", "Are they approved? Do the GST number, IRN and bank account match?"],
  ["Find the order", "By its number, or by items and amount. It must be older than the invoice."],
  ["Compare", "Is it a repeat? Does it fit what's left on the order?"],
  ["Check the delivery", "Did the warehouse count as many as they billed for?"],
  ["Decide", "Approve, ask a person, or reject, with the reasons."],
];
const STAGE_KEYS = ["read", "invoice", "vendor", "order", "compare", "delivery", "decide"];
const DOING = ["Reading", "Checking the sums", "Checking the vendor", "Finding the order", "Comparing", "Checking the delivery", "Deciding"];
const STAMP = { approved: ["APPROVED", INK.green], review: ["NEEDS REVIEW", INK.amber], rejected: ["REJECTED", INK.red] };
const LEAN = [[-9, 2, 20], [6, 92, 4], [-3, 44, 34], [3, 60, 14]];

// Phone photos are often too big to upload, so shrink them first.
async function shrink(file) {
  if (!file.type.startsWith("image/") || file.size <= LIMIT * 0.85) return file;
  const picture = await createImageBitmap(file), k = Math.min(1, 2400 / Math.max(picture.width, picture.height));
  const canvas = h("canvas", { width: Math.round(picture.width * k), height: Math.round(picture.height * k) });
  canvas.getContext("2d").drawImage(picture, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.86));
  return new File([blob], file.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" });
}

export class Today {
  constructor(root, state, begin, message) {
    Object.assign(this, { root, state, begin, message });
    this.rows = new Map(); // email id -> row on screen
    this.results = new Map(); // what "Check all" found while this page is open
    this.sheets = new Map(); // email id -> its paper on the desk
    this.top = 1;
  }
  close() {
    this.closed = true;
    clearInterval(this.timer);
    document.removeEventListener("visibilitychange", this.wake);
    for (const [name, fn] of this.drops || []) document.removeEventListener(name, fn);
    document.title = "Invoice Desk";
  }

  async open() {
    this.data = await getJSON("/api/today");
    if (this.closed) return;
    this.#frame();
    this.looking = this.state.inbox && !this.data.inbox.waiting.length;
    this.#draw();
    if (this.state.inbox) {
      // Give the mailbox a moment, so the page can open with what's really there.
      if (this.looking) { await Promise.race([this.look(false, true), wait(5000)]); this.looking = false; if (this.closed) return; this.#draw(); } else setTimeout(() => this.look(), 1200);
      this.timer = setInterval(() => document.visibilityState === "visible" && !this.busy && this.look(), EVERY);
      this.wake = () => document.visibilityState === "visible" && !this.busy && this.look();
      document.addEventListener("visibilitychange", this.wake);
    }
    this.loaded = true;
    this.#papers();
  }

  // ---- The page
  #frame() {
    this.warning = h("p", { class: "warning", role: "alert", hidden: !this.message }, this.message || "");
    this.chooser = h("input", { type: "file", accept: ".pdf,.png,.jpg,.jpeg,.webp", class: "visually-hidden", tabindex: "-1", "aria-hidden": "true", onchange: (e) => this.#take(e.target.files[0]) });
    this.stack = h("div", { class: "stack", "aria-hidden": "true" });
    this.title = h("h1", { "aria-live": "polite" });
    this.line = h("p", { class: "lead" });
    this.buttons = h("div", { class: "row" });
    this.post = h("div", { class: "post" });
    this.list = h("section", { class: "docket", "aria-label": "Inbox" });
    this.figures = h("dl", { class: "figs five" });
    swap(this.root,
      h("section", { class: "blotter" }, h("div", { class: "wrap" }, this.stack, h("div", { class: "words" }, this.title, this.line, this.warning, this.buttons, this.post), this.chooser)),
      h("div", { class: "wrap today" }, this.list, this.figures,
        this.samples = h("section", { class: "samples" }, h("h2", {}, "Try a tricky one"), h("p", { class: "soft", style: { marginTop: "4px" } }, "Eight ready-made invoices. Two are normal and six are the kind that catch people out."),
          h("div", { class: "sheets" }, this.state.samples.map((s) => h("button", { class: "pick", type: "button", onclick: () => this.begin({ sample: s.id }) },
            h("span", { class: "paper" }, h("img", { src: `/thumbs/${s.id}.webp`, alt: "", width: 560, height: 792, loading: "lazy" })), h("strong", {}, s.title), h("span", { class: "about" }, s.about), h("span", { class: "kind" }, s.kind))))),
        h("section", { class: "how" }, h("h2", {}, "The AI reads. Fixed rules decide."),
          h("p", { class: "soft", style: { marginTop: "4px", maxWidth: "70ch" } }, `Each invoice sent to ${this.state.company.short_name} goes through seven steps. The same details always get the same answer, and you can open any step to see why.`),
          h("ol", { class: "steps" }, STEPS.map(([t, d], i) => h("li", {}, h("h3", {}, `${i + 1}. ${t}`), h("p", {}, d)))))));
    this.#dropAnywhere();
  }

  #isNew(item) { return !this.state.since || item.found_at > this.state.since; }

  #draw() {
    const { inbox, waiting, counting, owed, paid, records } = this.data;
    const fresh = inbox.waiting.filter((i) => this.#isNew(i)), older = inbox.waiting.length - fresh.length, all = inbox.waiting.length, tidy = this.results.size && !all;
    const answers = waiting.count ? `${many(waiting.count, "invoice is", "invoices are")} waiting for your answer.` : "";
    let title, line;
    if (this.looking) {
      title = "Looking for new invoices";
      line = "This takes a second or two.";
    } else if (this.busy) {
      title = `Checking ${many(all, "invoice")}`;
      line = "The AI reads each one. Then the same fixed rules decide.";
    } else if (tidy) {
      const n = (s) => [...this.results.values()].filter((r) => r.status === s).length, parts = [[n("approved"), "approved"], [n("review"), "for you to look at"], [n("rejected"), "rejected"]].filter(([c]) => c).map(([c, w]) => `${c} ${w}`);
      title = `${many(this.results.size, "invoice")} checked`;
      line = `${parts.join(", ")}. Open any of them to see why.`;
    } else if (fresh.length) {
      title = `${many(fresh.length, "new invoice")} came in`;
      line = [older ? `${many(older, "older one still needs", "older ones still need")} checking.` : "", answers].filter(Boolean).join(" ") || "Check them one by one, or all at once.";
    } else if (all) {
      title = `${many(all, "invoice still needs", "invoices still need")} checking`;
      line = `Nothing new since your last visit. ${answers}`.trim();
    } else if (waiting.count) {
      title = many(waiting.count, "invoice needs your answer", "invoices need your answer");
      line = inbox.connected ? "Nothing new in the inbox." : "Answer them from the dashboard, or check a new invoice.";
    } else {
      title = this.data.checked ? "You're all caught up" : "Which invoice should we check?";
      line = this.data.checked ? "Nothing is waiting. Drop in an invoice whenever you're ready." : "Drop in a PDF or a photo. You'll see every check as it happens, and the reason for the decision.";
    }
    this.title.textContent = title;
    this.line.textContent = line;
    document.title = fresh.length ? `(${fresh.length}) Invoice Desk` : "Invoice Desk";
    const upload = h("button", { class: `btn ${all ? "ghost" : "light"}`, type: "button", onclick: () => this.chooser.click() }, icon("upload"), "Upload an invoice");
    swap(this.buttons, all ? h("button", { class: "btn light", type: "button", disabled: this.busy, onclick: () => this.#checkAll() }, this.busy ? "Checking…" : all === 1 ? "Check it now" : `Check all ${all}`) : null, upload,
      all ? null : h("button", { class: "btn ghost", type: "button", onclick: () => { this.samples.scrollIntoView({ behavior: calm() ? "auto" : "smooth", block: "start" }); this.samples.querySelector(".pick").focus({ preventScroll: true }); } }, "Try a sample"),
      waiting.count && !all ? h("a", { class: "btn ghost", href: "#/dashboard/review" }, "See what's waiting") : null, h("a", { class: "btn ghost", href: "#/records/orders/update" }, icon("sheet"), "Update records"));
    this.#address(inbox);
    this.#docket(inbox);
    const figure = (label, value, small, link) => h("div", {}, h("dt", {}, label), h("dd", {}, value, h("small", {}, link ? h("a", { href: link }, small) : small)));
    swap(this.figures,
      figure("Waiting for your answer", waiting.count, waiting.count ? `${inr(waiting.total)} on hold` : "Nothing right now", waiting.count ? "#/dashboard/review" : null),
      figure("Waiting for the warehouse", counting.count, counting.count ? `${inr(counting.total)} not counted yet` : "Nothing right now", counting.count ? "#/dashboard/counting" : null),
      figure("Approved, not paid yet", owed.count, owed.count ? `${inr(owed.total)}${owed.rows[0].pay_by ? `, next due ${shortDay(owed.rows[0].pay_by)}` : ""}` : "Nothing to pay", owed.count ? "#/dashboard/owed" : null),
      figure("Paid", paid.count, paid.count ? `${shortInr(paid.total)} so far` : "Nothing yet", paid.count ? "#/dashboard/paid" : null),
      figure("Company records", `${records.orders} orders`, `${records.source.name}${records.source.added?.length ? " and your changes" : ""}${records.updated_at ? `, updated ${ago(records.updated_at)}` : ""}`, "#/records"));
  }

  #address(inbox) {
    if (!inbox.connected) return swap(this.post);
    const copy = h("button", { class: "linklike", type: "button", onclick: async () => { try { await navigator.clipboard.writeText(inbox.address); copy.textContent = "Copied"; setTimeout(() => (copy.textContent = "Copy the address"), 1800); } catch { copy.textContent = "Select it to copy"; } } }, "Copy the address");
    const now = h("button", { class: "linklike", type: "button", onclick: async () => { now.textContent = "Looking…"; await this.look(true); now.textContent = "Look now"; } }, "Look now");
    swap(this.post, icon("mail"), h("div", {}, h("p", {}, "Email an invoice to ", h("strong", {}, inbox.address), " and it lands here."), h("small", {}, inbox.problem || "This is a public demo, so send made-up invoices only."), h("p", { class: "acts" }, copy, now)));
  }

  // ---- The inbox list
  #docket(inbox) {
    if (!inbox.connected && !inbox.waiting.length) { this.list.hidden = true; return; }
    this.list.hidden = false;
    const spare = Math.max(0, 5 - inbox.waiting.length), earlier = inbox.checked.filter((i) => !this.results.has(i.id)).slice(0, spare);
    const newest = (a, b) => (a.received_at < b.received_at ? 1 : -1);
    const items = [...[...inbox.waiting, ...inbox.checked.filter((i) => this.results.has(i.id))].sort(newest), ...earlier];
    if (!items.length) { this.rows.clear(); return swap(this.list, h("p", { class: "quietly" }, "The inbox is empty. Email an invoice to the address above and watch it land here.")); }
    const keep = new Map();
    for (const item of items) keep.set(item.id, this.rows.get(item.id) || this.#row(item));
    this.rows = keep;
    for (const item of items) this.#paint(item);
    swap(this.list, h("ul", { class: "mail" }, [...keep.values()].map((r) => r.li)));
  }
  #row(item) {
    const r = { tag: h("span", { class: "tag" }), dots: h("span", { class: "dots", hidden: true }, STAGE_KEYS.map(() => h("i"))), end: h("span", { class: "end" }) };
    r.li = h("li", { class: this.loaded ? "drops" : "", onanimationend: () => r.li.classList.remove("drops") }, r.tag, h("div", { class: "who" }, h("span", {}, h("strong", {}, item.name), h("small", {}, item.file)), h("span", { class: "soft" }, item.subject)), h("time", { class: "soft", datetime: item.received_at }, when(item.received_at)), r.dots, r.end);
    return r;
  }
  #paint(item) {
    const r = this.rows.get(item.id), done = this.results.get(item.id) || (item.status === "checked" && { status: item.result?.status, run_id: item.run_id });
    if (r.running) return;
    r.tag.textContent = done ? "" : this.#isNew(item) ? "New" : "Older";
    r.tag.className = `tag${!done && this.#isNew(item) ? " new" : ""}`;
    r.dots.hidden = true;
    if (done) return swap(r.end, stateTag(done.status), h("a", { class: "btn small", href: `#/run/${done.run_id}` }, "Open"));
    swap(r.end, h("button", { class: "btn small", type: "button", disabled: this.busy, onclick: () => this.begin({ mail: item.id, mime: item.mime }) }, "Check"),
      h("button", { class: "linklike soft", type: "button", disabled: this.busy, "aria-label": `Remove ${item.file}`, onclick: async () => { this.data.inbox = { ...this.data.inbox, ...(await post(`/api/inbox/${item.id}/remove`)) }; this.#draw(); } }, "Remove"));
  }

  async look(now, first) {
    try {
      const inbox = await getJSON(`/api/inbox${now ? "?now=1" : ""}`);
      if (this.closed) return;
      const known = new Set(this.data.inbox.waiting.map((i) => i.id)), arrived = inbox.waiting.filter((i) => !known.has(i.id));
      this.data.inbox = inbox;
      this.#draw();
      if (arrived.length && !first) this.#papers(arrived);
    } catch { /* A missed look is fine. The next one is 30 seconds away. */ }
  }

  // ---- Check everything that's waiting, a few at a time, right in the list
  async #checkAll() {
    this.busy = true;
    const queue = this.data.inbox.waiting.slice();
    this.#draw();
    const worker = async () => { for (let item = queue.shift(); item && !this.closed; item = queue.shift()) await this.#checkHere(item); };
    await Promise.all([worker(), worker()]);
    this.busy = false;
    if (this.closed) return;
    this.data = await getJSON("/api/today").catch(() => this.data);
    this.#draw();
  }
  async #checkHere(item) {
    const r = this.rows.get(item.id), form = new FormData();
    if (!r) return;
    const doing = h("span", { class: "soft" }, DOING[0]);
    r.running = true;
    r.tag.textContent = "";
    r.tag.className = "tag";
    r.dots.hidden = false;
    swap(r.end, doing);
    form.set("mail", item.id);
    try {
      const response = await fetch("/api/runs", { method: "POST", body: form });
      if (!response.ok) throw new Error((await response.json().catch(() => ({}))).error || "It couldn't be checked.");
      for await (const step of lines(response.body)) {
        if (this.closed) return;
        const i = STAGE_KEYS.indexOf(step.stage?.key ?? step.key);
        if (step.event === "working") { r.dots.children[i].className = "now"; doing.textContent = DOING[i]; if (i > 0) await wait(260); }
        if (step.event === "stage") r.dots.children[i].className = step.stage.status;
        if (step.event === "decision") {
          const d = step.run.decision;
          r.dots.lastElementChild.className = { approved: "pass", review: "review", rejected: "fail" }[d.status];
          await wait(250);
          this.results.set(item.id, { status: d.status, run_id: step.run.id });
          this.#stampPaper(item, d.status);
        }
        if (step.event === "error") throw new Error(step.error);
      }
      r.running = false;
      this.#paint(item);
    } catch (problem) {
      r.running = false;
      this.#paint(item);
      swap(r.end, h("span", { class: "i-fail" }, problem.message));
    }
  }

  // ---- Paper on the desk: the real invoices that are waiting, or the samples when there are none
  async #papers(arrived) {
    const mails = (arrived || this.data.inbox.waiting).slice(0, 3);
    const jobs = mails.length ? mails.map((i) => () => firstPage(`/api/inbox/${i.id}/file`, i.mime)) : ["bank", "clean", "scan", "split"].map((id) => async () => h("img", { src: `/thumbs/${id}.webp`, alt: "" }));
    if (!arrived) swap(this.stack);
    const sheets = jobs.map((_, i) => this.#sheet(i * 150, mails[i]));
    await Promise.all(jobs.map(async (job, i) => { try { sheets[i].prepend(await job()); } catch { /* A blank sheet is fine. */ } }));
    await wait(calm() ? 0 : 650 + jobs.length * 150);
    this.stack.querySelectorAll(".rubber.got").forEach((x) => x.remove());
    if (!this.closed) sheets.at(-1)?.append(rubberStamp("RECEIVED", mails[0]?.received_at || new Date().toISOString(), INK.blue, { cls: "small got" }));
  }

  #sheet(late, item) {
    const [turn, x, y] = LEAN[this.top % LEAN.length];
    const el = h("div", { class: "sheet", vars: { "--turn": `${turn}deg`, "--x": `${x}px`, "--y": `${y}px`, "--late": `${late}ms`, "z-index": this.top++ } });
    this.stack.append(el);
    if (item) this.sheets.set(item.id, el);
    while (this.stack.childElementCount > 6) this.stack.firstElementChild.remove();
    return el;
  }
  // "Check all" stamps each paper with its decision and puts it on top of the pile.
  async #stampPaper(item, status) {
    let el = this.sheets.get(item.id);
    if (!el?.isConnected) {
      el = this.#sheet(0, item);
      try { el.prepend(await firstPage(`/api/inbox/${item.id}/file`, item.mime)); } catch { /* A blank sheet is fine. */ }
      await wait(calm() ? 0 : 450);
    }
    el.style.zIndex = this.top++;
    el.querySelectorAll(".rubber").forEach((x) => x.remove());
    el.append(rubberStamp(STAMP[status][0], new Date().toISOString(), STAMP[status][1], { cls: "small" }));
  }

  // ---- Files from this computer
  #warn(text) { this.warning.textContent = text; this.warning.hidden = false; this.warning.scrollIntoView({ block: "nearest" }); }
  async #take(file) {
    if (!file) return;
    if (/\.(xlsx|csv)$/i.test(file.name)) return this.#warn("That's a spreadsheet. Use Update records to load orders or vendors.");
    if (/\.(heic|heif)$/i.test(file.name)) return this.#warn("iPhone HEIC photos aren't supported. Save it as a JPG or PDF first.");
    if (!/^(application\/pdf|image\/(png|jpeg|webp))$/.test(file.type)) return this.#warn("This file type isn't supported. Use a PDF, JPG, PNG or WEBP.");
    file = await shrink(file).catch(() => file);
    if (file.size > LIMIT) return this.#warn("The file is over 4 MB. Save a smaller copy and try again.");
    this.begin({ file });
  }
  #dropAnywhere() {
    const cover = h("div", { class: "cover", hidden: true }, h("p", {}, "Drop the invoice anywhere"));
    this.root.append(cover);
    let depth = 0;
    const has = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
    this.drops = [
      ["dragenter", (e) => { if (has(e)) { e.preventDefault(); depth++; cover.hidden = false; } }],
      ["dragleave", (e) => { if (has(e) && --depth <= 0) { depth = 0; cover.hidden = true; } }],
      ["dragover", (e) => { if (has(e)) e.preventDefault(); }],
      ["drop", (e) => { if (has(e)) { e.preventDefault(); depth = 0; cover.hidden = true; this.#take(e.dataTransfer.files[0]); } }],
    ];
    for (const [name, fn] of this.drops) document.addEventListener(name, fn);
  }
}
