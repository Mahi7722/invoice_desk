// Cartons on a pallet, drawn for the Warehouse side. Each label can carry an order number.
import { h } from "/js/dom.js";

const PLACES = [[34, 172, -0.6], [212, 172, 0.5], [118, 34, -2.2]]; // x, y and tilt: two below, one on top
const bars = [2, 1, 3, 1, 1, 2, 1, 3, 2, 1, 1, 3, 1, 2];

function carton(label, i) {
  let x = 96;
  const code = bars.map((w) => { const at = x; x += w + 2; return `<rect x="${at}" y="101" width="${w}" height="17"/>`; }).join("");
  return `<g class="carton" style="--late:${i * 170}ms" data-n="${i}"><g transform="rotate(${PLACES[i][2]} 86 68)">
    <rect width="172" height="136" rx="2" fill="#b98a4f"/><path d="M0 0h172v9H0z" fill="#a87a41"/><path d="M0 127h172v9H0z" fill="#9c6f38"/>
    <path d="M70 0h32v52H70z" fill="#e4cb9f"/><path d="M70 52l4-4 4 4 4-4 4 4 4-4 4 4 4-4 4 4V46H70z" fill="#e4cb9f"/>
    <g stroke="#6d4a1f" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="M22 116V92m-6 7 6-7 6 7"/><path d="M42 116V92m-6 7 6-7 6 7"/><path d="M14 122h36"/></g>
    <rect x="86" y="72" width="74" height="52" rx="1.5" fill="#fffdf8"/><text x="93" y="93" font-family="Fira Sans, sans-serif" font-weight="600" font-size="14.5" fill="#2b1e0f">${label.replace(/[^\w -]/g, "")}</text><g fill="#2b1e0f">${code}</g></g></g>`;
}

export function cartons(labels) {
  const el = h("div", { class: "cartons", "aria-hidden": "true" });
  el.innerHTML = `<svg viewBox="0 0 420 352">
    <g fill="#8d6a3c"><path d="M14 308h392v11H14z"/><path d="M14 331h392v9H14z"/></g><g fill="#74542b"><path d="M22 319h34v12H22zM193 319h34v12h-34zM364 319h34v12h-34z"/></g>
    ${labels.slice(0, 3).map((l, i) => `<g transform="translate(${PLACES[i][0]} ${PLACES[i][1]})">${carton(l, i)}</g>`).join("")}</svg>`;
  return el;
}
