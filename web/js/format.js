// Format angka gaya Indonesia (koma desimal).
const nf1 = new Intl.NumberFormat("id-ID", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const nf0 = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 });

export const pct = (p) => (p == null ? "—" : `${nf1.format(p * 100)}%`);
export const pct0 = (p) => (p == null ? "—" : `${nf0.format(p * 100)}%`);
export const num1 = (x) => (x == null ? "—" : nf1.format(x));
export const secs = (s) => (s == null ? "" : `${nf1.format(s)} s`);

export const LABEL = { non_organik: "Non-organik", organik: "Organik", kosong: "Kosong" };
export const labelText = (k) => LABEL[k] || (k ? k.replace(/_/g, " ") : "—");

export function clock(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).replace(/\./g, ":");
}

export function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}
