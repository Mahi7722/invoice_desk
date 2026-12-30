// What the checks compare against: orders, vendors, settled invoices and the rules.
import { h, swap, getJSON, inr, count, niceDate, icon } from "/js/dom.js";

const TABS = [["orders", "Purchase orders"], ["vendors", "Vendors"], ["paid", "Settled invoices"], ["rules", "Rules"]];
const head = (...cols) => h("thead", {}, h("tr", {}, cols.map((c) => (Array.isArray(c) ? h("th", { class: "num" }, c[0]) : h("th", {}, c)))));
const grid = (...kids) => h("div", { class: "scroll" }, h("table", { class: "ledger" }, kids));

const VIEWS = {
  orders: (d) => grid(head("Order", "Vendor", "What was ordered", ["Value before tax"], "Billed so far", ["Left"]), h("tbody", {}, d.orders.map((o) => h("tr", {},
    h("td", {}, h("strong", { style: { fontWeight: 600 } }, o.id), h("small", {}, o.status === "closed" ? "Closed" : `Raised ${niceDate(o.raised)}`)), h("td", {}, o.vendor),
    h("td", {}, o.lines.map((l) => h("div", {}, `${count(l.quantity)} ${l.unit}, ${l.item}`, h("small", {}, `at ${inr(l.unit_price)}`)))), h("td", { class: "num" }, inr(o.value)),
    h("td", {}, o.billed ? inr(o.billed) : "Nothing yet", h("div", { class: "meter", role: "img", "aria-label": `${Math.round((o.billed / o.value) * 100)}% billed` }, h("i", { style: { width: `${Math.min(100, (o.billed / o.value) * 100)}%` } })), o.invoices.length ? h("small", { style: { marginTop: "5px" } }, o.invoices.map((i) => i.invoice_number).join(", ")) : null),
    h("td", { class: "num" }, inr(Math.max(0, o.value - o.billed))))))),
  vendors: (d) => grid(head("Vendor", "Supplies", "Status", "Bank account on file", "Who to call"), h("tbody", {}, d.vendors.map((v) => h("tr", {},
    h("td", {}, h("strong", { style: { fontWeight: 600 } }, v.name), h("small", {}, `GSTIN ${v.gstin}`)), h("td", {}, v.supplies),
    h("td", {}, h("span", { class: `state ${v.status === "approved" ? "approved" : "rejected"}` }, icon(v.status === "approved" ? "tick" : "cross"), v.status === "approved" ? "Approved" : "Blocked"), v.blocked_reason ? h("small", {}, v.blocked_reason) : null),
    h("td", { class: "figures" }, v.bank.account, h("small", {}, v.bank.name)), h("td", { class: "figures" }, v.contact, h("small", {}, v.phone)))))),
  paid: (d) => grid(head("Invoice", "Vendor", "Order", "For", ["Total"], "Settled"), h("tbody", {}, d.paid.map((p) => h("tr", {},
    h("td", {}, h("strong", { style: { fontWeight: 600 } }, p.invoice_number)), h("td", {}, p.vendor), h("td", {}, p.po_id || "None"), h("td", {}, p.service_period || niceDate(p.invoice_date)), h("td", { class: "num" }, inr(p.total)),
    h("td", {}, `${p.status === "paid" ? "Paid" : "Approved"} ${niceDate(p.settled_on)}`))))),
  rules: (d) => grid(head("Rule", "Setting", "Why"), h("tbody", {}, d.rules.map((r) => h("tr", {}, h("td", {}, h("strong", { style: { fontWeight: 600 } }, r.name)), h("td", { style: { whiteSpace: "nowrap" } }, r.value), h("td", {}, r.why))))),
};
const ABOUT = {
  orders: "Invoices are compared with these orders, before tax.",
  vendors: "Only approved vendors can be paid, and only to the account on file.",
  paid: "New invoices are checked against this list to catch repeats. Approved uploads are added to it.",
  rules: "These settings are our own assumptions. A real company would choose its own.",
};

export async function records(root, tab = "orders") {
  const data = await getJSON("/api/records");
  const pick = VIEWS[tab] ? tab : "orders";
  swap(root, h("div", { class: "wrap board" }, h("h1", {}, "Records"),
    h("nav", { class: "tabs", "aria-label": "Records" }, TABS.map(([id, label]) => h("a", { href: `#/records/${id}`, "aria-current": String(id === pick) }, label))),
    h("p", { class: "soft", style: { marginTop: "18px" } }, ABOUT[pick]), VIEWS[pick](data)));
}
