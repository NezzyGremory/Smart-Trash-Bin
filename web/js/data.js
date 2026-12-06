// Tab "Data": ambil foto latih dari kamera yang sama dengan alat.
import { esc } from "./format.js";

const $ = (id) => document.getElementById(id);
const NAMA = { kosong: "Kosong", non_organik: "Non-organik", organik: "Organik" };
let busy = false;
let bound = false;

export function stopDataView() {
  const img = $("data-video");
  if (img.getAttribute("src")) img.removeAttribute("src");   // putuskan stream saat tab lain dibuka
}

async function capture(label, tag) {
  const r = await fetch("/api/dataset/capture", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ label, tag }),
  });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || `HTTP ${r.status}`);
  return d;
}

function render(d, min = 30, rec = 80) {
  const body = $("data-table").querySelector("tbody");
  body.innerHTML = Object.entries(d.counts)
    .map(([k, v]) => {
      const cls = v.total >= rec ? "ok-text" : v.total >= min ? "" : "warn-text";
      const tags = Object.entries(v.tags).map(([t, n]) => `${esc(t)} ${n}`).join(" · ") || "—";
      return `<tr><td>${esc(NAMA[k] || k)}</td><td class="num ${cls}">${v.total}</td><td>${tags}</td></tr>`;
    })
    .join("");
  $("data-hint").textContent = d.ready
    ? "Cukup untuk melatih. Lebih banyak lebih akurat."
    : `Belum cukup: tiap kelas minimal ${min} foto.`;
}

async function refresh() {
  try {
    const d = await (await fetch("/api/dataset")).json();
    render(d, d.min, d.recommended);
  } catch {
    $("data-hint").textContent = "Gagal memuat jumlah foto.";
  }
}

export function initDataView() {
  $("data-video").src = `/video?d=${Date.now()}`;
  refresh();
  if (bound) return;
  bound = true;
  const msg = (t, err = false) => {
    $("data-msg").textContent = t;
    $("data-msg").classList.toggle("err", err);
  };
  const args = () => ({
    label: document.querySelector('input[name="klass"]:checked').value,
    tag: $("data-tag").value,
  });
  const lock = (on) => {
    busy = on;
    $("data-one").disabled = on;
    $("data-burst").disabled = on;
  };
  $("data-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (busy) return;
    lock(true);
    try {
      const d = await capture(args().label, args().tag);
      render(d);
      msg("Tersimpan 1 foto.");
    } catch (err) {
      msg(`Gagal: ${err.message}`, true);
    } finally {
      lock(false);
    }
  });
  $("data-burst").addEventListener("click", async () => {
    if (busy) return;
    lock(true);
    const { label, tag } = args();
    try {
      let d;
      for (let i = 1; i <= 30; i++) {
        msg(`Mengambil ${i}/30… gerakkan benda perlahan (miring, dekat, jauh).`);
        d = await capture(label, tag);
        await new Promise((r) => setTimeout(r, 270));
      }
      render(d);
      msg("Selesai: 30 foto tersimpan.");
    } catch (err) {
      msg(`Berhenti: ${err.message}`, true);
    } finally {
      lock(false);
      refresh();
    }
  });
}
