// Страница Face Engine в боковом меню Home Assistant: люди, камеры (зона анализа мышкой), настройки.
// Обычный веб-компонент без сборки. С интеграцией общается через websocket Home Assistant (face_engine/…).

const TEXTS = {
  ru: {
    people: "Люди", cameras: "Камеры", settings: "Настройки",
    all: "Все", known: "Знакомые", strangers: "Незнакомцы", search: "Поиск по имени",
    add: "Добавить человека", mergeDup: "Склеить дубли", deleteStrangers: "Удалить всех незнакомцев",
    stranger: "незнакомец", angles: "ракурсов", seen: "видели", never: "ещё не видели", noPhoto: "нет фото",
    empty: "В базе пока никого нет. Добавьте человека или включите «Запоминать незнакомцев».",
    nothingFound: "Никого не найдено",
    offline: "Нет связи с дополнением Face Engine", notLoaded: "Интеграция Face Engine не загружена",
    rename: "Переименовать", save: "Сохранить", cancel: "Отмена", close: "Закрыть", delete: "Удалить",
    newName: "Новое имя", sameAs: "Это тот же человек, что и…", merge: "Объединить",
    mergeHint: "Все фото и векторы перейдут к выбранному человеку, эта запись удалится.",
    confirmDelete: (n) => `Удалить «${n}» вместе со всеми фото? Это нельзя отменить.`,
    confirmMerge: (a, b) => `Объединить «${a}» с «${b}»? «${a}» исчезнет, его фото перейдут к «${b}».`,
    confirmDeleteStrangers: (n) => `Удалить всех незнакомцев (${n})? Знакомые люди не затрагиваются.`,
    renamed: (n) => `Теперь это «${n}»`, deleted: (n) => `«${n}» удалён`, mergedInto: (n) => `Объединено с «${n}»`,
    mergedDup: (list) => list.length ? `Склеено: ${list.map((m) => `${m.from} → ${m.to}`).join(", ")}` : "Дублей не найдено",
    deletedStrangers: (n) => `Удалено незнакомцев: ${n}`,
    addTitle: "Добавить человека", name: "Имя", fromPhotos: "С фото", fromCamera: "С камеры",
    photos: "Фото (до 10): лицо крупно, разные ракурсы", camera: "Камера", seconds: "Сколько секунд снимать",
    cameraHint: "Человек стоит перед камерой и медленно поворачивает голову.",
    adding: "Добавляю…", capturing: (s) => `Снимаю ${s} с…`,
    added: (r) => `Сохранено: «${r.person.name}», фото: ${r.added}` + (r.merged_from ? ` (объединён с ${r.merged_from})` : "") +
      (r.skipped && r.skipped.length ? `. Пропущено: ${r.skipped.join("; ")}` : ""),
    needName: "Введите имя", needPhotos: "Выберите хотя бы одно фото",
    online: "на связи", noSignal: "нет сигнала", cam: "камера", analysis: "анализ", fps: "к/с",
    night: "ночь (ИК)", day: "день", idle: "ожидание движения", inView: "в кадре", nobody: "никого",
    zone: "Зона анализа", wholeFrame: "весь кадр", editZone: "Изменить зону", resetZone: "Весь кадр",
    zoneHint: "Нарисуйте мышкой (или пальцем) прямоугольник: лица будут искаться только в нём.",
    zoneSaved: "Зона сохранена", zoneReset: "Анализируется весь кадр", noCameras: "Камер пока нет: добавьте правило на странице интеграции.",
    rememberStrangers: "Запоминать незнакомцев",
    rememberHint: "Новые лица сохраняются как unknown_N. Выключите, когда нужный человек найден, — база не будет разрастаться.",
    motionOnly: "Анализировать только при движении",
    motionHint: "Пока в кадре ничего не меняется, нейросети не запускаются — приставка почти не нагружена.",
    addon: "Дополнение", version: "версия", device: "устройство", db: "В базе",
    error: "Ошибка",
  },
  en: {
    people: "People", cameras: "Cameras", settings: "Settings",
    all: "All", known: "Known", strangers: "Strangers", search: "Search by name",
    add: "Add person", mergeDup: "Merge duplicates", deleteStrangers: "Delete all strangers",
    stranger: "stranger", angles: "angles", seen: "seen", never: "not seen yet", noPhoto: "no photo",
    empty: "Nobody in the database yet. Add a person or turn on “Remember strangers”.",
    nothingFound: "Nobody found",
    offline: "No connection to the Face Engine add-on", notLoaded: "Face Engine integration is not loaded",
    rename: "Rename", save: "Save", cancel: "Cancel", close: "Close", delete: "Delete",
    newName: "New name", sameAs: "This is the same person as…", merge: "Merge",
    mergeHint: "All photos and vectors move to the chosen person; this record is removed.",
    confirmDelete: (n) => `Delete “${n}” with all photos? This cannot be undone.`,
    confirmMerge: (a, b) => `Merge “${a}” into “${b}”? “${a}” disappears, its photos move to “${b}”.`,
    confirmDeleteStrangers: (n) => `Delete all strangers (${n})? Known people are kept.`,
    renamed: (n) => `Now “${n}”`, deleted: (n) => `“${n}” deleted`, mergedInto: (n) => `Merged into “${n}”`,
    mergedDup: (list) => list.length ? `Merged: ${list.map((m) => `${m.from} → ${m.to}`).join(", ")}` : "No duplicates found",
    deletedStrangers: (n) => `Strangers deleted: ${n}`,
    addTitle: "Add person", name: "Name", fromPhotos: "From photos", fromCamera: "From camera",
    photos: "Photos (up to 10): large face, different angles", camera: "Camera", seconds: "Seconds to capture",
    cameraHint: "The person stands in front of the camera and slowly turns their head.",
    adding: "Adding…", capturing: (s) => `Capturing for ${s} s…`,
    added: (r) => `Saved “${r.person.name}”, photos: ${r.added}` + (r.merged_from ? ` (merged with ${r.merged_from})` : "") +
      (r.skipped && r.skipped.length ? `. Skipped: ${r.skipped.join("; ")}` : ""),
    needName: "Enter a name", needPhotos: "Choose at least one photo",
    online: "online", noSignal: "no signal", cam: "camera", analysis: "analysis", fps: "fps",
    night: "night (IR)", day: "day", idle: "waiting for motion", inView: "in view", nobody: "nobody",
    zone: "Analysis zone", wholeFrame: "whole frame", editZone: "Edit zone", resetZone: "Whole frame",
    zoneHint: "Draw a rectangle with the mouse (or finger): faces are searched only inside it.",
    zoneSaved: "Zone saved", zoneReset: "The whole frame is analysed", noCameras: "No cameras yet: add a rule on the integration page.",
    rememberStrangers: "Remember strangers",
    rememberHint: "New faces are saved as unknown_N. Turn off once you found the right person so the database does not grow.",
    motionOnly: "Analyse only on motion",
    motionHint: "While nothing changes in the frame, the neural networks do not run.",
    addon: "Add-on", version: "version", device: "device", db: "In database",
    error: "Error",
  },
};

