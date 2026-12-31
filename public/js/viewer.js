// Shows the invoice, draws boxes around what was read, and stamps the decision on it.
import { h, swap, calm } from "/js/dom.js";
import { INK, rubberStamp } from "/js/stamp.js";

let library;
const pdfjs = () => (library ??= import("/vendor/pdf.min.js").then((lib) => {
  lib.GlobalWorkerOptions.workerSrc = "/vendor/pdf.worker.min.js";
  return lib;
}));

const squash = (s) => String(s ?? "").toUpperCase().replace(/[^A-Z0-9]/g, "");
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

function datePatterns(iso) {
  if (!/^\d{4}-\d\d-\d\d$/.test(iso || "")) return [];
  const [y, m, d] = iso.split("-"), month = MONTHS[+m - 1];
  const days = [String(+d), d];
  return days.flatMap((n) => [`${n}${month}${y}`, `${n}${month.slice(0, 3)}${y}`, `${month}${n}${y}`, `${month.slice(0, 3)}${n}${y}`, `${n}${m}${y}`, `${y}${m}${n}`]).map(squash);
}
const amountPatterns = (n) => (n === null || n === undefined ? [] : [squash(Number(n).toFixed(2)), squash(String(Math.round(n)))]);

export class Viewer {
  constructor(name, link) {
    this.pages = h("div", { class: "pages" }, h("div", { class: "leaf waiting" }));
    this.link = link ? h("a", { href: link, target: "_blank", rel: "noopener" }, "Open the original") : null;
    this.root = h("section", { class: "desk", "aria-label": "The invoice", tabindex: "0" }, h("div", { class: "deskbar" }, h("strong", {}, name), this.link), this.pages);
    this.leaves = [];
    this.marks = new Map();
    this.words = [];
  }

  async open({ url, file, mime }) {
    try {
      let data;
      if (file) data = await file.arrayBuffer();
      else {
        const r = await fetch(url);
        if (!r.ok) throw new Error("gone");
        data = await r.arrayBuffer();
      }
      if (mime === "application/pdf") await this.#pdf(data);
      else await this.#picture(new Blob([data], { type: mime }));
    } catch (problem) {
      if (problem.message !== "gone") console.warn("viewer:", problem);
      this.link?.remove();
      swap(this.pages, h("div", { class: "leaf missing-file" }, h("p", {}, problem.message === "gone" ? "The original file wasn't kept, because it was large. The results are still here." : "This file can't be shown here, but it was still checked.")));
    }
    return this;
  }

