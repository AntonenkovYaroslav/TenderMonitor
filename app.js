const LAW_LABEL = { "44": "44-ФЗ", "223": "223-ФЗ", "615": "615-ППРФ", torgi: "Торги" };

// Адреса ЕИС приходят в выгрузке (tenderwatch/links.py строит их по карточке
// закупки). Клиент ничего не досочиняет: если прямой адрес вкладки неизвестен,
// ссылки просто нет — на страницу поиска и на несуществующие пути не ведём.
function directHref(url) {
  return url && !String(url).includes("extendedsearch") ? url : null;
}
const PER_PAGE = 25;

const REGIONS = {
  1: "Респ. Адыгея", 2: "Респ. Башкортостан", 3: "Респ. Бурятия", 4: "Респ. Алтай",
  5: "Респ. Дагестан", 6: "Респ. Ингушетия", 7: "Кабардино-Балкария", 8: "Респ. Калмыкия",
  9: "Карачаево-Черкесия", 10: "Респ. Карелия", 11: "Респ. Коми", 12: "Респ. Марий Эл",
  13: "Респ. Мордовия", 14: "Респ. Саха (Якутия)", 15: "Сев. Осетия — Алания", 16: "Респ. Татарстан",
  17: "Респ. Тыва", 18: "Удмуртская Респ.", 19: "Респ. Хакасия", 20: "Чеченская Респ.",
  21: "Чувашская Респ.", 22: "Алтайский край", 23: "Краснодарский край", 24: "Красноярский край",
  25: "Приморский край", 26: "Ставропольский край", 27: "Хабаровский край", 28: "Амурская обл.",
  29: "Архангельская обл.", 30: "Астраханская обл.", 31: "Белгородская обл.", 32: "Брянская обл.",
  33: "Владимирская обл.", 34: "Волгоградская обл.", 35: "Вологодская обл.", 36: "Воронежская обл.",
  37: "Ивановская обл.", 38: "Иркутская обл.", 39: "Калининградская обл.", 40: "Калужская обл.",
  41: "Камчатский край", 42: "Кемеровская обл.", 43: "Кировская обл.", 44: "Костромская обл.",
  45: "Курганская обл.", 46: "Курская обл.", 47: "Ленинградская обл.", 48: "Липецкая обл.",
  49: "Магаданская обл.", 50: "Московская обл.", 51: "Мурманская обл.", 52: "Нижегородская обл.",
  53: "Новгородская обл.", 54: "Новосибирская обл.", 55: "Омская обл.", 56: "Оренбургская обл.",
  57: "Орловская обл.", 58: "Пензенская обл.", 59: "Пермский край", 60: "Псковская обл.",
  61: "Ростовская обл.", 62: "Рязанская обл.", 63: "Самарская обл.", 64: "Саратовская обл.",
  65: "Сахалинская обл.", 66: "Свердловская обл.", 67: "Смоленская обл.", 68: "Тамбовская обл.",
  69: "Тверская обл.", 70: "Томская обл.", 71: "Тульская обл.", 72: "Тюменская обл.",
  73: "Ульяновская обл.", 74: "Челябинская обл.", 75: "Забайкальский край", 76: "Ярославская обл.",
  77: "Москва", 78: "Санкт-Петербург", 79: "Еврейская АО", 82: "Респ. Крым", 83: "Ненецкий АО",
  86: "Ханты-Мансийский АО", 87: "Чукотский АО", 89: "Ямало-Ненецкий АО", 92: "Севастополь",
};

const SOURCES = {
  gosplan: {
    title: "ЕИС через ГосПлан",
    text: "44-ФЗ, 223-ФЗ и ППРФ-615: извещения, цены, сроки подачи, ОКПД2, заказчики.",
    status: "подключён",
    kind: "ok",
  },
  torgi: {
    title: "ГИС Торги",
    text: "Аренда и продажа госимущества, земельные участки, лоты банкротства.",
    status: "подключён",
    kind: "ok",
  },
};

const state = {
  q: "", laws: new Set(), region: "", priceMin: "", priceMax: "", dateFrom: "", dateTo: "",
  okpd2: "", customer: "", withPrice: false, sort: "published_desc", page: 1, view: "search",
  selected: null,
};

let items = [];
let filtered = [];
let meta = null;

const el = (id) => document.getElementById(id);
const isDesktop = () => window.matchMedia("(min-width: 981px)").matches;

