// Menggambar snapshot state dari WebSocket ke panel monitor.
import { setIcon } from "./icons.js";
import { pct, pct0, num1, secs, labelText, esc } from "./format.js";

const $ = (id) => document.getElementById(id);

const STATE_ICON = {
  KOSONG: "circle",
  MENDETEKSI: "scan",
  TERBUKA: "check",
  JEDA: "hourglass",
  ORGANIK_DITOLAK: "block",
  RAGU: "question",
};
const STATE_WORD = {
  KOSONG: "Kosong",
  MENDETEKSI: "Mendeteksi",
  TERBUKA: "Terbuka",
  JEDA: "Jeda",
  ORGANIK_DITOLAK: "Organik ditolak",
  RAGU: "Ragu",
};

function describe(s) {
  if (s.health.camera.status !== "ok") return "Tidak ada gambar dari kamera. Deteksi berhenti.";
  if (s.gate === "yolo" && s.health.detector?.status === "error") return "Detektor YOLO tidak siap. Tutup tidak akan dibuka otomatis.";
  if (s.gate === "yolo" && s.health.detector?.status !== "ok") return "Memuat detektor YOLO…";
  if (s.gate === "gerak" && !s.background_ready) return "Merekam latar kosong. Jauhkan benda dari kamera.";
  const thr = pct0(s.ambang_keyakinan);
  switch (s.state) {
    case "KOSONG":
      if (s.label === "kosong") return `Model melihat area kosong (${pct(s.confidence)}).`;
      if (s.health.model.status === "error") return "Model tidak siap. Tutup tidak akan dibuka otomatis.";
      return s.gate === "yolo"
        ? "YOLO tidak melihat benda di depan kamera."
        : s.gate === "gerak" ? "Tidak ada benda di depan kamera. Model tidak dijalankan." : "Tidak ada sampah di depan kamera.";
    case "MENDETEKSI":
      if (s.mode === "manual" && s.streak >= s.needed && s.label === "non_organik")
        return "Non-organik terkonfirmasi. Mode manual: tutup tidak dibuka otomatis.";
      return `${labelText(s.label)} ${pct(s.confidence)}. Menunggu ${s.streak} dari ${s.needed} frame berturut-turut.`;
    case "TERBUKA":
      return s.held_open
        ? "Dibuka manual. Tetap terbuka sampai ditutup."
        : `Non-organik terkonfirmasi ${s.needed} frame berturut-turut. Tutup menutup sendiri.`;
    case "JEDA":
      return "Tutup sudah menutup. Menunggu jeda sebelum deteksi berikutnya.";
    case "ORGANIK_DITOLAK":
      return `Organik ${pct(s.confidence)}. Tutup tetap tertutup.`;
    case "RAGU":
      return `Keyakinan ${pct(s.confidence)} di bawah ambang ${thr}. Tidak ada aksi.`;
    default:
      return s.state;
  }
}

function healthView(kind, h, s) {
  switch (kind) {
    case "camera":
      if (h.status === "ok") return { st: "ok", txt: `${num1(h.fps)} fps` };
      if (h.status === "error") return { st: "error", txt: "gagal" };
      return { st: "connecting", txt: "membuka…" };
    case "detector":
      if (h.status === "ok") return { st: "ok", txt: h.ms == null ? "siap" : `${num1(h.ms)} ms` };
      if (h.status === "error") return { st: "error", txt: "tidak siap" };
      return { st: "connecting", txt: "memuat…" };
    case "model":
      if (h.status === "ok") return { st: "ok", txt: h.ms == null ? "siap" : `${num1(h.ms)} ms` };
      if (h.status === "sim") return { st: "sim", txt: "simulasi" };
      if (h.status === "error") return { st: "error", txt: "tidak siap" };
      return { st: "connecting", txt: "memuat…" };
    case "serial":
      if (h.mode === "off") return { st: "off", txt: "tidak dipakai" };
      if (h.status === "ok") return { st: h.mode === "mock" ? "mock" : "ok", txt: h.mode === "mock" ? `${h.port} tiruan` : `${h.port} tersambung` };
      if (h.status === "error") return { st: "error", txt: `${h.port} terputus` };
      return { st: "connecting", txt: "menyambung…" };
  }
}

const HEALTH_NAME = { camera: "Kamera", detector: "YOLO", model: "Model", serial: "ESP32" };
const HEALTH_TITLE = {
  camera: (h) => h.detail,
  detector: (h) => h.detail,
  model: (h, s) => `${h.detail}${h.fps ? ` · ${num1(h.fps)} inferensi/s` : ""}`,
  serial: (h) => `${h.detail}${h.last ? ` · balasan terakhir: ${h.last}` : ""}`,
};

let lastAlertKey = "";
let lastState = "";