const STYLE = `
  :host { display: block; min-height: 100vh; background: var(--primary-background-color); color: var(--primary-text-color);
          font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif); }
  .toolbar { display: flex; align-items: center; gap: 8px; height: 56px; padding: 0 12px;
             background: var(--app-header-background-color, var(--primary-color)); color: var(--app-header-text-color, #fff);
             position: sticky; top: 0; z-index: 2; }
  .toolbar .title { font-size: 20px; flex: 1; }
  .toolbar select { background: transparent; color: inherit; border: 1px solid currentColor; border-radius: 6px; padding: 4px; }
  .tabs { display: flex; gap: 4px; padding: 0 12px; background: var(--app-header-background-color, var(--primary-color));
          position: sticky; top: 56px; z-index: 2; }
  .tab { background: none; border: none; color: var(--app-header-text-color, #fff); opacity: .7; padding: 10px 16px;
         font-size: 15px; cursor: pointer; border-bottom: 3px solid transparent; }
  .tab.active { opacity: 1; border-bottom-color: var(--app-header-text-color, #fff); }
  main { padding: 16px; max-width: 1400px; margin: 0 auto; box-sizing: border-box; }
  .banner { padding: 12px 16px; border-radius: 8px; background: var(--error-color, #db4437); color: #fff; margin-bottom: 16px; }
  .bar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 16px; }
  .bar .grow { flex: 1; }
  button.btn { border: 1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color);
               border-radius: 18px; padding: 7px 14px; font-size: 14px; cursor: pointer; }
  button.btn.primary { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
  button.btn.danger { color: var(--error-color, #db4437); border-color: var(--error-color, #db4437); }
  button.btn.on { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
  button.btn:disabled { opacity: .5; cursor: default; }
  input[type=text], input[type=number], select.field { background: var(--card-background-color); color: var(--primary-text-color);
               border: 1px solid var(--divider-color); border-radius: 8px; padding: 8px 10px; font-size: 14px; box-sizing: border-box; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 12px; }
  .card { background: var(--card-background-color); border-radius: 12px; overflow: hidden; cursor: pointer;
          box-shadow: var(--ha-card-box-shadow, 0 1px 3px rgba(0,0,0,.2)); border: 1px solid var(--divider-color); }
  .card:hover { border-color: var(--primary-color); }
  .photo { aspect-ratio: 1; background: #222 center / cover no-repeat; display: flex; align-items: center; justify-content: center;
           color: #888; font-size: 13px; position: relative; }
  .badge { position: absolute; top: 6px; left: 6px; background: #ff8c00; color: #000; font-size: 11px; border-radius: 10px; padding: 1px 7px; }
  .inview { position: absolute; top: 6px; right: 6px; background: #43a047; color: #fff; font-size: 11px; border-radius: 10px; padding: 1px 7px; }
  .meta { padding: 8px 10px; }
  .meta .name { font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .meta .sub { font-size: 12px; color: var(--secondary-text-color); margin-top: 2px; }
  .muted { color: var(--secondary-text-color); }
  .cams { display: grid; grid-template-columns: repeat(auto-fill, minmax(420px, 1fr)); gap: 16px; }
  .cam { background: var(--card-background-color); border-radius: 12px; overflow: hidden; border: 1px solid var(--divider-color); }
  .cam h3 { margin: 0; padding: 12px 14px 4px; font-size: 16px; font-weight: 500; }
  .cam .status { padding: 0 14px 10px; font-size: 13px; color: var(--secondary-text-color); }
  .video { position: relative; background: #000; line-height: 0; user-select: none; touch-action: none; overflow: hidden; }
  .video img { width: 100%; display: block; }
  .video .draw { position: absolute; inset: 0; cursor: crosshair; display: none; }
  .video.editing .draw { display: block; }
  .rect { position: absolute; border: 2px solid #ffd400; box-shadow: 0 0 0 9999px rgba(0,0,0,.45); }
  .cam .actions { display: flex; flex-wrap: wrap; gap: 8px; padding: 10px 14px 14px; align-items: center; }
  .settings { display: grid; gap: 12px; max-width: 760px; }
  .row { background: var(--card-background-color); border: 1px solid var(--divider-color); border-radius: 12px; padding: 14px 16px;
         display: flex; gap: 16px; align-items: center; }
  .row .text { flex: 1; }
  .row .hint { font-size: 13px; color: var(--secondary-text-color); margin-top: 4px; }
  .switch { position: relative; width: 44px; height: 24px; flex: none; }
  .switch input { opacity: 0; width: 0; height: 0; }
  .switch span { position: absolute; inset: 0; background: var(--disabled-text-color, #888); border-radius: 12px; cursor: pointer; transition: .2s; }
  .switch span:before { content: ""; position: absolute; width: 18px; height: 18px; left: 3px; top: 3px; background: #fff; border-radius: 50%; transition: .2s; }
  .switch input:checked + span { background: var(--primary-color); }
  .switch input:checked + span:before { transform: translateX(20px); }
  .overlay { position: fixed; inset: 0; background: rgba(0,0,0,.55); z-index: 10; display: flex; align-items: center; justify-content: center; padding: 16px; }
  .dialog { background: var(--card-background-color); color: var(--primary-text-color); border-radius: 16px; width: 100%; max-width: 480px;
            max-height: 92vh; overflow: auto; padding: 20px; box-sizing: border-box; }
  .dialog h2 { margin: 0 0 12px; font-size: 20px; font-weight: 500; }
  .dialog .big { width: 100%; max-width: 260px; aspect-ratio: 1; border-radius: 12px; background: #222 center / cover no-repeat; margin: 0 auto 12px; }
  .dialog label { display: block; font-size: 13px; color: var(--secondary-text-color); margin: 12px 0 4px; }
  .dialog .line { display: flex; gap: 8px; }
  .dialog .line > input, .dialog .line > select { flex: 1; min-width: 0; }
  .dialog .footer { display: flex; justify-content: flex-end; gap: 8px; margin-top: 20px; flex-wrap: wrap; }
  .dialog hr { border: none; border-top: 1px solid var(--divider-color); margin: 16px 0; }
  .toast { position: fixed; left: 50%; bottom: 24px; transform: translateX(-50%); background: #323232; color: #fff; padding: 12px 18px;
           border-radius: 8px; z-index: 20; max-width: 90vw; font-size: 14px; }
  @media (max-width: 500px) { .cams { grid-template-columns: 1fr; } main { padding: 10px; } }
`;

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const naturalKey = (name) => String(name).toLowerCase().split(/(\d+)/).map((p, i) => (i % 2 ? Number(p) : p));
const compareNatural = (a, b) => {
  const ka = naturalKey(a), kb = naturalKey(b);
  for (let i = 0; i < Math.min(ka.length, kb.length); i++) {
    if (ka[i] < kb[i]) return -1;
    if (ka[i] > kb[i]) return 1;
  }
  return ka.length - kb.length;
};
const personOrder = (a, b) => (a.is_unknown - b.is_unknown) || compareNatural(a.name, b.name);

class FaceEnginePanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._tab = "people";
    this._filter = "all";
    this._search = "";
    this._data = null;
    this._entries = [];
    this._entryId = null;
    this._photos = new Map(); // "id:photo_ts" → objectURL
    this._editing = null;     // id камеры, у которой рисуют зону
    this._draft = null;       // [x1, y1, x2, y2] в долях
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._start();
    if (this._menu) this._menu.hass = hass;
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  get t() {
    return (this._hass && String(this._hass.language).startsWith("ru")) ? TEXTS.ru : TEXTS.en;
  }

  connectedCallback() {
    if (this._hass && !this._unsub) this._start();
  }

  disconnectedCallback() {
    this._stopVideos();
    if (this._unsub) { this._unsub.then((u) => u && u()).catch(() => {}); this._unsub = null; }
  }

  // ---------- данные ----------

  async _start() {
    this._renderShell();
    await this._load();
    this._subscribe();
  }

  _ws(type, data = {}) {
    return this._hass.callWS({ type: `face_engine/${type}`, entry_id: this._entryId || undefined, ...data });
  }

  async _load() {
    try {
      const res = await this._ws("state");
      this._entries = res.entries;
      this._data = res.hub;
      if (res.hub) this._entryId = res.hub.entry_id;
    } catch (e) {
      this._data = null;
    }
    this._render();
  }

  _subscribe() {
    if (this._unsub || !this._entryId) return;
    this._unsub = this._hass.connection.subscribeMessage(() => this._scheduleLoad(),
      { type: "face_engine/subscribe", entry_id: this._entryId }).catch(() => null);
  }

  _scheduleLoad() {
    // Кто в кадре меняется часто — перечитываем не чаще раза в 1,5 с.
    if (this._loadTimer) return;
    this._loadTimer = setTimeout(() => { this._loadTimer = null; this._load(); }, 1500);
  }

  async _photoUrl(p) {
    if (!p.photo_ts) return null;
    const key = `${p.id}:${p.photo_ts}`;
    if (this._photos.has(key)) return this._photos.get(key);
    const promise = this._hass.fetchWithAuth(`/api/face_engine/${this._entryId}/photo/${p.id}`)
      .then((r) => (r.ok ? r.blob() : null))
      .then((b) => (b ? URL.createObjectURL(b) : null))
      .catch(() => null);
    this._photos.set(key, promise);
    return promise;
  }

  async _run(promise, okText) {
    try {
      const res = await promise;
      if (okText) this._toast(typeof okText === "function" ? okText(res) : okText);
      await this._load();
      return res;
    } catch (e) {
      this._toast(`${this.t.error}: ${e.message || e}`);
      return null;
    }
  }

  // ---------- каркас ----------

  _renderShell() {
    const root = this.shadowRoot;
    root.innerHTML = `<style>${STYLE}</style>
      <div class="toolbar"><span class="menu"></span><div class="title">Face Engine</div><span class="entry"></span></div>
      <div class="tabs"></div>
      <main></main>`;
    const MenuButton = customElements.get("ha-menu-button");
    if (MenuButton) {
      this._menu = document.createElement("ha-menu-button");
      this._menu.hass = this._hass;
      this._menu.narrow = this._narrow;
      root.querySelector(".menu").appendChild(this._menu);
    }
  }

  _render() {
    const t = this.t, root = this.shadowRoot;
    const tabs = root.querySelector(".tabs");
    tabs.innerHTML = ["people", "cameras", "settings"]
      .map((id) => `<button class="tab ${this._tab === id ? "active" : ""}" data-tab="${id}">${t[id]}</button>`).join("");
    tabs.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => {
      if (this._tab === b.dataset.tab) return;
      this._tab = b.dataset.tab;
      this._editing = null;
      this._stopVideos();
      root.querySelector("main").innerHTML = "";
      this._render();
    }));

    const entry = root.querySelector(".entry");
    entry.innerHTML = this._entries.length > 1
      ? `<select>${this._entries.map((e) => `<option value="${e.entry_id}" ${e.entry_id === this._entryId ? "selected" : ""}>${esc(e.title)}</option>`).join("")}</select>`
      : "";
    const sel = entry.querySelector("select");
    if (sel) sel.addEventListener("change", () => {
      this._entryId = sel.value;
      if (this._unsub) { this._unsub.then((u) => u && u()); this._unsub = null; }
      this._stopVideos();
      root.querySelector("main").innerHTML = "";
      this._load().then(() => this._subscribe());
    });

    const main = root.querySelector("main");
    if (!this._data) { main.innerHTML = `<div class="banner">${t.notLoaded}</div>`; return; }
    if (this._tab === "people") this._renderPeople(main);
    else if (this._tab === "cameras") this._renderCameras(main);
    else this._renderSettings(main);
  }

  _banner() {
    return this._data.connected ? "" : `<div class="banner">${this.t.offline}</div>`;
  }

  // ---------- люди ----------

  _inView() {
    const names = new Set();
    for (const s of this._data.streams) for (const n of s.present) names.add(n);
    return names;
  }

  _renderPeople(main) {
    const t = this.t, d = this._data;
    if (!main.querySelector(".people")) {
      main.innerHTML = `<div class="banners"></div>
        <div class="bar">
          <span class="filters"></span>
          <input type="text" class="search" placeholder="${t.search}">
          <span class="grow"></span>
          <button class="btn primary add">+ ${t.add}</button>
          <button class="btn dup">${t.mergeDup}</button>
          <button class="btn danger delunk">${t.deleteStrangers}</button>
        </div>
        <div class="people"></div>`;
      const search = main.querySelector(".search");
      search.value = this._search;
      search.addEventListener("input", () => { this._search = search.value; this._renderPeople(main); });
      main.querySelector(".add").addEventListener("click", () => this._addDialog());
      main.querySelector(".dup").addEventListener("click", () => this._run(this._ws("merge_duplicates"), (r) => t.mergedDup(r.merged)));
      main.querySelector(".delunk").addEventListener("click", () => {
        const n = this._data.persons.filter((p) => p.is_unknown).length;
        if (n && confirm(t.confirmDeleteStrangers(n))) this._run(this._ws("delete_unknowns"), (r) => t.deletedStrangers(r.deleted));
      });
    }
    main.querySelector(".banners").innerHTML = this._banner();
    const persons = [...d.persons].sort(personOrder);
    const counts = { all: persons.length, known: persons.filter((p) => !p.is_unknown).length };
    counts.strangers = counts.all - counts.known;
    const filters = main.querySelector(".filters");
    filters.innerHTML = ["all", "known", "strangers"]
      .map((f) => `<button class="btn ${this._filter === f ? "on" : ""}" data-f="${f}">${t[f]} ${counts[f]}</button>`).join(" ");
    filters.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => { this._filter = b.dataset.f; this._renderPeople(main); }));
    main.querySelector(".delunk").disabled = !counts.strangers;

    const q = this._search.trim().toLowerCase();
    const shown = persons.filter((p) => (this._filter === "all" || (this._filter === "known") === !p.is_unknown)
      && (!q || p.name.toLowerCase().includes(q)));
    const grid = main.querySelector(".people");
    const key = JSON.stringify(shown.map((p) => [p.id, p.name, p.photo_ts, p.embeddings, p.last_seen])) + [...this._inView()].join();
    if (grid.dataset.key === key) return; // ничего не поменялось — не перерисовываем, чтобы фото не мигали
    grid.dataset.key = key;
    if (!shown.length) { grid.className = "people muted"; grid.textContent = persons.length ? t.nothingFound : t.empty; return; }
    grid.className = "people grid";
    const inView = this._inView();
    grid.innerHTML = shown.map((p) => `
      <div class="card" data-id="${p.id}">
        <div class="photo" data-photo="${p.id}">${p.photo_ts ? "" : t.noPhoto}
          ${p.is_unknown ? `<span class="badge">${t.stranger}</span>` : ""}
          ${inView.has(p.name) ? `<span class="inview">${t.inView}</span>` : ""}</div>
        <div class="meta"><div class="name" title="${esc(p.name)}">${esc(p.name)}</div>
          <div class="sub">${p.embeddings} ${t.angles} · ${this._ago(p.last_seen)}</div></div>
      </div>`).join("");
    grid.querySelectorAll(".card").forEach((c) => c.addEventListener("click", () => {
      const p = this._data.persons.find((x) => x.id === Number(c.dataset.id));
      if (p) this._personDialog(p);
    }));
    for (const p of shown) {
      this._photoUrl(p).then((url) => {
        const el = grid.querySelector(`[data-photo="${p.id}"]`);
        if (url && el) el.style.backgroundImage = `url(${url})`;
      });
    }
  }

  _ago(ts) {
    if (!ts) return this.t.never;
    const sec = Math.round(ts - Date.now() / 1000);
    const rtf = new Intl.RelativeTimeFormat(this._hass.language || "ru", { numeric: "auto" });
    const abs = Math.abs(sec);
    if (abs < 60) return rtf.format(sec, "second");
    if (abs < 3600) return rtf.format(Math.round(sec / 60), "minute");
    if (abs < 86400) return rtf.format(Math.round(sec / 3600), "hour");
    return rtf.format(Math.round(sec / 86400), "day");
  }

  _dialog(html) {
    const overlay = document.createElement("div");
    overlay.className = "overlay";
    overlay.innerHTML = `<div class="dialog">${html}</div>`;
    overlay.addEventListener("click", (e) => { if (e.target === overlay) overlay.remove(); });
    this.shadowRoot.appendChild(overlay);
    return overlay;
  }

  _personDialog(p) {
    const t = this.t;
    const others = this._data.persons.filter((x) => x.id !== p.id).sort(personOrder);
    const dlg = this._dialog(`
      <h2>${esc(p.name)}${p.is_unknown ? ` <span class="muted">(${t.stranger})</span>` : ""}</h2>
      <div class="big"></div>
      <div class="muted">${p.embeddings} ${t.angles} · ${t.seen} ${this._ago(p.last_seen)}</div>
      <label>${t.newName}</label>
      <div class="line"><input type="text" class="name" value="${esc(p.is_unknown ? "" : p.name)}" placeholder="${esc(p.name)}">
        <button class="btn primary rename">${t.save}</button></div>
      ${others.length ? `<label>${t.sameAs}</label>
      <div class="line"><select class="field into">${others.map((o) => `<option value="${o.id}">${esc(o.name)}${o.is_unknown ? ` (${t.stranger})` : ""}</option>`).join("")}</select>
        <button class="btn merge">${t.merge}</button></div>
      <div class="muted" style="font-size:12px;margin-top:4px">${t.mergeHint}</div>` : ""}
      <div class="footer"><button class="btn danger del">${t.delete}</button><span style="flex:1"></span><button class="btn close">${t.close}</button></div>`);
    this._photoUrl(p).then((url) => { if (url) dlg.querySelector(".big").style.backgroundImage = `url(${url})`; });
    const name = dlg.querySelector(".name");
    const rename = async () => {
      const value = name.value.trim();
      if (!value) { name.focus(); return; }
      const res = await this._run(this._ws("rename", { person_id: p.id, name: value }), (r) => t.renamed(r.name));
      if (res) dlg.remove();
    };
    dlg.querySelector(".rename").addEventListener("click", rename);
    name.addEventListener("keydown", (e) => { if (e.key === "Enter") rename(); });
    const merge = dlg.querySelector(".merge");
    if (merge) merge.addEventListener("click", async () => {
      const into = others.find((o) => o.id === Number(dlg.querySelector(".into").value));
      if (!into || !confirm(t.confirmMerge(p.name, into.name))) return;
      const res = await this._run(this._ws("merge", { person_id: p.id, into_id: into.id }), () => t.mergedInto(into.name));
      if (res) dlg.remove();
    });
    dlg.querySelector(".del").addEventListener("click", async () => {
      if (!confirm(t.confirmDelete(p.name))) return;
      const res = await this._run(this._ws("delete", { person_id: p.id }), () => t.deleted(p.name));
      if (res) dlg.remove();
    });
    dlg.querySelector(".close").addEventListener("click", () => dlg.remove());
    if (!p.is_unknown) name.select(); else name.focus();
  }

  _addDialog() {
    const t = this.t;
    const cameras = Object.keys(this._hass.states).filter((id) => id.startsWith("camera.") && !id.endsWith("_annotated"))
      .sort().map((id) => [id, this._hass.states[id].attributes.friendly_name || id]);
    const dlg = this._dialog(`
      <h2>${t.addTitle}</h2>
      <label>${t.name}</label><input type="text" class="name" style="width:100%">
      <div class="bar" style="margin:16px 0 0">
        <button class="btn on mode" data-m="photos">${t.fromPhotos}</button>
        <button class="btn mode" data-m="camera">${t.fromCamera}</button></div>
      <div class="m-photos"><label>${t.photos}</label><input type="file" class="files" accept="image/*" multiple></div>
      <div class="m-camera" style="display:none">
        <label>${t.camera}</label><select class="field cam" style="width:100%">${cameras.map(([id, n]) => `<option value="${id}">${esc(n)}</option>`).join("")}</select>
        <label>${t.seconds}</label><input type="number" class="secs" min="3" max="30" value="8" style="width:100px">
        <div class="muted" style="font-size:13px;margin-top:8px">${t.cameraHint}</div></div>
      <div class="status muted" style="margin-top:12px"></div>
      <div class="footer"><button class="btn cancel">${t.cancel}</button><button class="btn primary go">${t.add}</button></div>`);
    let mode = "photos";
    dlg.querySelectorAll(".mode").forEach((b) => b.addEventListener("click", () => {
      mode = b.dataset.m;
      dlg.querySelectorAll(".mode").forEach((x) => x.classList.toggle("on", x === b));
      dlg.querySelector(".m-photos").style.display = mode === "photos" ? "" : "none";
      dlg.querySelector(".m-camera").style.display = mode === "camera" ? "" : "none";
    }));
    dlg.querySelector(".cancel").addEventListener("click", () => dlg.remove());
    const status = dlg.querySelector(".status"), go = dlg.querySelector(".go");
    go.addEventListener("click", async () => {
      const name = dlg.querySelector(".name").value.trim();
      if (!name) { status.textContent = t.needName; return; }
      go.disabled = true;
      try {
        let res;
        if (mode === "photos") {
          const files = [...dlg.querySelector(".files").files].slice(0, 10);
          if (!files.length) { status.textContent = t.needPhotos; go.disabled = false; return; }
          status.textContent = t.adding;
          const images = await Promise.all(files.map((f) => this._shrink(f)));
          res = await this._ws("add_photos", { name, images });
        } else {
          const secs = Math.min(30, Math.max(3, Number(dlg.querySelector(".secs").value) || 8));
          status.textContent = t.capturing(secs);
          res = await this._ws("add_from_camera", { name, camera: dlg.querySelector(".cam").value, seconds: secs });
        }
        this._toast(t.added(res));
        dlg.remove();
        this._load();
      } catch (e) {
        status.textContent = `${t.error}: ${e.message || e}`;
        go.disabled = false;
      }
    });
    dlg.querySelector(".name").focus();
  }

  // Фото с телефона бывают по 5–10 МБ: уменьшаем до 1600 px, чтобы быстро передать по websocket.
  _shrink(file) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => {
        const scale = Math.min(1, 1600 / Math.max(img.width, img.height));
        const canvas = document.createElement("canvas");
        canvas.width = Math.round(img.width * scale);
        canvas.height = Math.round(img.height * scale);
        canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
        URL.revokeObjectURL(img.src);
        resolve(canvas.toDataURL("image/jpeg", 0.92));
      };
      img.onerror = () => reject(new Error(file.name));
      img.src = URL.createObjectURL(file);
    });
  }

  // ---------- камеры ----------

  _renderCameras(main) {
    const t = this.t, streams = this._data.streams;
    if (!streams.length) { main.innerHTML = `${this._banner()}<div class="muted">${t.noCameras}</div>`; return; }
    const ids = streams.map((s) => s.id).join();
    if (main.dataset.cams !== ids || !main.querySelector(".cams")) {
      main.dataset.cams = ids;
      main.innerHTML = `<div class="banners"></div><div class="cams">${streams.map((s) => `
        <div class="cam" data-id="${s.id}">
          <h3>${esc(s.label)}</h3>
          <div class="status"></div>
          <div class="video"><img alt=""><div class="draw"><div class="rect"></div></div></div>
          <div class="actions"></div>
        </div>`).join("")}</div>`;
      main.querySelectorAll(".cam").forEach((el) => this._setupDraw(el));
    }
    main.querySelector(".banners").innerHTML = this._banner();
    for (const s of streams) {
      const el = main.querySelector(`.cam[data-id="${s.id}"]`);
      el.querySelector(".status").textContent = this._camStatus(s);
      this._startVideo(el, s);
      this._renderCamActions(el, s);
    }
  }

  _camStatus(s) {
    const t = this.t;
    if (!s.connected) return t.noSignal;
    const parts = [
      `${t.cam} ${s.camera_fps ?? 0} ${t.fps}`,
      s.analyzing ? `${t.analysis} ${s.analysis_fps ?? 0} ${t.fps}` : t.idle,
      s.night ? t.night : t.day,
      `${t.inView}: ${s.present.length ? s.present.join(", ") : t.nobody}`,
    ];
    return parts.join(" · ");
  }

  _zoneText(z) {
    if (!z) return this.t.wholeFrame;
    const p = (v) => Math.round(v * 100);
    return `${p(z[0])}–${p(z[2])} % × ${p(z[1])}–${p(z[3])} %`;
  }

  _startVideo(el, s) {
    const img = el.querySelector("img");
    const state = s.entity_id && this._hass.states[s.entity_id];
    if (!state) return;
    // Видео уже идёт и камера та же — не переподключаемся (access_token Home Assistant меняет каждые 5 минут).
    if (img.dataset.entity === s.entity_id && img.getAttribute("src")) return;
    img.dataset.entity = s.entity_id;
    img.src = `/api/camera_proxy_stream/${s.entity_id}?token=${state.attributes.access_token}`;
    img.onerror = () => { img.removeAttribute("src"); setTimeout(() => this._tab === "cameras" && this._startVideo(el, s), 5000); };
  }

  _stopVideos() {
    // MJPEG заставляет дополнение рисовать разметку на каждом кадре — когда страницу не смотрят, отключаем.
    this.shadowRoot.querySelectorAll(".video img").forEach((img) => { img.removeAttribute("src"); delete img.dataset.entity; });
  }

  _renderCamActions(el, s) {
    const t = this.t, editing = this._editing === s.id;
    const box = el.querySelector(".actions");
    const key = `${editing}|${JSON.stringify(s.zone)}|${JSON.stringify(this._draft)}`;
    if (box.dataset.key === key) return;
    box.dataset.key = key;
    el.querySelector(".video").classList.toggle("editing", editing);
    if (editing) {
      box.innerHTML = `<span class="muted" style="flex-basis:100%;font-size:13px">${t.zoneHint}</span>
        <b>${this._zoneText(this._draft)}</b><span style="flex:1"></span>
        <button class="btn cancel">${t.cancel}</button><button class="btn reset">${t.resetZone}</button>
        <button class="btn primary save" ${this._draft ? "" : "disabled"}>${t.save}</button>`;
      box.querySelector(".cancel").addEventListener("click", () => { this._editing = null; this._draft = null; this._render(); });
      box.querySelector(".reset").addEventListener("click", () => this._saveZone(s, null));
      box.querySelector(".save").addEventListener("click", () => this._saveZone(s, this._draft));
      this._drawRect(el, this._draft);
    } else {
      box.innerHTML = `<span>${t.zone}: <b>${this._zoneText(s.zone)}</b></span><span style="flex:1"></span>
        <button class="btn edit">${t.editZone}</button>`;
      box.querySelector(".edit").addEventListener("click", () => {
        this._editing = s.id;
        this._draft = s.zone ? [...s.zone] : null;
        this._render();
      });
    }
  }

  async _saveZone(s, zone) {
    const t = this.t;
    const res = await this._run(this._ws("set_zone", { stream_id: s.id, zone }), zone ? t.zoneSaved : t.zoneReset);
    if (res) { this._editing = null; this._draft = null; this._render(); }
  }

  _drawRect(el, z) {
    const rect = el.querySelector(".rect");
    if (!z) { rect.style.display = "none"; return; }
    Object.assign(rect.style, {
      display: "block", left: `${z[0] * 100}%`, top: `${z[1] * 100}%`,
      width: `${(z[2] - z[0]) * 100}%`, height: `${(z[3] - z[1]) * 100}%`,
    });
  }

  _setupDraw(el) {
    const area = el.querySelector(".draw");
    let start = null;
    const pos = (e) => {
      const r = area.getBoundingClientRect();
      const clamp = (v) => Math.min(1, Math.max(0, v));
      return [clamp((e.clientX - r.left) / r.width), clamp((e.clientY - r.top) / r.height)];
    };
    const round = (v) => Math.round(v * 100) / 100;
    area.addEventListener("pointerdown", (e) => {
      start = pos(e);
      area.setPointerCapture(e.pointerId);
      e.preventDefault();
    });
    area.addEventListener("pointermove", (e) => {
      if (!start) return;
      const [x, y] = pos(e);
      this._draft = [round(Math.min(start[0], x)), round(Math.min(start[1], y)), round(Math.max(start[0], x)), round(Math.max(start[1], y))];
      this._drawRect(el, this._draft);
    });
    area.addEventListener("pointerup", () => {
      start = null;
      const z = this._draft;
      if (z && (z[2] - z[0] < 0.05 || z[3] - z[1] < 0.05)) this._draft = null; // случайный клик, а не прямоугольник
      const s = this._data.streams.find((x) => x.id === el.dataset.id);
      if (s) this._renderCamActions(el, s);
    });
  }

  // ---------- настройки ----------

  _renderSettings(main) {
    const t = this.t, d = this._data, st = d.settings || {};
    const known = d.persons.filter((p) => !p.is_unknown).length;
    main.innerHTML = `${this._banner()}<div class="settings">
      ${this._switchRow("remember_unknowns", t.rememberStrangers, t.rememberHint, st.remember_unknowns)}
      ${this._switchRow("motion_only", t.motionOnly, t.motionHint, st.motion_only)}
      <div class="row"><div class="text"><b>${t.addon}</b>
        <div class="hint">${t.version} ${esc(d.version || "?")} · ${t.device} ${esc(d.device || "?")} ·
          ${t.db}: ${known} ${t.known.toLowerCase()}, ${d.persons.length - known} ${t.strangers.toLowerCase()}</div></div></div>
    </div>`;
    main.querySelectorAll(".switch input").forEach((input) => input.addEventListener("change", () => {
      input.disabled = true;
      this._run(this._ws("settings", { [input.dataset.key]: input.checked })).finally(() => { input.disabled = false; });
    }));
  }

  _switchRow(key, title, hint, on) {
    return `<div class="row"><div class="text"><b>${title}</b><div class="hint">${hint}</div></div>
      <label class="switch"><input type="checkbox" data-key="${key}" ${on ? "checked" : ""}><span></span></label></div>`;
  }

  _toast(text) {
    const old = this.shadowRoot.querySelector(".toast");
    if (old) old.remove();
    const el = document.createElement("div");
    el.className = "toast";
    el.textContent = text;
    this.shadowRoot.appendChild(el);
    setTimeout(() => el.remove(), 5000);
  }
}

customElements.define("face-engine-panel", FaceEnginePanel);
