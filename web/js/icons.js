// Ikon garis 16px, satu gaya (stroke 1.6). Dipasang ke elemen [data-icon].
const P = {
  camera: '<path d="M2.5 5.5h2.6l1.2-1.8h3.4l1.2 1.8h2.6v7h-11z"/><circle cx="8" cy="9" r="2.2"/>',
  "camera-off": '<path d="M2.5 5.5h2.6l1.2-1.8h3.4l1.2 1.8h2.6v7h-11z"/><path d="M2 2l12 12"/>',
  chip: '<rect x="4" y="4" width="8" height="8" rx=".5"/><path d="M6.5 2v2M9.5 2v2M6.5 12v2M9.5 12v2M2 6.5h2M2 9.5h2M12 6.5h2M12 9.5h2"/>',
  plug: '<path d="M6 2v3M10 2v3M4.5 5h7v2.5a3.5 3.5 0 0 1-7 0zM8 11v3"/>',
  expand: '<path d="M2.5 6V2.5H6M10 2.5h3.5V6M13.5 10v3.5H10M6 13.5H2.5V10"/>',
  alert: '<path d="M8 2.2l6.2 11H1.8z"/><path d="M8 6.5v3M8 11.4v.1"/>',
  download: '<path d="M8 2.5v8M4.8 7.5L8 10.7l3.2-3.2M2.5 13.5h11"/>',
  upload: '<path d="M8 10.5v-8M4.8 5.5L8 2.3l3.2 3.2M2.5 13.5h11"/>',
  refresh: '<path d="M13 3.5v3h-3"/><path d="M12.6 6.5A5 5 0 1 0 13 9"/>',
  "lid-closed": '<path d="M2 6.5h12"/><path d="M3.5 6.5l1 7h7l1-7"/><path d="M6.5 4.5h3"/>',
  "lid-open": '<path d="M2.5 7.5L11 2.5"/><path d="M3.5 8.5l1 5h7l1-5"/><path d="M8.5 3.9l1.3-.8"/>',
  circle: '<circle cx="8" cy="8" r="5"/>',
  scan: '<path d="M2.5 5.5v-3h3M10.5 2.5h3v3M13.5 10.5v3h-3M5.5 13.5h-3v-3"/><path d="M5 8h6"/>',
  check: '<circle cx="8" cy="8" r="5.8"/><path d="M5.4 8.2l1.8 1.8 3.5-3.6"/>',
  block: '<circle cx="8" cy="8" r="5.8"/><path d="M4 12L12 4"/>',
  question: '<circle cx="8" cy="8" r="5.8"/><path d="M6.3 6.4a1.8 1.8 0 1 1 2.4 1.7c-.5.2-.7.6-.7 1.1M8 11.2v.1"/>',
  hourglass: '<path d="M4.5 2.5h7M4.5 13.5h7M5.5 2.5c0 3 5 3.5 5 5.5s-5 2.5-5 5.5M10.5 2.5c0 3-5 3.5-5 5.5s5 2.5 5 5.5"/>',
};

export function icon(name) {
  return `<svg class="ico" viewBox="0 0 16 16" aria-hidden="true" focusable="false">${P[name] || ""}</svg>`;
}

export function mountIcons(root = document) {
  root.querySelectorAll("[data-icon]").forEach((el) => {
    if (el.dataset.mounted === el.dataset.icon) return;
    el.innerHTML = icon(el.dataset.icon);
    el.dataset.mounted = el.dataset.icon;
  });
}

export function setIcon(el, name) {
  if (el.dataset.icon === name && el.dataset.mounted === name) return;
  el.dataset.icon = name;
  el.innerHTML = icon(name);
  el.dataset.mounted = name;
}