function parseText(raw) {
  const phrases = [];
  let rest = raw;
  const quoted = /"([^"]+)"|«([^»]+)»/g;
  let m;
  while ((m = quoted.exec(raw)) !== null) {
    const phrase = (m[1] || m[2] || "").trim().toLowerCase().replace(/ё/g, "е");
    if (phrase) phrases.push(phrase);
    rest = rest.replace(m[0], " ");
  }
  const words = [];
  const excluded = [];
  for (const token of rest.split(/\s+/)) {
    const clean = token.replace(/^[,.;:!?()]+|[,.;:!?()]+$/g, "").toLowerCase().replace(/ё/g, "е");
    if (!clean) continue;
    if (clean.startsWith("-") && clean.length > 1) excluded.push(clean.slice(1));
    else words.push(clean);
  }
  return { phrases, words, excluded };
}

const normalize = (text) => String(text || "").toLowerCase().replace(/ё/g, "е");

function matchesText(item, q) {
  if (!q.phrases.length && !q.words.length && !q.excluded.length) return true;
  const hay = normalize([item.title, item.number, (item.okpd2 || []).join(" "), (item.customers || []).join(" ")].join(" "));
  if (q.excluded.some((w) => hay.includes(w))) return false;
  if (q.phrases.some((p) => !hay.includes(p))) return false;
  return q.words.every((w) => hay.includes(w));
}

function matches(item) {
  if (!matchesText(item, parseText(state.q))) return false;
  if (state.laws.size && !state.laws.has(item.law)) return false;
  if (state.region && String(item.region) !== state.region) return false;
  if (state.withPrice && (item.price === null || item.price === undefined)) return false;

  const min = state.priceMin === "" ? null : Number(state.priceMin);
  const max = state.priceMax === "" ? null : Number(state.priceMax);
  if (min !== null && (item.price === null || item.price < min)) return false;
  if (max !== null && (item.price === null || item.price > max)) return false;

  const okpd = state.okpd2.split(",").map((c) => c.replace(/\s/g, "")).filter(Boolean);
  if (okpd.length && !(item.okpd2 || []).some((code) => okpd.some((prefix) => code.startsWith(prefix)))) return false;

  if (state.customer) {
    const inn = state.customer.replace(/\D/g, "");
    if (inn && !(item.customers || []).some((c) => c.includes(inn))) return false;
  }

  const published = (item.published_at || "").slice(0, 10);
  if (state.dateFrom && (!published || published < state.dateFrom)) return false;
  if (state.dateTo && (!published || published > state.dateTo)) return false;

  return true;
}

const SORTERS = {
  published_desc: (a, b) => (b.published_at || "").localeCompare(a.published_at || ""),
  published_asc: (a, b) => (a.published_at || "").localeCompare(b.published_at || ""),
  price_desc: (a, b) => (b.price ?? -1) - (a.price ?? -1),
  price_asc: (a, b) => (a.price ?? Infinity) - (b.price ?? Infinity),
  end_asc: (a, b) => (a.end_at || "9999").localeCompare(b.end_at || "9999"),
};

const fmtPrice = (value) =>
  value === null || value === undefined
    ? null
    : new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 }).format(value) + " ₽";

const fmtDate = (iso) => (iso ? iso.slice(8, 10) + "." + iso.slice(5, 7) + "." + iso.slice(0, 4) : "—");

function daysLeft(iso) {
  if (!iso) return null;
  const today = new Date();
  const end = new Date(iso.slice(0, 10) + "T00:00:00");
  return Math.round((end - new Date(today.toISOString().slice(0, 10) + "T00:00:00")) / 86400000);
}

function deadlineText(iso) {
  const left = daysLeft(iso);
  if (left === null) return "срок не указан";
  if (left < 0) return "подача закрыта";
  if (left === 0) return "последний день";
  return `${left} ${plural(left, "день", "дня", "дней")} до конца подачи`;
}

const regionName = (code) => (code ? REGIONS[code] || `Регион ${code}` : "");

const plural = (n, one, few, many) => {
  const m10 = n % 10;
  const m100 = n % 100;
  if (m10 === 1 && m100 !== 11) return one;
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few;
  return many;
};

const escapeHtml = (text) =>
  String(text).replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));

