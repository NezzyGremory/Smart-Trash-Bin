// Titik masuk: WebSocket, routing tab, mode presentasi.
import { mountIcons } from "./icons.js";
import { renderState, flash } from "./monitor.js";
import { setHistory, addHistory, initControls, initSettings } from "./panels.js";
import { initModelView } from "./model.js";
import { initDataView, stopDataView } from "./data.js";

const $ = (id) => document.getElementById(id);
let state = null;

// ---------------------------------------------------------------- websocket

function startVideo() {
  $("video").src = `/video?t=${Date.now()}`;
}

function connect(delay = 500) {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  let opened = false;
  ws.onopen = () => {
    opened = true;
    $("conn").hidden = true;
    startVideo();
  };
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "state") {
      state = msg;
      renderState(msg);
    } else if (msg.type === "history") {
      setHistory(msg.items);
    } else if (msg.type === "event") {
      addHistory(msg);
      if (msg.hasil === "non_organik" || msg.hasil === "organik") flash(msg.hasil);
    }
  };
  ws.onclose = () => {
    $("conn").hidden = false;
    const next = opened ? 500 : Math.min(delay * 2, 5000);
    setTimeout(() => connect(next), next);
  };
}

// ------------------------------------------------------------------ routing

function route() {
  const name = ["#model", "#data"].includes(location.hash) ? location.hash.slice(1) : "monitor";
  document.querySelectorAll("[data-view]").forEach((v) => (v.hidden = v.dataset.view !== name));
  document.querySelectorAll(".tabs__link").forEach((a) => {
    if (a.dataset.route === name) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  if (name === "model" || name === "data") {
    if (document.body.classList.contains("present")) setPresent(false);
  }
  if (name === "model") initModelView();
  if (name === "data") initDataView();
  else stopDataView();
}

// -------------------------------------------------------------- presentasi

function setPresent(on) {
  document.body.classList.toggle("present", on);
  $("btn-present").setAttribute("aria-pressed", String(on));
  if (on) {
    if (location.hash === "#model" || location.hash === "#data") location.hash = "#monitor";
    document.documentElement.requestFullscreen?.().catch(() => {});
  } else if (document.fullscreenElement) {
    document.exitFullscreen().catch(() => {});
  }
}

$("btn-present").addEventListener("click", () => setPresent(!document.body.classList.contains("present")));
document.addEventListener("fullscreenchange", () => {
  if (!document.fullscreenElement && document.body.classList.contains("present")) setPresent(false);
});
document.addEventListener("keydown", (e) => {
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName);
  if (!typing && !e.ctrlKey && !e.metaKey && !e.altKey && (e.key === "p" || e.key === "P")) {
    setPresent(!document.body.classList.contains("present"));
  }
});

// -------------------------------------------------------------------- mulai

mountIcons();
window.addEventListener("hashchange", route);
route();
initControls(() => state);
initSettings().catch(() => {
  $("set-msg").textContent = "Gagal memuat pengaturan dari server.";
});
connect();
