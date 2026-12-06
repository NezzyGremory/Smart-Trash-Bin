// Riwayat, pengaturan, dan tombol kontrol.
import { pct, clock, labelText, esc } from "./format.js";

const $ = (id) => document.getElementById(id);

// ------------------------------------------------------------------ riwayat

const MAX_ROWS = 200;

function row(item, isNew) {
  const tag =
    item.hasil === "non_organik" ? "tag--non" : item.hasil === "organik" ? "tag--org" : "tag--man";
  const hasil = item.hasil === "-" ? "Manual" : labelText(item.hasil);
  const fail = /GAGAL/.test(item.aksi);
  const tr = document.createElement("tr");
  if (isNew) tr.className = "new";
  tr.innerHTML =
    `<td class="t">${esc(clock(item.waktu))}</td>` +
    `<td><span class="tag ${tag}">${esc(hasil)}</span></td>` +
    `<td class="num">${item.keyakinan == null ? "—" : pct(item.keyakinan)}</td>` +
    `<td class="${fail ? "aksi-fail" : ""}">${esc(item.aksi)}</td>`;
  return tr;
}

export function setHistory(items) {
  const body = $("hist-body");
  body.textContent = "";
  items.slice(-MAX_ROWS).reverse().forEach((it) => body.appendChild(row(it, false)));
  $("hist-empty").hidden = items.length > 0;
}

export function addHistory(item) {
  const body = $("hist-body");
  body.prepend(row(item, true));
  while (body.childElementCount > MAX_ROWS) body.lastElementChild.remove();
  $("hist-empty").hidden = true;
}

// ------------------------------------------------------------------ kontrol

async function post(url, body) {
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : "{}",
  });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `HTTP ${r.status}`);
  return r.json();
}

export function initControls(getState) {
  const msg = $("ctl-msg");
  const say = (text, err = false) => {
    msg.textContent = text;
    msg.classList.toggle("err", err);
  };
  const serialNote = () => {
    const h = getState()?.health?.serial;
    if (!h || h.mode === "off") return " ESP32 tidak dipakai, perintah tidak dikirim.";
    if (h.status !== "ok") return ` ESP32 ${h.port} tidak tersambung, perintah tidak terkirim.`;
    return "";
  };
  const act = (btn, url, done) =>
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        await post(url);
        const note = serialNote();
        say(done + note, Boolean(note) && !/tidak dipakai/.test(note));
      } catch (e) {
        say(`Gagal: ${e.message}`, true);
      } finally {
        btn.disabled = false;
      }
    });
  act($("btn-open"), "/api/lid/open", "Perintah buka (1) dikirim.");
  act($("btn-close"), "/api/lid/close", "Perintah tutup (0) dikirim.");
  $("btn-bg").addEventListener("click", async () => {
    try {
      await post("/api/background/reset");
      say("Latar kosong direkam ulang dari frame berikutnya.");
    } catch (e) {
      say(`Gagal: ${e.message}`, true);
    }
  });

  const segs = [...document.querySelectorAll(".seg__btn")];
  const choose = async (b) => {
    segs.forEach((x) => {
      x.setAttribute("aria-checked", String(x === b));
      x.dataset.pending = "1";
    });
    try {
      await post("/api/mode", { mode: b.dataset.mode });
      say(b.dataset.mode === "manual" ? "Mode manual: tutup hanya dibuka lewat tombol." : "Mode otomatis aktif.");
      const f = document.querySelector('[data-field="mode"]');
      if (f) f.value = b.dataset.mode;
    } catch (e) {
      say(`Gagal ganti mode: ${e.message}`, true);
    } finally {
      segs.forEach((x) => delete x.dataset.pending);
    }
  };
  segs.forEach((b, i) => {
    b.addEventListener("click", () => choose(b));
    b.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        const next = segs[(i + (e.key === "ArrowRight" ? 1 : segs.length - 1)) % segs.length];
        next.focus();
        choose(next);
        e.preventDefault();
      }
    });
  });
}

// --------------------------------------------------------------- pengaturan

const FIELDS = [
  { key: "ambang_keyakinan", num: "f-conf", range: "f-conf-r", toUi: (v) => Math.round(v * 100), fromUi: (v) => v / 100 },
  { key: "jumlah_frame", num: "f-frames", range: "f-frames-r", toUi: (v) => v, fromUi: (v) => Math.round(v) },
  { key: "ambang_gerak", num: "f-motion", range: "f-motion-r", toUi: (v) => v, fromUi: (v) => v },
  { key: "lama_buka_s", num: "f-open", range: "f-open-r", toUi: (v) => v, fromUi: (v) => v },
  { key: "lama_jeda_s", num: "f-cool", range: "f-cool-r", toUi: (v) => v, fromUi: (v) => v },
];

function fieldEl(key) {
  return document.querySelector(`.field[data-field="${key}"]`);
}

function showFieldError(key, message) {
  const f = fieldEl(key);
  if (!f) return;
  f.classList.toggle("invalid", Boolean(message));
  f.classList.remove("saved");
  let e = f.querySelector(".field__err");
  if (message) {
    if (!e) {
      e = document.createElement("p");
      e.className = "field__err";
      e.id = `${key}-err`;
      e.setAttribute("role", "alert");
      f.appendChild(e);
    }
    e.textContent = message;
    f.querySelector("input:not([type=range])").setAttribute("aria-invalid", "true");
  } else {
    e?.remove();
    f.querySelector("input:not([type=range])")?.removeAttribute("aria-invalid");
  }
}

async function save(key, value) {
  const msg = $("set-msg");
  try {
    const r = await fetch("/api/config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ [key]: value }),
    });
    const data = await r.json();
    if (r.status === 422) {
      data.errors.forEach((e) => showFieldError(e.field, e.message));
      msg.textContent = "";
      return null;
    }
    if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
    showFieldError(key, "");
    const f = fieldEl(key);
    f.classList.add("saved");
    setTimeout(() => f.classList.remove("saved"), 1200);
    msg.textContent = `Tersimpan ${new Date().toLocaleTimeString("id-ID", { hour12: false }).replace(/\./g, ":")}`;
    return data.settings;
  } catch (e) {
    msg.textContent = `Gagal menyimpan: ${e.message}`;
    return null;
  }
}

export async function initSettings() {
  const r = await fetch("/api/config");
  const { settings } = await r.json();

  for (const f of FIELDS) {
    const num = $(f.num);
    const range = $(f.range);
    const v = f.toUi(settings[f.key]);
    num.value = v;
    range.value = v;
    let t;
    const commit = () => {
      const raw = parseFloat(String(num.value).replace(",", "."));
      if (Number.isNaN(raw)) {
        showFieldError(f.key, "Isi dengan angka.");
        return;
      }
      save(f.key, f.fromUi(raw));
    };
    range.addEventListener("input", () => {
      num.value = range.value;
      clearTimeout(t);
      t = setTimeout(commit, 250);
    });
    num.addEventListener("change", () => {
      range.value = num.value;
      commit();
    });
    num.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        range.value = num.value;
        commit();
      }
    });
  }

  const port = $("f-port");
  port.value = settings.port_serial;
  $("settings").addEventListener("submit", (e) => {
    e.preventDefault();
    const v = port.value.trim().toUpperCase();
    if (!v) {
      showFieldError("port_serial", "Isi nama port, misalnya COM6.");
      return;
    }
    save("port_serial", v).then((s) => {
      if (s) $("set-msg").textContent = `Port diganti ke ${s.port_serial}. Menyambung ulang…`;
    });
  });
}
