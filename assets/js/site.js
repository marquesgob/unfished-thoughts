"use strict";

const store = {
  get(key) { try { return localStorage.getItem("garden." + key); } catch { return null; } },
  set(key, value) { try { localStorage.setItem("garden." + key, value); } catch { /* Optional. */ } },
};

document.querySelectorAll("[data-language]").forEach(link => {
  link.addEventListener("click", () => store.set("lang", link.dataset.language));
});

const themeMenu = document.querySelector("[data-theme-menu]");
if (themeMenu) {
  const choices = [...themeMenu.querySelectorAll("[data-theme-choice]")];
  const show = value => choices.forEach(button => {
    button.setAttribute("aria-pressed", String(button.dataset.themeChoice === value));
  });
  show(document.documentElement.dataset.theme || "system");
  choices.forEach(button => button.addEventListener("click", () => {
    const { themeChoice } = button.dataset;
    if (themeChoice === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = themeChoice;
    store.set("theme", themeChoice);
    show(themeChoice);
    themeMenu.open = false;
    themeMenu.querySelector("summary").focus();
  }));
}

const menus = [...document.querySelectorAll("details.utility")];
document.addEventListener("click", event => {
  menus.filter(menu => !menu.contains(event.target)).forEach(menu => { menu.open = false; });
});
document.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  const open = menus.find(menu => menu.open && menu.contains(document.activeElement));
  if (!open) return;
  open.open = false;
  open.querySelector("summary").focus();
});

const sound = document.querySelector("[data-audio]");
if (sound) {
  const audio = sound.querySelector("audio");
  const tracks = sound.querySelector("select");
  const volume = sound.querySelector("[data-volume]");
  const toggle = sound.querySelector("[data-toggle-audio]");
  const status = sound.querySelector("[data-audio-status]");
  const remembered = [...tracks.options].find(option => option.dataset.track === store.get("audio.track"));
  if (remembered) tracks.value = remembered.value;
  volume.value = store.get("audio.volume") ?? ".45";
  audio.volume = Number(volume.value);
  async function play() {
    status.textContent = "";
    if (audio.getAttribute("src") !== tracks.value) audio.src = tracks.value;
    try { await audio.play(); }
    catch (error) { if (error.name !== "AbortError") status.textContent = status.dataset.error; }
  }
  toggle.addEventListener("click", () => { if (audio.paused) void play(); else audio.pause(); });
  audio.addEventListener("pause", () => { toggle.textContent = toggle.dataset.play; });
  audio.addEventListener("playing", () => { toggle.textContent = toggle.dataset.pause; });
  audio.addEventListener("error", () => { status.textContent = status.dataset.error; });
  tracks.addEventListener("change", () => {
    store.set("audio.track", tracks.selectedOptions[0].dataset.track);
    if (!audio.paused) void play();
  });
  volume.addEventListener("input", () => {
    audio.volume = Number(volume.value);
    store.set("audio.volume", volume.value);
  });
}

function element(tag, text = "", css = "") {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (css) node.className = css;
  return node;
}

function entryList(entries) {
  const list = element("ol", "", "entries");
  for (const entry of entries) {
    const item = element("li");
    const link = element("a", entry.title);
    link.href = entry.url;
    const arrow = element("span", "↗");
    arrow.setAttribute("aria-hidden", "true");
    link.append(arrow);
    item.append(link);
    if (entry.description) item.append(element("p", entry.description, "search-description"));
    const meta = element("div", "", "row-meta");
    const time = element("time", entry.dateLabel);
    time.dateTime = entry.date;
    meta.append(time);
    if (entry.demo) meta.append(element("span", entry.demo, "demo-label"));
    item.append(meta);
    list.append(item);
  }
  return list;
}

const shelf = document.querySelector("[data-bookshelf]");
if (shelf) {
  const { categories, entries } = JSON.parse(document.getElementById("shelf-data").textContent);
  const controls = document.querySelector("[data-filters]");
  const status = document.querySelector("[data-filter-status]");
  const selects = [...controls.querySelectorAll("select")];
  const [category, tag, format, order] = selects;
  controls.hidden = false;
  function filter() {
    const results = entries.filter(entry =>
      (!category.value || entry.category === category.value)
      && (!tag.value || entry.tags.includes(tag.value))
      && (!format.value || entry.format === format.value));
    status.textContent = results.length ? "" : shelf.dataset.empty;
    if (order.value === "topic") {
      const chapters = categories.map(([key, label]) => {
        const items = results.filter(entry => entry.category === key);
        if (!items.length) return null;
        const section = element("section", "", "chapter");
        section.append(element("h2", label), entryList(items));
        return section;
      }).filter(Boolean);
      shelf.replaceChildren(...chapters);
    } else {
      if (order.value === "oldest") results.reverse();
      shelf.replaceChildren(entryList(results));
    }
  }
  controls.addEventListener("change", filter);
  controls.querySelector("[data-reset]").addEventListener("click", () => {
    selects.forEach(select => { select.selectedIndex = 0; });
    filter();
    selects[0].focus();
  });
}

const search = document.querySelector("[data-search]");
if (search) {
  const field = search.querySelector("input");
  const status = search.querySelector("[data-search-status]");
  const found = search.querySelector("[data-results]");
  const normalize = value => value.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  let index;
  let requestNumber = 0;
  async function runSearch() {
    const request = ++requestNumber;
    const words = normalize(field.value.trim()).split(/\s+/).filter(Boolean);
    if (!words.length) {
      status.textContent = search.dataset.start;
      found.replaceChildren();
      return;
    }
    try {
      index ??= fetch(search.dataset.index).then(response => {
        if (!response.ok) throw new Error("Search index unavailable");
        return response.json();
      }).then(entries => entries.map(entry => ({ ...entry, terms: normalize(entry.terms) })));
      const entries = await index;
      if (request !== requestNumber) return;
      const matches = entries.filter(entry => words.every(word => entry.terms.includes(word)));
      found.replaceChildren(...entryList(matches).children);
      status.textContent = matches.length
        ? matches.length + " " + search.dataset[matches.length === 1 ? "match" : "matches"]
        : search.dataset.empty;
    } catch {
      index = undefined;
      if (request === requestNumber) status.textContent = search.dataset.error;
    }
  }
  field.addEventListener("input", runSearch);
  if (field.value) void runSearch();
}

const random = document.querySelector("[data-random]");
if (random) {
  const urls = JSON.parse(document.getElementById("random-data").textContent);
  const pick = () => { random.href = urls[Math.floor(Math.random() * urls.length)]; };
  pick();
  random.addEventListener("click", pick);
}

