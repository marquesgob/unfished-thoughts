"use strict";

(() => {
  const gallery = $("#illustration-gallery");
  const filter = $("#illustration-search");
  const categories = $("#illustration-category");
  const status = $("#illustration-status");
  const list = $("#illustration-list");
  const detail = $("#illustration-detail");
  const placement = $("#illustration-use");
  const metadata = $("#illustration-metadata-form");
  const editPanel = $("#illustration-metadata");
  let catalog, selected, range, requestNumber = 0;

  function normalize(value) {
    return value.normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase("pt-BR");
  }

  function selectIllustration(item, force = false) {
    for (const button of list.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.dataset.illustration === item?.id));
    }
    detail.hidden = !item;
    if (!item || (!force && item.id === selected?.id)) {
      selected = item;
      return;
    }
    selected = item;
    $("#illustration-name").textContent = item.title;
    $("#illustration-file").textContent = item.file;
    $("#illustration-description").textContent = item.description;
    $("#illustration-description").hidden = !item.description;
    const image = $("#illustration-preview");
    image.src = item.preview;
    image.alt = item.alt || item.title;
    $("#illustration-full").href = item.image;
    placement.reset();
    placement.elements.alt.value = active?.meta.lang === "en" ? item.alt_en : item.alt;
    placement.hidden = !active;
    $("#illustration-open-note").hidden = Boolean(active);
    for (const field of ["title", "description", "alt", "alt_en"]) {
      metadata.elements[field].value = item[field];
    }
    options(metadata.elements.category, [["", "Sem categoria"], ...catalog.categories.map(key => [key, key])],
      item.category, false);
  }

  function renderGallery(preferred = selected?.id, force = false) {
    const query = normalize(filter.value.trim()).split(/\s+/).filter(Boolean);
    const matching = catalog.items.filter(item => {
      const contents = normalize([item.title, item.description, item.file, item.category].join(" "));
      return (!categories.value || categories.value === (item.category || "_"))
        && query.every(term => contents.includes(term));
    });
    list.replaceChildren(...matching.map(item => {
      const entry = node("li");
      const button = node("button");
      button.type = "button";
      button.dataset.illustration = item.id;
      const image = node("img");
      image.src = item.thumbnail;
      image.alt = "";
      image.loading = "lazy";
      image.decoding = "async";
      button.append(image, node("span", item.title));
      button.addEventListener("click", () => {
        editPanel.open = false;
        selectIllustration(item);
      });
      entry.append(button);
      return entry;
    }));
    const next = matching.find(item => item.id === preferred) || matching[0];
    selectIllustration(next, force);
    status.textContent = matching.length ? "" : "Nenhuma ilustração encontrada.";
  }

  async function openGallery() {
    if (gallery.open) return;
    const request = ++requestNumber;
    selected = null;
    catalog = null;
    range = active ? selection() : null;
    filter.value = "";
    list.replaceChildren();
    detail.hidden = true;
    editPanel.open = false;
    status.textContent = "Carregando ilustrações…";
    gallery.showModal();
    try {
      const data = await api("illustrations");
      if (!gallery.open || request !== requestNumber) return;
      catalog = data;
      options(categories, [["", "Todas"], ...catalog.categories.map(key => [key, key]), ["_", "Sem categoria"]],
        "", false);
      renderGallery();
    } catch (error) {
      if (request === requestNumber) status.textContent = error.message;
    }
  }

  for (const button of document.querySelectorAll(".open-illustrations")) {
    button.addEventListener("click", openGallery);
  }
  filter.addEventListener("input", () => { if (catalog) renderGallery(); });
  categories.addEventListener("change", () => { if (catalog) renderGallery(); });

  metadata.addEventListener("submit", async event => {
    event.preventDefault();
    if (!selected) return;
    const id = selected.id;
    const button = metadata.querySelector("button");
    const request = requestNumber;
    button.disabled = true;
    try {
      const data = await api("illustrations/edit", { id, metadata: Object.fromEntries(new FormData(metadata)) });
      if (!gallery.open || request !== requestNumber) return;
      catalog = data;
      renderGallery(selected?.id, true);
      status.textContent = "Metadados salvos.";
    } catch (error) {
      if (request === requestNumber) status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });

  placement.addEventListener("submit", event => event.preventDefault());
  for (const button of placement.querySelectorAll("[data-illustration-use]")) {
    button.addEventListener("click", () => {
      if (!active || !selected) return;
      const altField = placement.elements.alt;
      if (!altField.value.trim()) altField.value = "";
      if (!placement.reportValidity()) return;
      const { alt, caption, size, align } = Object.fromEntries(new FormData(placement));
      const path = selected.image;
      gallery.close();
      if (button.dataset.illustrationUse === "cover") {
        setCover(path, alt.trim(), caption.trim(), size, align);
        form.elements.cover.closest("details").open = true;
        return;
      }
      const credit = caption.trim() ? "<figcaption>" + escapeHtml(caption.trim()) + "</figcaption>" : "";
      insert('\n\n<figure class="editorial-image image-' + size + ' image-' + align + '"><img src="' +
        path + '" alt="' + escapeHtml(alt.trim()) + '" loading="lazy" decoding="async">' + credit + "</figure>\n\n", range);
      requestAnimationFrame(() => markdown.focus());
    });
  }

  const desk = $(".empty-desk img");
  function hideMissingDesk() { desk.closest("figure").hidden = true; }
  desk.addEventListener("error", hideMissingDesk);
  if (desk.complete && !desk.naturalWidth) hideMissingDesk();
})();

