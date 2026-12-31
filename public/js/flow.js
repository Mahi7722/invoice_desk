// The seven steps as a line. Only the names show. Click one to read what it does.
import { h, swap, icon } from "/js/dom.js";

const STEPS = [
  ["scan", "Read", "Gemini reads the PDF or photo and picks out the details. No other step uses AI.", []],
  ["bill", "Check the invoice", "Is everything there, is it for us, and do the sums add up?", ["Number and date", "Our name and GST number", "Delivery address", "Sums"]],
  ["shop", "Check the vendor", "Do we know who sent it, and is the money going to the right place?", ["Approved vendor", "GST number", "IRN or signature", "Bank account"]],
  ["find", "Find the order", "By its number. If there's no number, by the items and the amount.", ["Same vendor", "Still open", "Older than the invoice"]],
  ["compare", "Compare", "Have we paid it before, and does it fit what's left on the order?", ["Not a repeat", "Items and prices", "Order total"]],
  ["box", "Check the delivery", "Did the warehouse count as many as they billed for?", ["Counted", "Arrived", "Not damaged"]],
  ["stamp", "Decide", "Approve it, ask a person, or reject it. The reasons are always shown.", []],
];

export function flow() {
  const tell = h("li", { class: "tell", id: "flow-tell", "aria-live": "polite", hidden: true });
  let open = -1;
  const nodes = STEPS.map(([picture, name, text, checks], i) => {
    const button = h("button", { type: "button", "aria-expanded": "false", "aria-controls": "flow-tell", onclick: () => {
      open = open === i ? -1 : i;
      nodes.forEach((n, k) => { n.classList.toggle("on", k === open); n.firstElementChild.setAttribute("aria-expanded", String(k === open)); });
      tell.hidden = open < 0;
      if (open < 0) return;
      swap(tell, h("p", {}, text), checks.length ? h("ul", {}, checks.map((c) => h("li", {}, icon("pass", "i-pass"), c))) : null);
      nodes[i].after(tell); // On a phone the answer opens right under the step.
    } }, h("span", { class: "dot" }, icon(picture)), h("span", { class: "name" }, name));
    return h("li", { class: `node${i ? "" : " ai"}` }, button);
  });
  return h("section", { class: "flow" }, h("div", { class: "row" }, h("h2", {}, "How it works"), h("span", { class: "soft" }, "Click a step")),
    h("ol", {}, h("li", { class: "who-does ai", "aria-hidden": "true" }, "AI"), h("li", { class: "who-does", "aria-hidden": "true" }, "Fixed rules"), nodes));
}
