// Страница Face Engine в боковом меню Home Assistant: люди, камеры (зона анализа мышкой), настройки.
// Обычный веб-компонент без сборки. С интеграцией общается через websocket Home Assistant (face_engine/…).

const TEXTS = {
  ru: {
    people: "Люди", cameras: "Камеры", settings: "Настройки", stats: "Статистика",
    today: "Сегодня", days7: "7 дней", days30: "30 дней",
    visits: "Визитов", diffPeople: "Разных людей", atNight: "Ночью", unidentified: "Не опознаны", unidentifiedOne: "Не опознан",
    perHour: "Людей по часам суток", perHourToday: "Людей по часам (сегодня)", perDay: "Людей по дням",
    whoHowMany: "Кто сколько раз", recentVisits: "Последние появления",
    colName: "Кто", colVisits: "Визитов", colLast: "Последний раз", colUsual: "Обычно", colAvg: "В среднем в кадре",
    noVisits: "За этот период никого не было.",
    statsHint: "Визит — одно появление перед камерой. Если человек отошёл меньше чем на минуту и вернулся, это тот же визит. «Не опознан» — лицо, которое так и не успели определить; если его потом узнали, оно считается визитом этого человека, а не отдельным.",
    tipHour: (h, p, v) => `${h}: людей ${p}, визитов ${v}`, tipDay: (d, p, v) => `${d}: людей ${p}, визитов ${v}`,
    sec: "с", min: "мин", hourShort: "ч", now: "сейчас",
    personStats: (n, hours, avg) => `За 30 дней: визитов ${n}` + (n ? `, обычно в ${hours}, в среднем ${avg} в кадре` : ""),
    tableView: "Показать таблицей", chartView: "Показать графиком", hour: "Час", day: "День",
    all: "Все", known: "Знакомые", strangers: "Незнакомцы", search: "Поиск по имени",
    add: "Добавить человека", mergeDup: "Склеить дубли", deleteStrangers: "Удалить всех незнакомцев",
    stranger: "незнакомец", angles: "ракурсов", seen: "видели", never: "ещё не видели", noPhoto: "нет фото",
    empty: "В базе пока никого нет. Добавьте человека или включите «Запоминать незнакомцев».",
    nothingFound: "Никого не найдено",
    offline: "Нет связи с дополнением Face Engine", notLoaded: "Интеграция Face Engine не загружена",
    rename: "Переименовать", save: "Сохранить", cancel: "Отмена", close: "Закрыть", delete: "Удалить",
    newName: "Новое имя", sameAs: "Это тот же человек, что и…", merge: "Объединить",
    mergeHint: "Все фото и векторы перейдут к выбранному человеку, эта запись удалится.",
    anglesTitle: "Ракурсы", mainPhoto: "главное фото", srcEnroll: "добавлено", srcAuto: "само", noImage: "без фото",
    anglesHint: "Удалите фото, где не этот человек или лица не разобрать: такие ракурсы мешают узнаванию и путают людей.",
    visitTitle: "Появление", visitNoPhoto: "Фото нет: визит был до обновления 1.6.9 или фото старше 30 дней.",
    visitSaveName: "Сохранить лицо в базу под именем", visitAddTo: (n) => `Добавить это фото к «${n}»`,
    visitHintPending: "Лицо так и не опознали. Впишите имя: если такой человек уже есть, фото добавится к нему, иначе появится новый человек.",
    visitHintStranger: (n) => `Это незнакомец ${n}. Имя достанется ему вместе со всеми его фото; если имя уже занято — он объединится с тем человеком.`,
    visitHintKnown: "Фото добавится к ракурсам этого человека. Можно вписать другое имя, если система ошиблась.",
    visitSaved: (n) => `Лицо сохранено: ${n}`, openPerson: "Открыть карточку", visitShot: "Лучший кадр лица за визит",
    deleteAngle: "Удалить", confirmDeleteAngle: "Удалить этот ракурс? Система перестанет сравнивать лица с ним.",
    confirmDeleteMain: "Убрать главное фото? Вместо него будет показываться фото одного из ракурсов. Узнавание не изменится.",
    angleDeleted: "Ракурс удалён", mainDeleted: "Главное фото убрано", loadingAngles: "Загружаю ракурсы…",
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
    thTitle: "Пороги распознавания",
    thHint: "Действуют сразу, без перезапуска. Под серой рамкой «определяю…» на видео написано, на кого похоже лицо и с каким сходством, — по этим числам удобно подбирать пороги.",
    th: {
      known_threshold: ["«Это он» — сходство от", "Выше — лицо засчитывается как этот человек. Меньше — узнаёт чаще, но может спутать похожих."],
      unknown_threshold: ["«Незнакомец» — сходство ниже", "Ниже — точно никто из базы. Между двумя порогами система не уверена и ждёт."],
      confirm_frames: ["Совпадений для решения", "Сколько кадров из последних 7 должны сойтись. Меньше — быстрее, но больше ошибок."],
      margin: ["Отрыв от второго похожего", "Если два знакомых почти одинаково похожи (разница меньше этого), система не выбирает ни одного — чтобы не путать похожих людей. 0 — выключено."],
      min_face_size: ["Минимальный размер лица, px", "Лица мельче не сравниваются (под рамкой «не сравнивается: мелкое»)."],
      min_blur: ["Минимальная резкость", "Размытее — не сравнивается. Ночью порог автоматически мягче в 0,6 раза."],
      max_yaw: ["Максимальный поворот головы, °", "Сильнее повёрнутые лица не сравниваются."],
    },
    thDefault: "по умолчанию", thSave: "Сохранить пороги", thReset: "Сбросить", thSaved: "Пороги сохранены", thWasReset: "Пороги сброшены",
    error: "Ошибка",
  },
  en: {
    people: "People", cameras: "Cameras", settings: "Settings", stats: "Statistics",
    today: "Today", days7: "7 days", days30: "30 days",
    visits: "Visits", diffPeople: "Different people", atNight: "At night", unidentified: "Unidentified", unidentifiedOne: "Unidentified",
    perHour: "People by hour of day", perHourToday: "People by hour (today)", perDay: "People per day",
    whoHowMany: "Who and how often", recentVisits: "Recent visits",
    colName: "Who", colVisits: "Visits", colLast: "Last seen", colUsual: "Usually", colAvg: "Average time in view",
    noVisits: "Nobody was seen in this period.",
    statsHint: "A visit is one appearance in front of the camera. Leaving for less than a minute and coming back is the same visit. “Unidentified” is a face that was never recognized; once a face is recognized, it counts as that person's visit, not a separate one.",
    tipHour: (h, p, v) => `${h}: people ${p}, visits ${v}`, tipDay: (d, p, v) => `${d}: people ${p}, visits ${v}`,
    sec: "s", min: "min", hourShort: "h", now: "now",
    personStats: (n, hours, avg) => `Last 30 days: ${n} visits` + (n ? `, usually at ${hours}, on average ${avg} in view` : ""),
    tableView: "Show as table", chartView: "Show as chart", hour: "Hour", day: "Day",
    all: "All", known: "Known", strangers: "Strangers", search: "Search by name",
    add: "Add person", mergeDup: "Merge duplicates", deleteStrangers: "Delete all strangers",
    stranger: "stranger", angles: "angles", seen: "seen", never: "not seen yet", noPhoto: "no photo",
    empty: "Nobody in the database yet. Add a person or turn on “Remember strangers”.",
    nothingFound: "Nobody found",
    offline: "No connection to the Face Engine add-on", notLoaded: "Face Engine integration is not loaded",
    rename: "Rename", save: "Save", cancel: "Cancel", close: "Close", delete: "Delete",
    newName: "New name", sameAs: "This is the same person as…", merge: "Merge",
    mergeHint: "All photos and vectors move to the chosen person; this record is removed.",
    anglesTitle: "Angles", mainPhoto: "main photo", srcEnroll: "added", srcAuto: "learned", noImage: "no photo",
    anglesHint: "Delete photos that show someone else or where the face can't be made out: such angles hurt recognition and mix people up.",
    visitTitle: "Visit", visitNoPhoto: "No photo: the visit happened before update 1.6.9, or the photo is older than 30 days.",
    visitSaveName: "Save the face under the name", visitAddTo: (n) => `Add this photo to “${n}”`,
    visitHintPending: "The face was never identified. Enter a name: if that person exists, the photo is added to them, otherwise a new person is created.",
    visitHintStranger: (n) => `This is stranger ${n}. The name goes to them together with all their photos; if the name is taken, they are merged with that person.`,
    visitHintKnown: "The photo is added to this person's angles. Enter another name if the system got it wrong.",
    visitSaved: (n) => `Face saved: ${n}`, openPerson: "Open card", visitShot: "Best face shot of the visit",
    deleteAngle: "Delete", confirmDeleteAngle: "Delete this angle? Faces will no longer be compared with it.",
    confirmDeleteMain: "Remove the main photo? A photo of one of the angles will be shown instead. Recognition is not affected.",
    angleDeleted: "Angle deleted", mainDeleted: "Main photo removed", loadingAngles: "Loading angles…",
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
    thTitle: "Recognition thresholds",
    thHint: "Applied immediately, no restart. Under a grey “identifying…” box the video shows who the face resembles and how closely — handy for tuning.",
    th: {
      known_threshold: ["“It's them” — similarity from", "Above this a face counts as that person. Lower recognises more often but may confuse look-alikes."],
      unknown_threshold: ["“Stranger” — similarity below", "Below this it's nobody in the database. Between the two the system is unsure and waits."],
      confirm_frames: ["Matches to decide", "How many of the last 7 frames must agree. Fewer is faster but less reliable."],
      margin: ["Lead over the runner-up", "If two known people are almost equally similar (closer than this), neither is chosen, so look-alikes aren't confused. 0 turns it off."],
      min_face_size: ["Minimum face size, px", "Smaller faces are not compared."],
      min_blur: ["Minimum sharpness", "Blurrier faces are not compared. At night the limit is 0.6× automatically."],
      max_yaw: ["Maximum head turn, °", "Faces turned further are not compared."],
    },
    thDefault: "default", thSave: "Save thresholds", thReset: "Reset", thSaved: "Thresholds saved", thWasReset: "Thresholds reset",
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
  .thresholds { flex-direction: column; align-items: stretch; }
  .th { display: grid; grid-template-columns: 1fr 200px 56px; gap: 4px 12px; align-items: center; padding: 10px 0; border-top: 1px solid var(--divider-color); }
  .th input[type=range] { width: 100%; accent-color: var(--primary-color); }
  .th .val { font-variant-numeric: tabular-nums; text-align: right; font-weight: 500; }
  .th .hint { grid-column: 1 / -1; margin-top: 0; }
  .th.changed .val { color: var(--primary-color); }
  @media (max-width: 560px) { .th { grid-template-columns: 1fr 56px; } .th input[type=range] { grid-column: 1 / -1; grid-row: 2; } }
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
  .angles { display: grid; grid-template-columns: repeat(auto-fill, minmax(84px, 1fr)); gap: 8px; margin-top: 6px; }
  .angle { position: relative; aspect-ratio: 1; border-radius: 10px; background: #222 center / cover no-repeat; overflow: hidden;
    display: flex; align-items: center; justify-content: center; color: #aaa; font-size: 12px; }
  .angle.main { outline: 2px solid var(--primary-color); outline-offset: -2px; }
  .angle .cap { position: absolute; left: 0; right: 0; bottom: 0; padding: 2px 4px; font-size: 11px; color: #fff;
    background: rgba(0,0,0,.55); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .angle .x { position: absolute; top: 4px; right: 4px; width: 26px; height: 26px; border-radius: 50%; border: none; cursor: pointer;
    background: rgba(0,0,0,.6); color: #fff; font-size: 16px; line-height: 26px; padding: 0; }
  .angle .x:hover, .angle .x:focus-visible { background: var(--error-color, #db4437); }
  .dialog .big { width: 100%; max-width: 260px; aspect-ratio: 1; border-radius: 12px; background: #222 center / cover no-repeat; margin: 0 auto 12px; }
  .dialog label { display: block; font-size: 13px; color: var(--secondary-text-color); margin: 12px 0 4px; }
  .dialog .line { display: flex; gap: 8px; }
  .dialog .line > input, .dialog .line > select { flex: 1; min-width: 0; }
  .dialog .footer { display: flex; justify-content: flex-end; gap: 8px; margin-top: 20px; flex-wrap: wrap; }
  .dialog hr { border: none; border-top: 1px solid var(--divider-color); margin: 16px 0; }
  .toast { position: fixed; left: 50%; bottom: 24px; transform: translateX(-50%); background: #323232; color: #fff; padding: 12px 18px;
           border-radius: 8px; z-index: 20; max-width: 90vw; font-size: 14px; }
  .tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 12px; margin-bottom: 16px; }
  .tile { background: var(--card-background-color); border: 1px solid var(--divider-color); border-radius: 12px; padding: 12px 14px; }
  .tile .v { font-size: 28px; font-weight: 500; line-height: 1.2; }
  .tile .l { font-size: 13px; color: var(--secondary-text-color); }
  .panelbox { background: var(--card-background-color); border: 1px solid var(--divider-color); border-radius: 12px; padding: 14px 16px; margin-bottom: 16px; }
  .panelbox h3 { margin: 0 0 10px; font-size: 16px; font-weight: 500; display: flex; align-items: center; gap: 8px; }
  .panelbox h3 .grow { flex: 1; }
  .linkbtn { background: none; border: none; color: var(--primary-color); cursor: pointer; font-size: 13px; padding: 0; }
  .chart { position: relative; }
  .chart svg { width: 100%; height: auto; display: block; overflow: visible; }
  .chart .bar { fill: var(--primary-color); }
  .chart .hit:hover + .bar, .chart .bar.hover { opacity: .75; }
  .chart .grid line { stroke: var(--divider-color); stroke-width: 1; }
  .chart text { fill: var(--secondary-text-color); font-size: 11px; }
  .tip { position: absolute; pointer-events: none; background: var(--card-background-color); color: var(--primary-text-color);
         border: 1px solid var(--divider-color); border-radius: 8px; padding: 6px 10px; font-size: 13px; white-space: nowrap;
         box-shadow: 0 2px 8px rgba(0,0,0,.25); transform: translate(-50%, -110%); display: none; z-index: 3; }
  table.data { width: 100%; border-collapse: collapse; font-size: 14px; }
  table.data th { text-align: left; font-weight: 500; color: var(--secondary-text-color); font-size: 12px; padding: 6px 8px; border-bottom: 1px solid var(--divider-color); }
  table.data td { padding: 8px; border-bottom: 1px solid var(--divider-color); }
  table.data td.num, table.data th.num { text-align: right; font-variant-numeric: tabular-nums; }
  table.data tr.click { cursor: pointer; }
  table.data tr.click:hover td { background: var(--secondary-background-color, rgba(127,127,127,.08)); }
  .dialog .shot { width: 100%; max-width: 300px; aspect-ratio: 1; border-radius: 12px; background: #222 center / contain no-repeat; margin: 0 auto 8px; }
  .thumb.none { background: transparent; border: 1px dashed var(--divider-color); box-sizing: border-box; }
  .thumb { width: 28px; height: 28px; border-radius: 50%; background: #333 center / cover; display: inline-block; vertical-align: middle; margin-right: 8px; }
  .tag { font-size: 11px; border-radius: 10px; padding: 1px 7px; border: 1px solid var(--divider-color); color: var(--secondary-text-color); margin-left: 6px; }
  .scroll { overflow-x: auto; }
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
// Пороги: [мин, макс, шаг] — те же пределы, что проверяет дополнение.
const TH_SPEC = {
  known_threshold: [0.25, 0.8, 0.01],
  unknown_threshold: [0.05, 0.6, 0.01],
  confirm_frames: [1, 7, 1],
  margin: [0, 0.2, 0.01],
  min_face_size: [20, 200, 5],
  min_blur: [0, 200, 1],
  max_yaw: [15, 90, 5],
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
    this._days = 1;           // период статистики
    this._stats = null;
    this._asTable = false;    // показать графики таблицей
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
    clearInterval(this._statsTimer);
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
    tabs.innerHTML = ["people", "cameras", "stats", "settings"]
      .map((id) => `<button class="tab ${this._tab === id ? "active" : ""}" data-tab="${id}">${t[id]}</button>`).join("");
    tabs.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => {
      if (this._tab === b.dataset.tab) return;
      this._tab = b.dataset.tab;
      this._editing = null;
      this._stopVideos();
      clearInterval(this._statsTimer);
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
    else if (this._tab === "stats") this._renderStats(main);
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
      <div class="muted"><span class="count">${p.embeddings}</span> ${t.angles} · ${t.seen} ${this._ago(p.last_seen)}</div>
      <div class="muted pstats" style="margin-top:4px"></div>
      <label>${t.anglesTitle}</label>
      <div class="angles"><span class="muted">${t.loadingAngles}</span></div>
      <div class="muted" style="font-size:12px;margin-top:4px">${t.anglesHint}</div>
      <label>${t.newName}</label>
      <div class="line"><input type="text" class="name" value="${esc(p.is_unknown ? "" : p.name)}" placeholder="${esc(p.name)}">
        <button class="btn primary rename">${t.save}</button></div>
      ${others.length ? `<label>${t.sameAs}</label>
      <div class="line"><select class="field into">${others.map((o) => `<option value="${o.id}">${esc(o.name)}${o.is_unknown ? ` (${t.stranger})` : ""}</option>`).join("")}</select>
        <button class="btn merge">${t.merge}</button></div>
      <div class="muted" style="font-size:12px;margin-top:4px">${t.mergeHint}</div>` : ""}
      <div class="footer"><button class="btn danger del">${t.delete}</button><span style="flex:1"></span><button class="btn close">${t.close}</button></div>`);
    this._photoUrl(p).then((url) => { if (url) dlg.querySelector(".big").style.backgroundImage = `url(${url})`; });
    this._angles(dlg, p);
    this._ws("stats", { days: 30, person_id: p.id }).then((st) => {
      const ps = st.persons[0];
      dlg.querySelector(".pstats").textContent = ps
        ? t.personStats(ps.visits, this._hourRange(ps.peak_hour), this._dur(ps.avg_seconds))
        : t.personStats(0);
    }).catch(() => {});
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

  _visitUrl(v) {
    const key = `v:${v.photo}:${v.ongoing ? Math.round(v.end) : ""}`;  // идущий визит — фото ещё может смениться
    if (!this._photos.has(key)) {
      this._photos.set(key, this._hass.fetchWithAuth(`/api/face_engine/${this._entryId}/visit/${v.photo}`)
        .then((r) => (r.ok ? r.blob() : null)).then((b) => (b ? URL.createObjectURL(b) : null)).catch(() => null));
    }
    return this._photos.get(key);
  }

  _visitDialog(v, st) {
    const t = this.t;
    const person = v.person_id > 0 ? this._data.persons.find((x) => x.id === v.person_id) : null;
    const known = person && !person.is_unknown;
    const stranger = person && person.is_unknown;
    const title = v.pending ? t.unidentifiedOne : v.name;
    const cam = esc((st.cameras || {})[v.camera] || v.camera);
    const hint = known ? t.visitHintKnown : stranger ? t.visitHintStranger(person.name) : t.visitHintPending;
    const dlg = this._dialog(`
      <h2>${esc(title)}${v.is_unknown && !v.pending ? ` <span class="muted">(${t.stranger})</span>` : ""}</h2>
      ${v.photo ? `<div class="shot" role="img" aria-label="${t.visitShot}"></div>` : `<div class="muted">${t.visitNoPhoto}</div>`}
      <div class="muted">${this._time(v.start)} · ${cam} · ${v.ongoing ? t.now : this._dur(v.end - v.start)}${v.night ? ` · ${t.night}` : ""}</div>
      ${v.photo ? `<label>${known ? t.visitAddTo(esc(person.name)) : t.visitSaveName}</label>
      <div class="line"><input type="text" class="name" value="${esc(known ? person.name : "")}" placeholder="${esc(stranger ? person.name : t.newName)}">
        <button class="btn primary save">${t.save}</button></div>
      <div class="muted" style="font-size:12px;margin-top:4px">${hint}</div>` : ""}
      <div class="footer">${person ? `<button class="btn open">${t.openPerson}</button>` : ""}<span style="flex:1"></span><button class="btn close">${t.close}</button></div>`);
    if (v.photo) this._visitUrl(v).then((url) => { const el = dlg.querySelector(".shot"); if (el && url) el.style.backgroundImage = `url(${url})`; });
    const name = dlg.querySelector(".name");
    const save = async () => {
      const value = name.value.trim();
      if (!value) { name.focus(); return; }
      const btn = dlg.querySelector(".save");
      btn.disabled = true;
      const res = await this._run(this._ws("save_visit_face", { photo: v.photo, name: value, person_id: v.person_id > 0 ? v.person_id : null }),
        (r) => t.visitSaved(r.person.name));
      btn.disabled = false;
      if (res) { dlg.remove(); this._loadStats(); }
    };
    if (name) {
      dlg.querySelector(".save").addEventListener("click", save);
      name.addEventListener("keydown", (e) => { if (e.key === "Enter") save(); });
      name.focus();
    }
    const open = dlg.querySelector(".open");
    if (open) open.addEventListener("click", () => { dlg.remove(); this._personDialog(person); });
    dlg.querySelector(".close").addEventListener("click", () => dlg.remove());
  }

  _angleUrl(id) {
    const key = `a:${id}`;  // фото ракурса не меняется — кэш по id
    if (!this._photos.has(key)) {
      this._photos.set(key, this._hass.fetchWithAuth(`/api/face_engine/${this._entryId}/angle/${id}`)
        .then((r) => (r.ok ? r.blob() : null)).then((b) => (b ? URL.createObjectURL(b) : null)).catch(() => null));
    }
    return this._photos.get(key);
  }

  async _angles(dlg, p, data) {
    const t = this.t, box = dlg.querySelector(".angles");
    try {
      data = data || await this._ws("angles", { person_id: p.id });
    } catch (e) {
      box.textContent = `${t.error}: ${e.message || e}`;
      return;
    }
    const date = (ts) => new Date(ts * 1000).toLocaleDateString(this._hass.language || "ru", { day: "numeric", month: "short" });
    const tiles = [];
    if (data.main_photo) tiles.push(`<div class="angle main" data-main="1"><span class="cap">${t.mainPhoto}</span>
      <button class="x" title="${t.deleteAngle}" aria-label="${t.deleteAngle}">×</button></div>`);
    for (const a of data.angles) {
      tiles.push(`<div class="angle" data-id="${a.id}">${a.has_image ? "" : t.noImage}
        <span class="cap">${a.source === "auto" ? t.srcAuto : t.srcEnroll} · ${date(a.created_at)}</span>
        <button class="x" title="${t.deleteAngle}" aria-label="${t.deleteAngle}">×</button></div>`);
    }
    box.innerHTML = tiles.join("");
    const big = dlg.querySelector(".big");
    const person = () => this._data.persons.find((x) => x.id === p.id) || p;
    box.querySelectorAll(".angle").forEach((el) => {
      if (el.dataset.main) {
        this._photoUrl(person()).then((url) => { if (url) el.style.backgroundImage = `url(${url})`; });
      } else if (data.angles.find((a) => a.id === Number(el.dataset.id)).has_image) {
        this._angleUrl(el.dataset.id).then((url) => { if (url) el.style.backgroundImage = `url(${url})`; });
      }
      el.querySelector(".x").addEventListener("click", async () => {
        const main = Boolean(el.dataset.main);
        if (!confirm(main ? t.confirmDeleteMain : t.confirmDeleteAngle)) return;
        const res = await this._run(main ? this._ws("delete_main_photo", { person_id: p.id })
          : this._ws("delete_angle", { angle_id: Number(el.dataset.id) }), main ? t.mainDeleted : t.angleDeleted);
        if (!res) return;
        const fresh = person();
        big.style.backgroundImage = "";
        this._photoUrl(fresh).then((url) => { if (url) big.style.backgroundImage = `url(${url})`; });
        const count = dlg.querySelector(".count");
        if (count) count.textContent = fresh.embeddings;
        this._angles(dlg, p, res);
      });
    });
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

  // ---------- статистика ----------

  async _loadStats() {
    try {
      this._stats = await this._ws("stats", { days: this._days });
    } catch (e) {
      this._stats = { error: e.message || String(e) };
    }
    if (this._tab === "stats") this._renderStats(this.shadowRoot.querySelector("main"), true);
  }

  _dur(sec) {
    const t = this.t;
    return sec < 90 ? `${Math.round(sec)} ${t.sec}` : `${Math.round(sec / 60)} ${t.min}`;
  }

  _hourRange(h) {
    const two = (n) => String(n).padStart(2, "0");
    return `${two(h)}–${two((h + 1) % 24)} ${this.t.hourShort}`;
  }

  _time(ts) {
    const d = new Date(ts * 1000), now = new Date();
    const opts = { hour: "2-digit", minute: "2-digit" };
    if (d.toDateString() !== now.toDateString()) Object.assign(opts, { day: "numeric", month: "short" });
    return d.toLocaleString(this._hass.language || "ru", opts);
  }

  _renderStats(main, fresh = false) {
    const t = this.t;
    if (!main.querySelector(".statsroot")) {
      main.innerHTML = `<div class="statsroot"><div class="banners"></div>
        <div class="bar"><span class="periods"></span><span class="grow"></span>
          <button class="linkbtn astable"></button></div>
        <div class="statsbody muted">…</div></div>`;
      main.querySelector(".astable").addEventListener("click", () => { this._asTable = !this._asTable; this._renderStats(main, true); });
      clearInterval(this._statsTimer);
      this._statsTimer = setInterval(() => this._tab === "stats" && this._loadStats(), 60000);
      this._loadStats();
    }
    main.querySelector(".banners").innerHTML = this._banner();
    const periods = main.querySelector(".periods");
    periods.innerHTML = [[1, t.today], [7, t.days7], [30, t.days30]]
      .map(([d, l]) => `<button class="btn ${this._days === d ? "on" : ""}" data-d="${d}">${l}</button>`).join(" ");
    periods.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
      this._days = Number(b.dataset.d);
      this._stats = null;
      main.querySelector(".statsbody").textContent = "…";
      this._renderStats(main);
      this._loadStats();
    }));
    main.querySelector(".astable").textContent = this._asTable ? t.chartView : t.tableView;
    if (!fresh) return; // кто в кадре меняется часто — тело статистики перерисовываем только по своим данным
    const st = this._stats, body = main.querySelector(".statsbody");
    if (!st) return;
    if (st.error) { body.textContent = `${t.error}: ${st.error}`; return; }
    body.className = "statsbody";
    const T = st.totals;
    const tiles = [[T.visits, t.visits], [T.people, t.diffPeople], [T.known, t.known], [T.strangers, t.strangers], [T.unidentified || 0, t.unidentified], [T.night_visits, t.atNight]];
    const two = (n) => String(n).padStart(2, "0");
    const hourItems = st.by_hour.map((b) => ({ label: two(b.hour), value: b.people,
      tip: t.tipHour(this._hourRange(b.hour), b.people, b.visits) }));
    const dayItems = st.by_day.map((b) => {
      const d = new Date(`${b.date}T00:00:00`);
      const label = d.toLocaleDateString(this._hass.language || "ru", { day: "numeric", month: "numeric" });
      return { label, value: b.people, tip: t.tipDay(d.toLocaleDateString(this._hass.language || "ru", { weekday: "short", day: "numeric", month: "long" }), b.people, b.visits) };
    });
    const cam = (sid) => esc((st.cameras || {})[sid] || sid);
    body.innerHTML = `
      <div class="tiles">${tiles.map(([v, l]) => `<div class="tile"><div class="v">${v}</div><div class="l">${l}</div></div>`).join("")}</div>
      ${T.visits ? `
      <div class="panelbox"><h3>${this._days === 1 ? t.perHourToday : t.perHour}</h3>${this._chart(hourItems, 3, t.hour)}</div>
      ${this._days > 1 ? `<div class="panelbox"><h3>${t.perDay}</h3>${this._chart(dayItems, this._days > 10 ? 5 : 1, t.day)}</div>` : ""}
      <div class="panelbox"><h3>${t.whoHowMany}</h3><div class="scroll"><table class="data">
        <tr><th>${t.colName}</th><th class="num">${t.colVisits}</th><th>${t.colLast}</th><th>${t.colUsual}</th><th class="num">${t.colAvg}</th></tr>
        ${st.persons.map((p) => `<tr class="click" data-id="${p.person_id}">
          <td><span class="thumb" data-photo="${p.person_id}"></span>${esc(p.name)}${p.is_unknown ? `<span class="tag">${t.stranger}</span>` : ""}</td>
          <td class="num">${p.visits}</td><td>${this._time(p.last)}</td><td>${this._hourRange(p.peak_hour)}</td>
          <td class="num">${this._dur(p.avg_seconds)}</td></tr>`).join("")}
      </table></div></div>
      <div class="panelbox"><h3>${t.recentVisits}</h3><div class="scroll"><table class="data">
        ${st.recent.map((v, i) => `<tr class="click visit" data-i="${i}"><td>${this._time(v.start)}</td><td><span class="thumb${v.photo ? "" : " none"}" data-visit="${i}"></span>${v.pending ? `<span class="muted">${t.unidentifiedOne}</span>` : `${esc(v.name)}${v.is_unknown ? `<span class="tag">${t.stranger}</span>` : ""}`}</td>
          <td class="muted">${cam(v.camera)}</td><td class="num">${v.ongoing ? t.now : this._dur(v.end - v.start)}</td>
          <td class="muted">${v.night ? t.night : ""}</td></tr>`).join("")}
      </table></div></div>` : `<div class="muted">${t.noVisits}</div>`}
      <div class="muted" style="font-size:12px">${t.statsHint}</div>`;
    this._wireChart(body);
    body.querySelectorAll("tr.click:not(.visit)").forEach((tr) => tr.addEventListener("click", () => {
      const p = this._data.persons.find((x) => x.id === Number(tr.dataset.id));
      if (p) this._personDialog(p);
    }));
    body.querySelectorAll("tr.visit").forEach((tr) => tr.addEventListener("click", () => this._visitDialog(st.recent[Number(tr.dataset.i)], st)));
    st.recent.forEach((v, i) => {
      if (!v.photo) return;
      this._visitUrl(v).then((url) => {
        const el = body.querySelector(`.thumb[data-visit="${i}"]`);
        if (el && url) el.style.backgroundImage = `url(${url})`;
      });
    });
    for (const p of st.persons) {
      const person = this._data.persons.find((x) => x.id === p.person_id);
      if (!person) continue;
      this._photoUrl(person).then((url) => {
        body.querySelectorAll(`.thumb[data-photo="${p.person_id}"]`).forEach((el) => { if (url) el.style.backgroundImage = `url(${url})`; });
      });
    }
  }

  // Столбчатая диаграмма одной величины (без легенды: что показано — в заголовке). Подсказка при наведении.
  _chart(items, labelEvery, firstCol) {
    if (this._asTable) {
      return `<div class="scroll"><table class="data"><tr><th>${firstCol}</th><th class="num">${this.t.diffPeople}</th></tr>
        ${items.map((i) => `<tr><td>${esc(i.tip.split(":")[0])}</td><td class="num">${i.value}</td></tr>`).join("")}</table></div>`;
    }
    const W = 720, H = 190, left = 28, bottom = 22, top = 8;
    const max = Math.max(1, ...items.map((i) => i.value));
    const step = Math.max(1, Math.ceil(max / 4));
    const ymax = step * Math.ceil(max / step);
    const plotW = W - left, plotH = H - bottom - top, slot = plotW / items.length;
    const barW = Math.max(2, Math.min(28, slot - 2)); // промежуток 2 px между столбцами
    const y = (v) => top + plotH - (v / ymax) * plotH;
    let grid = "";
    for (let v = 0; v <= ymax; v += step) {
      grid += `<line x1="${left}" x2="${W}" y1="${y(v)}" y2="${y(v)}"></line><text x="${left - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`;
    }
    let bars = "", labels = "";
    items.forEach((it, i) => {
      const x = left + i * slot + (slot - barW) / 2, h = (it.value / ymax) * plotH, r = Math.min(4, barW / 2, h);
      const yb = top + plotH;
      const path = h > 0
        ? `M${x},${yb} V${yb - h + r} Q${x},${yb - h} ${x + r},${yb - h} H${x + barW - r} Q${x + barW},${yb - h} ${x + barW},${yb - h + r} V${yb} Z`
        : "";
      bars += `<rect class="hit" x="${left + i * slot}" y="${top}" width="${slot}" height="${plotH}" fill="transparent" data-i="${i}"></rect>`;
      if (path) bars += `<path class="bar" data-b="${i}" d="${path}"></path>`;
      if (i % labelEvery === 0) labels += `<text x="${left + i * slot + slot / 2}" y="${H - 6}" text-anchor="middle">${esc(it.label)}</text>`;
    });
    const tips = esc(JSON.stringify(items.map((i) => i.tip)));
    return `<div class="chart" data-tips="${tips}"><svg viewBox="0 0 ${W} ${H}" role="img">
      <g class="grid">${grid}</g>${bars}${labels}</svg><div class="tip"></div></div>`;
  }

  _wireChart(root) {
    root.querySelectorAll(".chart").forEach((chart) => {
      const tips = JSON.parse(chart.dataset.tips || "[]"), tip = chart.querySelector(".tip");
      chart.querySelectorAll(".hit").forEach((hit) => {
        const i = Number(hit.dataset.i);
        hit.addEventListener("pointerenter", () => {
          const box = chart.getBoundingClientRect(), r = hit.getBoundingClientRect();
          tip.textContent = tips[i];
          tip.style.display = "block";
          tip.style.left = `${Math.min(box.width - 60, Math.max(60, r.left - box.left + r.width / 2))}px`;
          tip.style.top = `${r.top - box.top + 12}px`;
          chart.querySelectorAll(".bar.hover").forEach((b) => b.classList.remove("hover"));
          const bar = chart.querySelector(`.bar[data-b="${i}"]`);
          if (bar) bar.classList.add("hover");
        });
        hit.addEventListener("pointerleave", () => {
          tip.style.display = "none";
          const bar = chart.querySelector(`.bar[data-b="${i}"]`);
          if (bar) bar.classList.remove("hover");
        });
      });
    });
  }

  // ---------- настройки ----------

  _renderSettings(main) {
    const t = this.t, d = this._data, st = d.settings || {};
    const known = d.persons.filter((p) => !p.is_unknown).length;
    // Страница перечитывает данные при любом изменении (кто-то в кадре и т.п.) — не сбрасывать ползунки зря.
    const key = JSON.stringify([st, d.version, d.device, d.connected, known, d.persons.length]);
    if (key === this._settingsKey && main.querySelector(".settings")) return;
    this._settingsKey = key;
    main.innerHTML = `${this._banner()}<div class="settings">
      ${this._switchRow("remember_unknowns", t.rememberStrangers, t.rememberHint, st.remember_unknowns)}
      ${this._switchRow("motion_only", t.motionOnly, t.motionHint, st.motion_only)}
      ${st.thresholds ? this._thresholdsBox(st) : ""}
      <div class="row"><div class="text"><b>${t.addon}</b>
        <div class="hint">${t.version} ${esc(d.version || "?")} · ${t.device} ${esc(d.device || "?")} ·
          ${t.db}: ${known} ${t.known.toLowerCase()}, ${d.persons.length - known} ${t.strangers.toLowerCase()}</div></div></div>
    </div>`;
    main.querySelectorAll(".switch input").forEach((input) => input.addEventListener("change", () => {
      input.disabled = true;
      this._run(this._ws("settings", { [input.dataset.key]: input.checked })).finally(() => { input.disabled = false; });
    }));
    const box = main.querySelector(".thresholds");
    if (!box) return;
    const fmt = (key, v) => (TH_SPEC[key][2] < 1 ? Number(v).toFixed(2) : String(Math.round(v)));
    box.querySelectorAll("input[type=range]").forEach((input) => input.addEventListener("input", () => {
      const row = input.closest(".th");
      row.querySelector(".val").textContent = fmt(input.dataset.key, input.value);
      row.classList.toggle("changed", Number(input.value) !== Number(st.thresholds[input.dataset.key]));
    }));
    box.querySelector(".thsave").addEventListener("click", () => {
      const values = {};
      box.querySelectorAll("input[type=range]").forEach((i) => { values[i.dataset.key] = Number(i.value); });
      this._run(this._ws("settings", { thresholds: values }), t.thSaved);
    });
    box.querySelector(".threset").addEventListener("click", () => {
      this._run(this._ws("settings", { thresholds: "default" }), t.thWasReset);
    });
  }

  _thresholdsBox(st) {
    const t = this.t;
    const rows = Object.keys(TH_SPEC).map((key) => {
      const [min, max, step] = TH_SPEC[key], v = st.thresholds[key], def = (st.threshold_defaults || {})[key];
      const fmt = (x) => (step < 1 ? Number(x).toFixed(2) : String(x));
      return `<div class="th"><b>${t.th[key][0]}</b>
        <input type="range" data-key="${key}" min="${min}" max="${max}" step="${step}" value="${v}" aria-label="${t.th[key][0]}">
        <span class="val">${fmt(v)}</span>
        <div class="hint">${t.th[key][1]}${def !== undefined ? ` ${t.thDefault}: ${fmt(def)}.` : ""}</div></div>`;
    }).join("");
    return `<div class="row thresholds"><div class="text"><b>${t.thTitle}</b><div class="hint">${t.thHint}</div></div>
      ${rows}
      <div style="display:flex;gap:8px;margin-top:10px"><button class="btn primary thsave">${t.thSave}</button>
        <button class="btn threset">${t.thReset}</button></div></div>`;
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