  async #pdf(data) {
    const lib = await pdfjs();
    const doc = await lib.getDocument({ data, standardFontDataUrl: "/vendor/standard_fonts/", wasmUrl: "/vendor/wasm/", isEvalSupported: false }).promise;
    const leaves = [];
    for (let n = 1; n <= Math.min(doc.numPages, 5); n++) {
      const page = await doc.getPage(n);
      const base = page.getViewport({ scale: 1 });
      const width = Math.max(560, this.pages.clientWidth || 560) * Math.min(2, Math.max(1.5, devicePixelRatio || 1));
      const view = page.getViewport({ scale: width / base.width });
      const canvas = h("canvas", { width: Math.floor(view.width), height: Math.floor(view.height) });
      await page.render({ canvas, canvasContext: canvas.getContext("2d"), viewport: view }).promise;
      const leaf = h("div", { class: "leaf" }, canvas);
      leaves.push(leaf);
      const text = await page.getTextContent();
      this.words[n] = text.items.filter((i) => i.str.trim()).map((i) => {
        const t = lib.Util.transform(base.transform, i.transform), size = Math.hypot(t[2], t[3]);
        return { s: squash(i.str), x1: t[4] / base.width, x2: (t[4] + i.width) / base.width, y1: (t[5] - size * 0.92) / base.height, y2: (t[5] + size * 0.26) / base.height };
      }).filter((w) => w.s);
    }
    this.leaves = leaves;
    swap(this.pages, leaves);
  }

  async #picture(blob) {
    const img = h("img", { alt: "The uploaded invoice", src: URL.createObjectURL(blob) });
    await img.decode();
    this.leaves = [h("div", { class: "leaf" }, img)];
    swap(this.pages, this.leaves);
  }

  scanning(on) {
    this.sweep?.remove();
    const leaf = this.leaves[0];
    if (!on || !leaf) return;
    this.sweep = h("div", { class: "scanline", vars: { "--leaf-height": `${leaf.clientHeight - 90}px` } });
    leaf.append(this.sweep);
  }

  // ---- Finding where a value is printed
  #run(words, target, last) {
    if (!target || target.length < 3) return null;
    let best = null;
    for (let a = 0; a < words.length; a++) {
      let joined = "";
      for (let b = a; b < Math.min(words.length, a + 7); b++) {
        joined += words[b].s;
        if (joined.includes(target)) {
          const hit = { from: a, to: b, span: b - a };
          if (!best || hit.span < best.span || (last && hit.span === best.span)) best = hit;
          break;
        }
      }
    }
    return best && words.slice(best.from, best.to + 1);
  }

  locate(name, fields) {
    const targets = {
      vendor_name: [squash(fields.vendor_name)],
      vendor_gstin: [squash(fields.vendor_gstin)],
      bill_to_gstin: [squash(fields.bill_to_gstin)],
      delivery_address: [squash(fields.delivery_address), squash(fields.delivery_address).slice(0, 24)],
      irn: [squash(fields.irn), squash(fields.irn).slice(0, 32)],
      invoice_number: [squash(fields.invoice_number)],
      invoice_date: datePatterns(fields.invoice_date),
      po_number: [squash(fields.po_number)],
      service_period: [squash(fields.service_period)],
      total: amountPatterns(fields.total),
      bank_account: [squash(fields.bank_account)],
      notes: [squash((fields.notes || "").split(/[.!]/)[0])],
      lines: (fields.lines || []).map((l) => squash(l.description)),
    }[name] || [];
    for (let page = 1; page < this.words.length; page++) {
      const words = this.words[page];
      if (!words?.length) continue;
      if (name === "lines") {
        const rows = targets.map((t) => this.#run(words, t) || this.#run(words, t.slice(0, 18))).filter(Boolean).flat();
        if (!rows.length) continue;
        const top = Math.min(...rows.map((w) => w.y1)), low = Math.max(...rows.map((w) => w.y2));
        const all = words.filter((w) => (w.y1 + w.y2) / 2 > top && (w.y1 + w.y2) / 2 < low);
        return { page, ...edges(all) };
      }
      for (const t of targets) {
        const hit = this.#run(words, t, name === "total");
        if (hit) return { page, ...edges(hit) };
      }
    }
    const seen = (fields.regions || []).find((r) => r.field === name);
    if (seen) {
      const [top, left, bottom, right] = seen.box.map((v) => v / 1000);
      const box = { page: seen.page, x1: left, y1: top, x2: right, y2: bottom };
      if ((bottom - top) * (right - left) < 0.45) return ["lines", "notes", "signature"].includes(name) ? box : this.#snap(box);
    }
    return null;
  }

  // The AI's boxes on a photo can be a few pixels off. Move them onto the nearest line of ink.
  #snap(box) {
    const source = this.leaves[box.page - 1]?.querySelector("canvas, img");
    if (!source) return box;
    if (this.inkOf !== source) {
      const W = 900, H = Math.round((W * (source.height || source.naturalHeight)) / (source.width || source.naturalWidth));
      const ctx = h("canvas", { width: W, height: H }).getContext("2d", { willReadFrequently: true });
      ctx.drawImage(source, 0, 0, W, H);
      this.inkOf = source;
      this.ink = { W, H, px: ctx.getImageData(0, 0, W, H).data };
    }
    const { W, H, px } = this.ink, grey = (x, y) => { const i = (y * W + x) * 4; return (px[i] * 3 + px[i + 1] * 6 + px[i + 2]) / 10; };
    const x1 = Math.max(0, Math.round(box.x1 * W)), x2 = Math.min(W - 1, Math.round(box.x2 * W)), reach = Math.round(H * 0.035);
    const from = Math.max(0, Math.round(box.y1 * H) - reach), to = Math.min(H - 1, Math.round(box.y2 * H) + reach);
    let paper = 0;
    for (let y = from; y <= to; y += 3) for (let x = x1; x <= x2; x += 5) paper = Math.max(paper, grey(x, y));
    const bands = [];
    for (let y = from, start = -1; y <= to + 1; y++) {
      let dark = 0;
      if (y <= to) for (let x = x1; x <= x2; x++) if (grey(x, y) < paper - 85) dark++;
      const on = dark > (x2 - x1) * 0.045;
      if (on && start < 0) start = y;
      if (!on && start >= 0) { bands.push([start, y - 1]); start = -1; }
    }
    const middle = ((box.y1 + box.y2) / 2) * H;
    const line = bands.filter(([a, b]) => b - a >= H * 0.0055 && b - a < H * 0.05).sort((p, q) => Math.abs((p[0] + p[1]) / 2 - middle) - Math.abs((q[0] + q[1]) / 2 - middle))[0];
    return line ? { ...box, y1: line[0] / H, y2: line[1] / H } : box;
  }

  mark(name, fields) {
    if (this.marks.has(name)) return this.marks.get(name);
    const spot = this.locate(name, fields), leaf = spot && this.leaves[spot.page - 1];
    if (!leaf) return null;
    const pad = 0.006, el = h("span", { class: "mark", style: {
      left: `${(spot.x1 - pad) * 100}%`, top: `${(spot.y1 - pad * 0.6) * 100}%`,
      width: `${(spot.x2 - spot.x1 + pad * 2) * 100}%`, height: `${(spot.y2 - spot.y1 + pad * 1.2) * 100}%` } });
    leaf.append(el);
    this.marks.set(name, el);
    return el;
  }
  tone(name, tone) { const el = this.marks.get(name); if (el) { el.classList.remove("quiet", "review", "fail"); if (tone) el.classList.add(tone); } }
  quiet() { for (const el of this.marks.values()) if (!el.matches(".review, .fail")) el.classList.add("quiet"); }
  focus(name, on) {
    const el = this.marks.get(name);
    if (!el) return;
    el.classList.toggle("focus", on);
    if (on) this.#reveal(el);
  }
  #reveal(el) {
    const box = el.getBoundingClientRect(), frame = this.root.getBoundingClientRect();
    if (box.top < frame.top + 10 || box.bottom > frame.bottom - 10) this.root.scrollBy({ top: box.top - frame.top - frame.height / 2 + box.height / 2, behavior: calm() ? "auto" : "smooth" });
  }

  // ---- The rubber stamp: finds the emptiest patch of paper, then lands there
  #emptySpot(w, tall) {
    const source = this.leaves[0]?.querySelector("canvas, img");
    if (!source) return { x: 0.68, y: 0.7 };
    const W = 60, H = Math.round(60 * (source.height || source.naturalHeight) / (source.width || source.naturalWidth));
    const small = h("canvas", { width: W, height: H }), ctx = small.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(source, 0, 0, W, H);
    const px = ctx.getImageData(0, 0, W, H).data, grey = new Float32Array(W * H);
    for (let i = 0; i < grey.length; i++) grey[i] = (px[i * 4] + px[i * 4 + 1] + px[i * 4 + 2]) / 3;
    const paper = [...grey].sort((a, b) => a - b)[Math.floor(grey.length * 0.7)];
    const bw = Math.round(w * W), bh = Math.round(tall * W);
    let best = { cost: Infinity, x: 0.68, y: 0.7 };
    const seen = (this.root.clientHeight - 70) / (this.leaves[0].clientHeight || 1), lowest = seen > 0.6 ? Math.min(0.86, seen) : 0.86;
    for (let y = Math.round(H * 0.3); y + bh < H * lowest; y++) for (let x = 3; x + bw < W - 3; x++) {
      let ink = 0;
      for (let j = y; j < y + bh; j++) for (let i = x; i < x + bw; i++) ink += Math.max(0, paper - grey[j * W + i] - 6);
      const cx = (x + bw / 2) / W, cy = (y + bh / 2) / H;
      const cost = ink / (bw * bh) + Math.hypot(cx - 0.68, (cy - 0.66) * 1.4) * 9;
      if (cost < best.cost) best = { cost, x: cx, y: cy };
    }
    return best;
  }
  stamp(status, iso, land = true) {
    this.rubber?.remove();
    this.paidMark?.remove();
    const leaf = this.leaves[0];
    if (!leaf) return;
    const [word, ink] = { approved: ["APPROVED", INK.green], review: ["NEEDS REVIEW", INK.amber], rejected: ["REJECTED", INK.red] }[status];
    this.spot = this.#emptySpot(0.42, 0.2);
    this.rubber = rubberStamp(word, iso, ink, { lands: land });
    Object.assign(this.rubber.style, { left: `${this.spot.x * 100}%`, top: `${this.spot.y * 100}%` });
    leaf.append(this.rubber);
    if (land) this.#reveal(this.rubber);
  }
  stampPaid(day, land = true) {
    this.paidMark?.remove();
    const leaf = this.leaves[0];
    if (!leaf || !this.spot) return;
    this.paidMark = rubberStamp("PAID", day, INK.blue, { lands: land, cls: "second" });
    Object.assign(this.paidMark.style, { left: `${Math.max(24, this.spot.x * 100 - 24)}%`, top: `${this.spot.y * 100 + 9}%` });
    leaf.append(this.paidMark);
  }
}

// The first page of a PDF or photo, small, for the paper on the front page.
export async function firstPage(url, mime, width = 420) {
  const r = await fetch(url);
  if (!r.ok) throw new Error("no file");
  const data = await r.arrayBuffer();
  if (mime !== "application/pdf") {
    const img = h("img", { alt: "", src: URL.createObjectURL(new Blob([data], { type: mime })) });
    await img.decode();
    return img;
  }
  const lib = await pdfjs(), doc = await lib.getDocument({ data, standardFontDataUrl: "/vendor/standard_fonts/", wasmUrl: "/vendor/wasm/", isEvalSupported: false }).promise;
  const page = await doc.getPage(1), base = page.getViewport({ scale: 1 }), view = page.getViewport({ scale: width / base.width });
  const canvas = h("canvas", { width: Math.floor(view.width), height: Math.floor(view.height) });
  await page.render({ canvas, canvasContext: canvas.getContext("2d"), viewport: view }).promise;
  return canvas;
}

function edges(words) {
  return { x1: Math.min(...words.map((w) => w.x1)), x2: Math.max(...words.map((w) => w.x2)), y1: Math.min(...words.map((w) => w.y1)), y2: Math.max(...words.map((w) => w.y2)) };
}
