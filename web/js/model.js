// Halaman "Model": hasil test, kurva training dari checkpoint, tes foto.
import { pct, labelText, esc, num1 } from "./format.js";
import { renderConf } from "./monitor.js";

const $ = (id) => document.getElementById(id);
let loaded = false;

export async function initModelView() {
  if (loaded) return;
  loaded = true;
  initUpload();
  let data;
  try {
    data = await (await fetch("/api/model")).json();
  } catch {
    $("charts").innerHTML = '<p class="chart-empty">Gagal memuat data model.</p>';
    loaded = false;
    return;
  }
  const t = data.test;
  const loadedInfo = data.loaded;
  const spec = [
    ["Model", t.model],
    ["Metode", t.metode],
    ["File", loadedInfo.file ? `${loadedInfo.file} (${loadedInfo.status === "ok" ? "dimuat" : loadedInfo.status === "sim" ? "simulasi aktif" : "tidak dimuat"})` : "tidak ditemukan"],
    ["Kelas", `${(loadedInfo.names.length ? loadedInfo.names : ["non_organik", "organik"]).map(labelText).join(", ")} (2)`],
    ["Dataset", t.dataset],
    ["Organik", t.komposisi.organik],
    ["Non-organik", t.komposisi.non_organik],
    ["Split", `${t.split.latih} latih · ${t.split.validasi} validasi · ${t.split.test} test`],
    ["Training", `${t.epoch} epoch · imgsz ${t.imgsz}`],
  ];
  $("spec").innerHTML = spec.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
  $("score-acc").textContent = pct(t.akurasi);
  $("score-n").textContent = `${t.benar}/${t.total}`;

  const L = t.confusion.labels;
  const M = t.confusion.matrix;
  $("cm").innerHTML =
    `<thead><tr><td></td><th scope="col" colspan="${L.length}">Tebakan</th></tr>` +
    `<tr><td></td>${L.map((l) => `<th scope="col">${esc(labelText(l))}</th>`).join("")}</tr></thead>` +
    `<tbody>${M.map(
      (r, i) =>
        `<tr><th scope="row">${i === 0 ? "Sebenarnya " : ""}${esc(labelText(L[i]))}</th>${r
          .map((v, j) => `<td class="${i === j ? "diag" : v ? "err" : "zero"}">${v}</td>`)
          .join("")}</tr>`
    ).join("")}</tbody>`;

  $("perclass").querySelector("tbody").innerHTML = Object.entries(t.per_kelas)
    .map(([k, m]) => `<tr><td>${esc(labelText(k))}</td><td class="num">${pct(m.precision)}</td><td class="num">${pct(m.recall)}</td><td class="num">${pct(m.f1)}</td></tr>`)
    .join("");
  $("caveats").innerHTML = t.keterbatasan.map((c) => `<li>${esc(c)}</li>`).join("");
  $("integration").innerHTML = `<strong>Status alat:</strong> ${esc(t.status_integrasi)}`;

  const tr = data.training;
  if (!tr) {
    $("charts").innerHTML = '<p class="chart-empty">Checkpoint tidak menyimpan riwayat training (train_results).</p>';
    $("train-src").textContent = "";
    return;
  }
  $("train-src").textContent = `Dari checkpoint ${loadedInfo.file || ""} · ${tr.epoch.length} epoch`;
  $("chart-loss").innerHTML = lineChart(tr.epoch, [
    { name: "Loss latih", cls: "s-train", ys: tr.train_loss, dash: "4 3" },
    { name: "Loss validasi", cls: "s-val", ys: tr.val_loss },
  ], { fmt: (v) => v.toFixed(2).replace(".", ",") });
  $("chart-acc").innerHTML = lineChart(tr.epoch, [
    { name: "Akurasi validasi (180 foto)", cls: "s-val", ys: tr.val_acc },
  ], { fmt: (v) => pct(v), yMax: 1 });
}

