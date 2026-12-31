// The rubber stamp, drawn as an uneven ink print.
import { h } from "/js/dom.js";

export const INK = { green: "#13754a", amber: "#b96500", red: "#b92d29", blue: "#2d45b8", brown: "#7a5015" };
// What each decision looks like on paper.
export const DECIDED = { approved: ["APPROVED", INK.green], review: ["NEEDS REVIEW", INK.amber], waiting: ["ON HOLD", INK.brown], rejected: ["REJECTED", INK.red] };
let n = 0;

export function rubberStamp(word, iso, ink, { lands = true, cls = "" } = {}) {
  const id = `s${++n}`, date = new Date(iso.length === 10 ? iso + "T12:00:00" : iso).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" }).replace("Sept", "Sep").toUpperCase();
  const size = word.length > 9 ? 31 : word.length > 5 ? 48 : 58;
  const el = h("div", { class: `rubber${lands ? " lands" : ""} ${cls}`, role: "img", "aria-label": `Stamped: ${word.toLowerCase()}` });
  el.innerHTML = `<svg viewBox="0 0 320 124"><defs>
    <filter id="${id}e" x="-5%" y="-5%" width="110%" height="110%"><feTurbulence type="fractalNoise" baseFrequency=".05" numOctaves="2" seed="${7 + n}" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="3.2"/></filter>
    <filter id="${id}w"><feTurbulence type="fractalNoise" baseFrequency=".42" numOctaves="3" seed="${20 + n}"/><feColorMatrix values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 -5.2 3.55"/></filter>
    <mask id="${id}m"><rect width="320" height="124" fill="#fff" filter="url(#${id}w)"/></mask></defs>
    <g mask="url(#${id}m)"><g filter="url(#${id}e)" fill="${ink}"><rect x="6" y="6" width="308" height="112" rx="13" fill="none" stroke="${ink}" stroke-width="6.5"/>
    <text x="160" y="${size === 31 ? 61 : 67}" text-anchor="middle" font-family="Archivo Black, Arial Black, sans-serif" font-size="${size}" letter-spacing=".5">${word}</text>
    <text x="160" y="99" text-anchor="middle" font-family="Fira Sans, sans-serif" font-weight="600" font-size="22" letter-spacing="1.5">${date}</text></g></g></svg>`;
  return el;
}