function renderLaws() {
  const laws = [...new Set(items.map((i) => i.law))].sort();
  const box = el("lawChips");
  box.innerHTML = "";
  for (const law of laws) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "chip";
    button.textContent = LAW_LABEL[law] || law;
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", () => {
      const pressed = button.getAttribute("aria-pressed") === "true";
      button.setAttribute("aria-pressed", String(!pressed));
      pressed ? state.laws.delete(law) : state.laws.add(law);
      state.page = 1;
      update();
    });
    box.append(button);
  }
}

function renderRegions() {
  const codes = [...new Set(items.map((i) => i.region).filter(Boolean))].sort((a, b) => a - b);
  for (const code of codes) {
    const option = document.createElement("option");
    option.value = String(code);
    option.textContent = regionName(code);
    el("region").append(option);
  }
}

function card(item) {
  const li = document.createElement("li");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "card";
  button.dataset.law = item.law;
  button.dataset.key = item.key;
  if (state.selected && state.selected.key === item.key) button.setAttribute("aria-current", "true");
  button.addEventListener("click", () => select(item));

  const tags = [`<span class="tag law">${LAW_LABEL[item.law] || item.law}</span>`];
  if (item.law === "torgi") tags.push('<span class="tag torgi">имущество</span>');
  if ((item.sources || []).length > 1) tags.push(`<span class="tag">${item.sources.length} источника</span>`);

  const left = daysLeft(item.end_at);
  if (left !== null && left >= 0 && left <= 3) {
    tags.push(`<span class="tag warn">${left === 0 ? "последний день" : `осталось ${left} ${plural(left, "день", "дня", "дней")}`}</span>`);
  }

  const foot = [];
  const price = fmtPrice(item.price);
  foot.push(price ? `<span class="card-price">${price}</span>` : '<span class="card-price muted-price">цена не указана</span>');
  const region = regionName(item.region);
  if (region) foot.push(`<span>${region}</span>`);
  foot.push(`<span>${fmtDate(item.published_at)}</span>`);
  if (item.end_at) foot.push(`<span>до ${fmtDate(item.end_at)}</span>`);

  const links = [];
  const files = Array.isArray(item.files) ? item.files.filter((f) => f && f.url) : [];
  const noticeHref = directHref(item.url);
  if (noticeHref) {
    links.push(`<a href="${escapeHtml(noticeHref)}" target="_blank" rel="noopener" data-stop>Извещение ↗</a>`);
  }
  // Документы: только прямой адрес вкладки закупки, поиск ЕИС подменять нельзя.
  const docsHref = directHref(item.docs_url) || directHref(item.url);
  if (docsHref) {
    const label = files.length ? `Файлы (${files.length})` : "Документы";
    links.push(`<a href="${escapeHtml(docsHref)}" target="_blank" rel="noopener" data-stop>${label}</a>`);
  }

  button.innerHTML = `
    <div class="card-top">${tags.join("")}<span class="card-number">${escapeHtml(item.number)}</span></div>
    <p class="card-title">${escapeHtml(item.title)}</p>
    <div class="card-foot">${foot.join("")}${links.length ? `<span class="card-links">${links.join("")}</span>` : ""}</div>`;

  button.querySelectorAll("[data-stop]").forEach((a) => a.addEventListener("click", (e) => e.stopPropagation()));
  li.append(button);
  return li;
}


