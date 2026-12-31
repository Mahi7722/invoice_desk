// The way in. Two desks, two jobs: Finance pays, the Warehouse counts.
import { h, swap, icon, post, wait, calm } from "/js/dom.js";
import { INK, rubberStamp } from "/js/stamp.js";
import { cartons } from "/js/cartons.js";

const TEXT = {
  finance: { does: "Check invoices, answer the questions and mark them as paid.", go: "Log in to Finance" },
  warehouse: { does: "Count what arrives, so nobody pays for goods that didn't.", go: "Log in to the Warehouse" },
};

function door(login, entered) {
  const { role, title, name, password } = login, problem = h("p", { class: "wrong", role: "alert", hidden: true });
  const who = h("input", { type: "text", id: `${role}-name`, value: name, maxlength: 40, autocomplete: "off", required: true });
  const key = h("input", { type: "password", id: `${role}-password`, value: password || "", autocomplete: "off", required: true });
  const eye = h("button", { class: "eye", type: "button", "aria-label": "Show password", title: "Show password", onclick: () => {
    const show = key.type === "password", word = show ? "Hide password" : "Show password";
    key.type = show ? "text" : "password";
    swap(eye, icon(show ? "eyeOff" : "eye"));
    eye.title = word;
    eye.setAttribute("aria-label", word);
  } }, icon("eye"));
  const button = h("button", { class: "btn", type: "submit" }, TEXT[role].go);
  const art = role === "finance"
    ? h("div", { class: "stack", "aria-hidden": "true" }, [["bank", -8, 6, 26, 0], ["split", 5, 104, 6, 140], ["clean", -2, 52, 40, 280]].map(([id, turn, x, y, late]) =>
        h("div", { class: "sheet", vars: { "--turn": `${turn}deg`, "--x": `${x}px`, "--y": `${y}px`, "--late": `${late}ms` } }, h("img", { src: `/thumbs/${id}.webp`, alt: "" }))))
    : cartons(["PO-7006", "PO-7007", "PO-7001"]);
  const form = h("form", { onsubmit: async (e) => {
    e.preventDefault();
    button.disabled = true;
    problem.hidden = true;
    try { const { me } = await post("/api/login", { role, name: who.value, password: key.value }); entered(me); }
    catch (x) { problem.textContent = x.message; problem.hidden = false; button.disabled = false; key.focus(); }
  } }, h("div", { class: "pairs" }, h("label", { for: who.id }, "Your name", who), h("div", { class: "secret" }, h("label", { for: key.id }, "Password"), key, eye)), button, problem);
  return h("section", { class: `door ${role}`, "aria-label": `${title} login` }, h("div", { class: "in" }, art, h("h2", {}, title), h("p", { class: "does" }, TEXT[role].does), form));
}

export function login(root, state, entered, first) {
  const doors = state.logins.map((l) => door(l, entered));
  swap(root, h("div", { class: "doors" }, h("h1", { class: "visually-hidden" }, "Log in to Invoice Desk"), h("p", { class: "nameplate" }, "Invoice Desk"), doors));
  if (first) doors[state.logins.findIndex((l) => l.role === first)]?.querySelector("[type=submit]").focus();
  // Both desks get their stamp once everything has landed. Keep hold of these two, because the page may be gone by then.
  const paper = root.querySelector(".finance .sheet:last-child"), boxes = root.querySelector(".cartons"), today = new Date().toISOString();
  wait(calm() ? 0 : 900).then(() => {
    paper?.append(rubberStamp("APPROVED", today, INK.green, { cls: "small" }));
    boxes?.append(rubberStamp("COUNTED", today, INK.blue, { cls: "on-box" }));
  });
}