function lineChart(xs, series, { fmt, yMax } = {}) {
  const W = 560, H = 190, ml = 54, mr = 12, mt = 26, mb = 26;
  const all = series.flatMap((s) => s.ys);
  let lo = Math.min(...all), hi = yMax ?? Math.max(...all);
  const pad = (hi - lo) * 0.08 || 0.01;
  lo = Math.max(0, lo - pad);
  if (yMax == null) hi += pad;
  const x = (i) => ml + ((xs[i] - xs[0]) / (xs[xs.length - 1] - xs[0] || 1)) * (W - ml - mr);
  const y = (v) => mt + (1 - (v - lo) / (hi - lo || 1)) * (H - mt - mb);
  const ticks = 4;
  let g = '<g class="grid">';
  for (let k = 0; k <= ticks; k++) {
    const v = lo + ((hi - lo) * k) / ticks;
    g += `<line x1="${ml}" x2="${W - mr}" y1="${y(v)}" y2="${y(v)}"/><text x="${ml - 8}" y="${y(v) + 4}" text-anchor="end">${esc(fmt(v))}</text>`;
  }
  const xt = xs.filter((e) => e === 1 || e % 5 === 0);
  xt.forEach((e) => {
    const i = xs.indexOf(e);
    g += `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${e}</text>`;
  });
  g += "</g>";
  let lines = "", legend = '<g class="legend">';
  series.forEach((s, si) => {
    const d = s.ys.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
    lines += `<path class="${s.cls}" d="${d}" fill="none" stroke-width="2" ${s.dash ? `stroke-dasharray="${s.dash}"` : ""}/>`;
    lines += s.ys.map((v, i) => `<circle class="${s.cls}" cx="${x(i)}" cy="${y(v)}" r="7" fill="transparent" stroke="none"><title>${esc(s.name)} · epoch ${xs[i]}: ${esc(fmt(v))}</title></circle>`).join("");
    const lx = ml + si * 190;
    legend += `<line class="${s.cls}" x1="${lx}" x2="${lx + 22}" y1="10" y2="10" stroke-width="2" ${s.dash ? `stroke-dasharray="${s.dash}"` : ""}/><text x="${lx + 28}" y="14">${esc(s.name)}</text>`;
  });
  legend += "</g>";
  const label = series.map((s) => `${s.name}: awal ${fmt(s.ys[0])}, akhir ${fmt(s.ys[s.ys.length - 1])}`).join("; ");
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">${g}${lines}${legend}<text x="${W - mr}" y="${H - 6}" text-anchor="end" opacity="0">epoch</text></svg>`;
}

function initUpload() {
  const input = $("try-file");
  const drop = $("drop");
  input.addEventListener("change", () => input.files[0] && run(input.files[0]));
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    drop.classList.remove("over");
    const f = e.dataTransfer.files[0];
    if (f) run(f);
  });
}

async function run(file) {
  $("try-err").textContent = "";
  if (file.size > 10 * 1024 * 1024) {
    $("try-err").textContent = "Foto lebih dari 10 MB.";
    return;
  }
  const fd = new FormData();
  fd.append("file", file);
  $("try-note").textContent = "Memproses…";
  try {
    const r = await fetch("/api/predict", { method: "POST", body: fd });
    const d = await r.json();
    if (!r.ok) throw new Error(d.detail || `HTTP ${r.status}`);
    $("try-out").hidden = false;
    const img = $("try-img");
    if (img.src.startsWith("blob:")) URL.revokeObjectURL(img.src);
    img.src = URL.createObjectURL(file);
    const lbl = $("try-label");
    const below = d.confidence < d.ambang;
    lbl.textContent = `${labelText(d.label)}${below ? " (ragu)" : ""}`;
    lbl.dataset.cls = below ? "" : d.label;
    renderConf($("try-conf"), d.probs, d.label, d.ambang);
    $("try-note").textContent = `${num1(d.ms)} ms · ambang ${pct(d.ambang)} · ${file.name}`;
  } catch (e) {
    $("try-note").textContent = "";
    $("try-err").textContent = `Tes gagal: ${e.message}`;
  }
}