function detailMarkup(item) {
  const tags = [`<span class="tag law">${LAW_LABEL[item.law] || item.law}</span>`];
  if (item.law === "torgi") tags.push('<span class="tag torgi">имущество</span>');
  tags.push(`<span class="tag">${escapeHtml(item.number)}</span>`);

  const left = daysLeft(item.end_at);
  if (left !== null && left >= 0 && left <= 3) tags.push(`<span class="tag warn">${escapeHtml(deadlineText(item.end_at))}</span>`);

  const facts = [];
  const add = (label, value) => {
    if (value === null || value === undefined || value === "") return;
    facts.push(`<dt>${label}</dt><dd>${value}</dd>`);
  };
  add("Закон", LAW_LABEL[item.law] || item.law);
  add("Регион", regionName(item.region));
  add("Опубликовано", fmtDate(item.published_at));
  add("Окончание подачи", item.end_at ? fmtDate(item.end_at) : null);
  add("ОКПД2", (item.okpd2 || []).map(escapeHtml).join(", "));
  add("ИНН заказчика", (item.customers || []).map(escapeHtml).join(", "));
  add("Способ", item.purchase_type ? escapeHtml(item.purchase_type) : null);
  add("Источники", (item.sources || [item.source]).join(", "));

  const actions = [];
  const noticeHref = directHref(item.url);
  if (noticeHref) {
    actions.push(`<a class="action" href="${escapeHtml(noticeHref)}" target="_blank" rel="noopener">
        Открыть извещение в ЕИС<span class="arrow">↗</span></a>`);
  }
  const docsHref = directHref(item.docs_url) || directHref(item.url);
  if (docsHref) {
    actions.push(`<a class="action secondary" href="${escapeHtml(docsHref)}" target="_blank" rel="noopener">
        Документы закупки<span class="arrow">↗</span></a>`);
  }
  actions.push(`<button class="action secondary" type="button" id="copyKey" data-key="${escapeHtml(item.key)}">
      Скопировать номер<span class="arrow">⧉</span></button>`);

  const price = fmtPrice(item.price);

  const files = Array.isArray(item.files) ? item.files.filter((f) => f && f.url) : [];
  const fileList = files.length
    ? `<div class="detail-files">
      <h3>Файлы закупки · ${files.length}</h3>
      <ul>${files
        .map(
          (file) =>
            `<li><a href="${escapeHtml(file.url)}" target="_blank" rel="noopener">
              <span class="file-name">${escapeHtml(file.name || "Файл")}</span>
              <span class="file-dl">скачать ↓</span></a></li>`
        )
        .join("")}</ul>
    </div>`
    : `<p class="detail-note">Прямые ссылки на файлы появятся после сбора: запустите
      <code>tenderwatch files</code>. До этого вложений нет — откройте поиск по номеру.</p>`;

  return `
    <div class="detail-head">
      <div class="detail-tags">${tags.join("")}</div>
      <h2>${escapeHtml(item.title)}</h2>
    </div>
    <div class="detail-price">
      <strong>${price || "цена не указана"}</strong>
      <span>${escapeHtml(deadlineText(item.end_at))}</span>
    </div>
    <div class="detail-actions">${actions.join("")}</div>
    <dl class="detail-facts">${facts.join("")}</dl>
    ${fileList}
    <p class="detail-note">Ссылки ведут в ЕИС: извещение и вкладка документов этой закупки.</p>`;
}

function wireCopy(root) {
  const copy = root.querySelector("#copyKey");
  if (!copy) return;
  copy.addEventListener("click", async () => {
    const original = copy.innerHTML;
    try {
      await navigator.clipboard.writeText(copy.dataset.key);
      copy.textContent = "Номер скопирован";
    } catch {
      copy.textContent = copy.dataset.key;
    }
    setTimeout(() => { copy.innerHTML = original; }, 1600);
  });
}

function select(item) {
  state.selected = item;
  for (const node of document.querySelectorAll(".card")) {
    node.setAttribute("aria-current", String(node.dataset.key === item.key));
  }

  if (isDesktop()) {
    el("detailPlaceholder").hidden = true;
    const body = el("detailBody");
    body.hidden = false;
    body.innerHTML = detailMarkup(item);
    wireCopy(body);
    el("detail").scrollTop = 0;
    return;
  }

  const body = el("sheetBody");
  body.innerHTML = `<div class="detail-body">${detailMarkup(item)}</div>`;
  wireCopy(body);
  el("sheet").hidden = false;
  document.body.style.overflow = "hidden";
}

function closeSheet() {
  el("sheet").hidden = true;
  document.body.style.overflow = "";
}

function renderPager(total) {
  const pages = Math.ceil(total / PER_PAGE);
  const pager = el("pager");
  pager.hidden = pages <= 1;
  if (pages <= 1) return;

  el("prev").disabled = state.page <= 1;
  el("next").disabled = state.page >= pages;

  const container = el("pages");
  container.innerHTML = "";
  const add = (page) => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = String(page);
    if (page === state.page) b.setAttribute("aria-current", "page");
    b.addEventListener("click", () => {
      state.page = page;
      update();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
    container.append(b);
  };
  const gap = () => {
    const span = document.createElement("span");
    span.textContent = "…";
    container.append(span);
  };

  const shown = [];
  for (let p = 1; p <= pages; p++) {
    if (p === 1 || p === pages || Math.abs(p - state.page) <= 1) shown.push(p);
  }
  let previous = 0;
  for (const p of shown) {
    if (previous && p - previous > 1) gap();
    add(p);
    previous = p;
  }
}

function update() {
  filtered = items.filter(matches).sort(SORTERS[state.sort]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PER_PAGE));
  if (state.page > totalPages) state.page = totalPages;

  const start = (state.page - 1) * PER_PAGE;
  const slice = filtered.slice(start, start + PER_PAGE);

  const list = el("list");
  list.innerHTML = "";
  for (const item of slice) list.append(card(item));

  el("empty").hidden = filtered.length > 0;
  el("resultCount").textContent = filtered.length
    ? `${filtered.length} ${plural(filtered.length, "извещение", "извещения", "извещений")}`
    : "Ничего не найдено";

  const hint = [];
  if (filtered.length) hint.push(`стр. ${state.page} из ${totalPages}`);
  if (items.length && filtered.length !== items.length) hint.push(`из ${items.length} в базе`);
  el("resultHint").textContent = hint.join(" · ");

  const active = countActive();
  el("activeCount").hidden = active === 0;
  el("activeCount").textContent = String(active);

  renderPager(filtered.length);
}