export function renderState(s) {
  // ---- kesehatan
  document.querySelector('[data-health="detector"]').hidden = !s.health.detector;
  for (const kind of ["camera", "detector", "model", "serial"]) {
    const h = s.health[kind];
    if (!h) continue;
    if (!h) continue;
    const li = document.querySelector(`[data-health="${kind}"]`);
    const v = healthView(kind, h, s);
    li.dataset.status = v.st;
    li.querySelector(".health__value").textContent = v.txt;
    li.title = HEALTH_TITLE[kind](h, s) || "";
    li.setAttribute("aria-label", `${HEALTH_NAME[kind]}: ${v.txt}`);
  }
  const alerts = ["camera", "model", "serial"].filter((k) => s.health[k] && s.health[k].status === "error" && s.health[k].detail);
  const key = alerts.map((k) => k + s.health[k].detail).join("|");
  if (key !== lastAlertKey) {
    lastAlertKey = key;
    $("alerts").innerHTML = alerts
      .map((k) => `<li><span data-icon="alert"></span><span><strong>${HEALTH_NAME[k]}</strong>${esc(s.health[k].detail)}</span></li>`)
      .join("");
    $("alerts").querySelectorAll("[data-icon]").forEach((el) => setIcon(el, "alert"));
  }

  // ---- kamera + HUD
  const cam = $("cam");
  cam.dataset.state = s.state;
  const camFail = s.health.camera.status === "error";
  $("cam-fail").hidden = !camFail;
  if (camFail) $("cam-fail-detail").textContent = s.health.camera.detail;
  $("hud-state").textContent = s.background_ready ? s.state.replace("_", " ") : "MEREKAM LATAR";
  $("hud-demo").hidden = !s.demo;
  $("hud-demo").textContent = s.health.model.status === "sim" ? "DEMO · SIMULASI" : "DEMO";
  if (s.gate === "yolo") {
    $("hud-motion").innerHTML = s.objek
      ? `YOLO: <b>${esc(s.objek.name)}</b> ${pct0(s.objek.conf)}${s.objek_jumlah > 1 ? ` · +${s.objek_jumlah - 1} lain` : ""}`
      : "YOLO: tidak ada benda";
  } else if (s.gate === "model") {
    $("hud-motion").textContent = "model 3 kelas · menilai seluruh gambar";
  } else {
    const over = s.motion > s.ambang_gerak;
    $("hud-motion").innerHTML = `gerak <b>${num1(s.motion)}</b> / ${num1(s.ambang_gerak)}${over ? "" : " · di bawah ambang"}`;
  }
  const hl = $("hud-label");
  hl.textContent = s.label ? labelText(s.label) : "—";
  hl.dataset.cls = s.label && s.label !== "kosong" && s.confidence >= s.ambang_keyakinan ? s.label : "";
  $("hud-conf").textContent = s.label ? pct(s.confidence) : "—";
  const pips = $("hud-pips");
  if (pips.childElementCount !== s.needed) pips.innerHTML = "<i></i>".repeat(Math.min(s.needed, 30));
  pips.dataset.cls = s.streak_label || "";
  [...pips.children].forEach((p, i) => p.classList.toggle("on", i < s.streak));
  $("hud-streak").textContent = `${s.streak}/${s.needed}`;

  // ---- status
  const st = $("state");
  st.dataset.state = s.state;
  setIcon($("state-icon"), STATE_ICON[s.state] || "circle");
  $("state-word").textContent = STATE_WORD[s.state] || s.state;
  const desc = describe(s);
  // role=status hanya diumumkan saat state berubah, bukan tiap persen keyakinan
  if (s.state !== lastState || !$("state-desc").textContent) {
    $("state-desc").textContent = desc;
    lastState = s.state;
  } else if ($("state-desc").textContent !== desc) {
    $("state-desc").textContent = desc;
  }

  // ---- tutup
  const lid = $("lid");
  lid.dataset.open = String(s.lid_open);
  setIcon($("lid-icon"), s.lid_open ? "lid-open" : "lid-closed");
  $("lid-word").textContent = s.lid_open ? "Terbuka" : "Tertutup";
  const meter = $("lid-meter");
  if (s.countdown != null) {
    meter.classList.remove("idle");
    meter.dataset.kind = "buka";
    $("lid-meter-fill").style.transform = `scaleX(${Math.max(0, s.countdown / s.lama_buka_s)})`;
    $("lid-time").textContent = secs(s.countdown);
    $("lid-note").textContent = `Menutup sendiri setelah ${num1(s.lama_buka_s)} s.`;
  } else if (s.cooldown != null) {
    meter.classList.remove("idle");
    meter.dataset.kind = "jeda";
    const span = Math.max(0.1, s.lama_jeda_s - s.lama_buka_s);
    $("lid-meter-fill").style.transform = `scaleX(${Math.min(1, s.cooldown / span)})`;
    $("lid-time").textContent = secs(s.cooldown);
    $("lid-note").textContent = "Jeda sebelum deteksi berikutnya.";
  } else {
    meter.classList.add("idle");
    $("lid-time").textContent = "";
    $("lid-note").textContent = s.held_open ? "Dibuka manual. Tekan Tutup untuk menutup." : "";
  }

  // ---- keyakinan
  renderConf($("conf"), s.probs, s.label, s.ambang_keyakinan);
  $("conf-thr").textContent = pct0(s.ambang_keyakinan);

  // ---- penghitung
  $("c-non").textContent = s.counters.non_organik;
  $("c-org").textContent = s.counters.organik_ditolak;
  $("c-open").textContent = s.counters.pembukaan;

  // ---- mode
  document.querySelectorAll(".seg__btn").forEach((b) => {
    if (!b.dataset.pending) b.setAttribute("aria-checked", String(b.dataset.mode === s.mode));
  });
  $("f-motion-live").textContent = num1(s.motion);
}

export function renderConf(root, probs, lead, thr) {
  root.querySelectorAll(".conf__row").forEach((row) => {
    if (row.dataset.cls === "kosong") row.hidden = !(probs && "kosong" in probs);
    const p = probs?.[row.dataset.cls];
    row.querySelector(".conf__val").textContent = p == null ? "—" : pct(p);
    row.querySelector(".conf__fill").style.transform = `scaleX(${p ?? 0})`;
    row.querySelector(".conf__thr").style.left = `${thr * 100}%`;
    row.classList.toggle("lead", p != null && row.dataset.cls === lead && (row.dataset.cls === "kosong" || p >= thr));
  });
}

export function flash(kind) {
  const cam = $("cam");
  const cls = kind === "organik" ? "flash-amber" : "flash-accent";
  cam.classList.remove("flash-amber", "flash-accent");
  void cam.offsetWidth; // mulai ulang animasi
  cam.classList.add(cls);
}
