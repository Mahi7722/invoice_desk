// The tray: drop an invoice in, or pick one of the samples.
import { h, icon } from "/js/dom.js";

const LIMIT = 4 * 1024 * 1024;
const STEPS = [
  ["Read", "Gemini turns the PDF or photo into plain fields. This is the only step that uses AI."],
  ["Check the invoice", "Is anything missing, and do the sums add up?"],
  ["Check the vendor", "Are they approved, and is it the bank account we know?"],
  ["Find the order", "By its number, or by items and amount when there's no number."],
  ["Compare", "Is it a repeat? Does it fit what's left on the order?"],
  ["Decide", "Approve, ask a person, or reject, with the reasons."],
];

// Phone photos are often too big to upload, so shrink them first.
async function shrink(file) {
  if (!file.type.startsWith("image/") || file.size <= LIMIT * 0.85) return file;
  const picture = await createImageBitmap(file), k = Math.min(1, 2400 / Math.max(picture.width, picture.height));
  const canvas = h("canvas", { width: Math.round(picture.width * k), height: Math.round(picture.height * k) });
  canvas.getContext("2d").drawImage(picture, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.86));
  return new File([blob], file.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" });
}

export function home(state, begin, message) {
  const warning = h("p", { class: "warning", role: "alert", hidden: !message }, message || "");
  const warn = (text) => { warning.textContent = text; warning.hidden = false; warning.scrollIntoView({ block: "nearest" }); };
  const take = async (file) => {
    if (!file) return;
    if (/\.(heic|heif)$/i.test(file.name)) return warn("iPhone HEIC photos aren't supported. Save it as a JPG or PDF first.");
    if (!/^(application\/pdf|image\/(png|jpeg|webp))$/.test(file.type)) return warn("This file type isn't supported. Use a PDF, JPG, PNG or WEBP.");
    file = await shrink(file).catch(() => file);
    if (file.size > LIMIT) return warn("The file is over 4 MB. Save a smaller copy and try again.");
    begin({ file });
  };
  const chooser = h("input", { type: "file", accept: ".pdf,.png,.jpg,.jpeg,.webp", class: "visually-hidden", tabindex: "-1", "aria-hidden": "true", onchange: (e) => take(e.target.files[0]) });
  const tray = h("section", { class: "tray" }, h("div", { class: "wrap" },
    h("h1", {}, "Which invoice should we check?"),
    h("p", { class: "lead" }, "Drop in a PDF or a photo, or pick one from the tray. You'll see every check as it happens, and the reason for the decision."),
    warning, chooser,
    h("div", { class: "sheets" },
      h("button", { class: "pick drop", type: "button", onclick: () => chooser.click() }, h("span", { class: "paper" }, icon("upload"), h("span", {}, "Drop your invoice here")), h("strong", {}, "Choose a file"), h("span", { class: "about" }, "PDF, JPG or PNG, up to 4 MB.")),
      state.samples.map((s) => h("button", { class: "pick", type: "button", onclick: () => begin({ sample: s.id }) },
        h("span", { class: "paper" }, h("img", { src: `/thumbs/${s.id}.webp`, alt: "", width: 560, height: 792 })), h("strong", {}, s.title), h("span", { class: "about" }, s.about), h("span", { class: "kind" }, s.kind))))));
  let depth = 0;
  tray.addEventListener("dragenter", (e) => { e.preventDefault(); depth++; tray.classList.add("over"); });
  tray.addEventListener("dragleave", () => { if (--depth <= 0) { depth = 0; tray.classList.remove("over"); } });
  tray.addEventListener("dragover", (e) => e.preventDefault());
  tray.addEventListener("drop", (e) => { e.preventDefault(); depth = 0; tray.classList.remove("over"); take(e.dataTransfer.files[0]); });
  return [tray, h("section", { class: "how" }, h("div", { class: "wrap" },
    h("h2", {}, "The AI reads. Fixed rules decide."),
    h("p", { class: "soft", style: { marginTop: "6px", maxWidth: "70ch" } }, `Each invoice sent to ${state.company.short_name} goes through six steps. The same invoice always gets the same answer, and you can open any step to see why.`),
    h("ol", { class: "steps" }, STEPS.map(([t, d], i) => h("li", {}, h("h3", {}, `${i + 1}. ${t}`), h("p", {}, d))))))];
}