function countActive() {
  let n = 0;
  if (state.q.trim()) n++;
  n += state.laws.size;
  if (state.region) n++;
  if (state.priceMin !== "" || state.priceMax !== "") n++;
  if (state.dateFrom || state.dateTo) n++;
  if (state.okpd2.trim()) n++;
  if (state.customer.trim()) n++;
  if (state.withPrice) n++;
  return n;
}

function bar(label, value, max) {
  return `
    <div class="bar-row">
      <span class="bar-label" title="${escapeHtml(label)}">${escapeHtml(label)}</span>
      <span class="bar-track"><span class="bar-fill" style="width:${max ? Math.max(2, (value / max) * 100) : 0}%"></span></span>
      <span class="bar-value">${value}</span>
    </div>`;
}

function renderStats() {
  const count = (list, key) => {
    const map = new Map();
    for (const item of list) {
      const value = typeof key === "function" ? key(item) : item[key];
      if (value === null || value === undefined || value === "") continue;
      map.set(value, (map.get(value) || 0) + 1);
    }
    return [...map.entries()].sort((a, b) => b[1] - a[1]);
  };

  const laws = count(items, "law");
  el("lawBars").innerHTML = laws.map(([law, n]) => bar(LAW_LABEL[law] || law, n, laws[0][1])).join("");

  const regions = count(items, "region").slice(0, 8);
  el("regionBars").innerHTML = regions.map(([code, n]) => bar(regionName(code), n, regions[0][1])).join("");

  const buckets = { "без срока": 0, "просрочено": 0, "осталось ≤3 дней": 0, "4–14 дней": 0, "больше 14": 0 };
  for (const item of items) {
    const left = daysLeft(item.end_at);
    if (left === null) buckets["без срока"]++;
    else if (left < 0) buckets["просрочено"]++;
    else if (left <= 3) buckets["осталось ≤3 дней"]++;
    else if (left <= 14) buckets["4–14 дней"]++;
    else buckets["больше 14"]++;
  }
  const rows = Object.entries(buckets).filter(([, n]) => n > 0);
  const max = Math.max(...rows.map(([, n]) => n), 1);
  el("deadlineBars").innerHTML = rows.map(([label, n]) => bar(label, n, max)).join("");

  const withPrice = items.filter((i) => i.price !== null && i.price !== undefined).length;
  el("dataNote").textContent =
    `В выборке ${items.length} извещений, у ${withPrice} указана цена. ` +
    `Данные ЕИС, выгрузка ${fmtDate(meta && meta.generated_at)}.`;
}

function renderSources() {
  const bySource = new Map();
  for (const item of items) {
    for (const source of item.sources || [item.source]) {
      bySource.set(source, (bySource.get(source) || 0) + 1);
    }
  }

  // Показываем только источники, которые реально отдали записи: карточка без
  // данных вводит в заблуждение.
  el("sourceGrid").innerHTML = Object.entries(SOURCES)
    .map(([key, info]) => [key, info, bySource.get(key) || 0])
    .filter(([, , n]) => n > 0)
    .map(([, info, n]) => `
      <article class="source-card">
        <div class="card-top"><span class="tag torgi">подключён</span></div>
        <h2>${info.title}</h2>
        <p>${info.text}</p>
        <div class="source-count">${n}<small>${plural(n, "запись", "записи", "записей")}</small></div>
      </article>`).join("");
}

function switchView(view) {
  state.view = view;
  for (const tab of document.querySelectorAll(".tabs button")) {
    tab.setAttribute("aria-selected", String(tab.dataset.view === view));
  }
  for (const section of document.querySelectorAll(".view")) section.hidden = section.id !== `view-${view}`;
  if (view === "stats") renderStats();
  if (view === "sources") renderSources();
  history.replaceState(null, "", `#${view}`);
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function resetFilters() {
  el("morePanel").reset();
  Object.assign(state, {
    q: "", region: "", priceMin: "", priceMax: "", dateFrom: "", dateTo: "",
    okpd2: "", customer: "", withPrice: false, laws: new Set(), page: 1,
  });
  document.querySelectorAll(".chip[aria-pressed]").forEach((c) => c.setAttribute("aria-pressed", "false"));
  el("q").value = "";
  el("clearQ").hidden = true;
  update();
}

const QUICK = ["ремонт", "медикаменты", "транспорт", "охрана", "питание", "уборка"];

function renderQuick() {
  const box = el("quickChips");
  for (const word of QUICK) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = word;
    button.addEventListener("click", () => {
      state.q = word;
      state.page = 1;
      el("q").value = word;
      el("clearQ").hidden = false;
      update();
    });
    box.append(button);
  }
}

function bind(id, key, event = "input") {
  const node = el(id);
  if (!node) return;
  node.addEventListener(event, () => {
    state[key] = node.type === "checkbox" ? node.checked : node.value;
    state.page = 1;
    update();
  });
}

function init() {
  bind("q", "q");
  bind("region", "region", "change");
  bind("priceMin", "priceMin");
  bind("priceMax", "priceMax");
  bind("dateFrom", "dateFrom", "change");
  bind("dateTo", "dateTo", "change");
  bind("okpd2", "okpd2");
  bind("customer", "customer");
  bind("withPrice", "withPrice", "change");
  bind("sort", "sort", "change");

  renderQuick();

  const qInput = el("q");
  qInput.addEventListener("input", () => { el("clearQ").hidden = qInput.value === ""; });
  el("clearQ").addEventListener("click", () => {
    qInput.value = "";
    state.q = "";
    state.page = 1;
    el("clearQ").hidden = true;
    update();
    qInput.focus();
  });

  document.querySelectorAll(".tabs button").forEach((tab) => {
    tab.addEventListener("click", () => switchView(tab.dataset.view));
  });

  el("moreToggle").addEventListener("click", () => {
    const open = el("morePanel").hidden;
    el("morePanel").hidden = !open;
    el("moreToggle").setAttribute("aria-expanded", String(open));
  });

  el("reset").addEventListener("click", resetFilters);
  el("emptyReset").addEventListener("click", resetFilters);

  el("prev").addEventListener("click", () => {
    if (state.page > 1) { state.page--; update(); window.scrollTo({ top: 0, behavior: "smooth" }); }
  });

  el("next").addEventListener("click", () => {
    if (state.page < Math.ceil(filtered.length / PER_PAGE)) {
      state.page++; update(); window.scrollTo({ top: 0, behavior: "smooth" });
    }
  });

  document.querySelectorAll("[data-close]").forEach((node) => node.addEventListener("click", closeSheet));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeSheet();
  });
  window.addEventListener("resize", () => { if (isDesktop()) closeSheet(); });

  el("skeleton").innerHTML = '<div class="sk-card"></div>'.repeat(4);

  const dataPromise = window.__DATA__
    ? Promise.resolve(window.__DATA__)
    : fetch("data.json").then((response) => {
        if (!response.ok) throw new Error(`data.json: HTTP ${response.status}`);
        return response.json();
      });

  dataPromise
    .then((payload) => {
      items = payload.items || [];
      meta = payload;
      el("meta").textContent = `${items.length} ${plural(items.length, "запись", "записи", "записей")} · ${fmtDate(payload.generated_at)}`;
      el("skeleton").hidden = true;
      renderLaws();
      renderRegions();
      update();
      if (isDesktop() && filtered.length) select(filtered[0]);

      const hash = window.__VIEW__ || location.hash.replace("#", "");
      if (["sources", "stats"].includes(hash)) switchView(hash);
    })
    .catch((error) => {
      el("meta").textContent = "нет данных";
      el("resultCount").textContent = "Файл data.json не найден";
      el("empty").hidden = false;
      el("empty").innerHTML = `<p class="empty-title">Нет выгрузки</p><p class="subtle">Запустите <code>tenderwatch export --out data.json</code>.</p>`;
      console.error(error);
    });
}

document.addEventListener("DOMContentLoaded", init);
