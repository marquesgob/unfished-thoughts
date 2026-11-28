"use strict";

const $ = selector => document.querySelector(selector);
const form = $("#form");
const fieldset = $("#fields");
const markdown = $("#markdown");
const dialog = $("#dialog");
const dialogContent = $("#dialog-content");
const dialogConfirm = $("#dialog-confirm");
const iframe = $("#preview");
const token = $('meta[name="editor-token"]').content;
const lists = ["tags", "keywords", "related"];
const fields = ["title", "subtitle", "category", "format", "maturity", "date", "updated", "cover",
  "cover_alt", "cover_caption", "cover_size", "cover_align",
  "signature", "links_note", "history", "references", "demo", ...lists];
let library, active, busy, saveTimer, previewTimer, previewRequest = 0;
let changes = 0;
let savedChanges = 0;

function node(tag, text = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  return element;
}

async function api(route, data = {}, query = "") {
  const response = await fetch("/api/" + route + query, {
    method: "POST",
    headers: { "X-Editor-Token": token, "Content-Type": data instanceof File ? data.type : "application/json" },
    body: data instanceof File ? data : JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "A operação falhou.");
  return result;
}

function notice(message, error = false) {
  const status = $("#status");
  status.textContent = message;
  status.toggleAttribute("data-error", error);
}

function options(select, entries, value, empty = true) {
  select.replaceChildren(...(empty ? [new Option("—", "")] : []),
    ...entries.map(([key, label]) => new Option(label, key)));
  if (Array.isArray(value)) {
    for (const option of select.options) option.selected = value.includes(option.value);
  } else {
    select.value = value || "";
  }
}

function libraryList() {
  const query = $("#filter").value.trim().toLocaleLowerCase();
  $("#library-list").replaceChildren(...library.posts
    .filter(post => (post.title + " " + post.id).toLocaleLowerCase().includes(query))
    .map(post => {
      const li = node("li");
      const button = node("button", post.title || post.id);
      button.type = "button";
      button.append(node("small", post.lang.toUpperCase() + " · " +
        (post.draft ? (post.published ? "Rascunho + público local" : "Rascunho privado") : "Público local")));
      if (active?.meta.id === post.id && active.meta.lang === post.lang) button.setAttribute("aria-current", "true");
      button.addEventListener("click", () => act(async () => {
        await flush();
        openRecord(await api("get", { id: post.id, lang: post.lang }));
      }));
      li.append(button);
      return li;
    }));
}

async function refresh() {
  library = await api("list");
  libraryList();
}

async function refreshEditor(record) {
  await refresh();
  openRecord(record);
}

function versionControls() {
  const { id, lang } = active.meta;
  $("#versions").replaceChildren(...["pt", "en"].map(value => {
    const exists = library.posts.some(post => post.id === id && post.lang === value);
    const button = node("button", value.toUpperCase() + (exists ? "" : " +"));
    button.type = "button";
    button.setAttribute("aria-pressed", String(value === lang));
    if (!exists) button.setAttribute("aria-label", "Adicionar tradução em " + (value === "pt" ? "português" : "inglês"));
    button.addEventListener("click", () => {
      if (value === lang) return;
      void act(async () => {
        await flush();
        const record = await api(exists ? "get" : "new", { id, lang: value });
        await refresh();
        openRecord(record);
      });
    });
    return button;
  }));
  $("#unpublish").disabled = !active.published;
  $("#post-state").textContent = active.draft
    ? active.published ? "Rascunho privado com versão pública local" : "Rascunho privado"
    : "Público local";
  window.editorSync?.renderActive();
}

function openRecord(record) {
  clearTimeout(saveTimer);
  active = record;
  changes = savedChanges = 0;
  libraryList();
  form.hidden = !record;
  $("#empty").hidden = Boolean(record);
  if (!record) {
    notice("");
    return;
  }
  const { meta, body } = record;
  $("#post-id").textContent = meta.id;
  options(form.elements.category, Object.entries(library.categories).map(([key, labels]) => [key, labels[meta.lang]]),
    meta.category);
  options(form.elements.format, Object.entries(library.labels.formats), meta.format);
  options(form.elements.maturity, Object.entries(library.labels.maturity), meta.maturity);
  const entries = new Map();
  library.posts.filter(post => post.id !== meta.id).sort((a, b) => Number(a.lang === meta.lang) - Number(b.lang === meta.lang))
    .forEach(post => entries.set(post.id, post.title || post.id));
  for (const id of meta.related || []) if (!entries.has(id)) entries.set(id, id);
  options(form.elements.related, [...entries], meta.related || [], false);
  fields.filter(key => !["category", "format", "maturity", "related", "demo"].includes(key)).forEach(key => {
    form.elements[key].value = lists.includes(key) ? (meta[key] || []).join(", ") : meta[key] || "";
  });
  form.elements.demo.checked = Boolean(meta.demo);
  markdown.value = body;
  versionControls();
  $("#word-count").textContent = "";
  void renderPreview();
  notice("");
}

function current() {
  const { id, lang } = active.meta;
  const meta = { id, lang };
  for (const key of fields) {
    const control = form.elements[key];
    if (key === "demo") meta[key] = control.checked;
    else if (key === "related") meta[key] = [...control.selectedOptions].map(option => option.value);
    else if (lists.includes(key)) meta[key] = [...new Set(control.value.split(",").map(value => value.trim()).filter(Boolean))];
    else if (control.value.trim()) meta[key] = control.value;
  }
  return { meta, body: markdown.value };
}

async function flush(force = false) {
  clearTimeout(saveTimer);
  if (!active || (!force && changes === savedChanges)) return;
  const sequence = changes;
  const next = await api("save", { ...current(), revision: active.revision });
  active = next;
  savedChanges = sequence;
  await refresh();
  versionControls();
  notice("Rascunho salvo neste computador.");
}

function act(task, freeze = true) {
  if (busy) return freeze && !fieldset.disabled ? busy.then(() => act(task, freeze)) : busy;
  fieldset.disabled = freeze;
  busy = (async () => {
    try { await task(); }
    catch (error) { notice(error.message, true); }
    finally {
      busy = null;
      fieldset.disabled = false;
    }
  })();
  return busy;
}

function escapeHtml(value) {
  return value.replace(/[&<>"]/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[char]);
}

async function renderPreview() {
  if (!active) return;
  const sequence = ++previewRequest;
  const values = current();
  const lang = values.meta.lang === "pt" ? "pt-BR" : "en";
  const theme = $("#preview-theme").value;
  let scrollTop = 0;
  try { scrollTop = iframe.contentWindow?.scrollY || 0; } catch { /* A followed link can leave the preview. */ }
  try {
    const result = await api("preview", values);
    if (sequence !== previewRequest || !active) return;
    $("#word-count").textContent = result.words + (result.words === 1 ? " palavra" : " palavras");
    iframe.onload = () => iframe.contentWindow.scrollTo(0, scrollTop);
    iframe.srcdoc = '<!doctype html><html lang="' + lang + '"' + (theme ? ' data-theme="' + theme + '"' : "") +
      '><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">' +
      '<link rel="stylesheet" href="/assets/css/site.css"><link rel="stylesheet" href="/editor.css"></head>' +
      '<body class="preview-body">' + result.html + '</body></html>';
  } catch (error) {
    if (sequence !== previewRequest) return;
    iframe.srcdoc = '<p>' + escapeHtml(error.message) + '</p>';
  }
}

function scheduleSave() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    if (busy) {
      scheduleSave();
      return;
    }
    // A failed validation waits for the next edit instead of retrying indefinitely.
    saveTimer = null;
    void act(() => flush(), false);
  }, 750);
}

function edited() {
  changes += 1;
  clearTimeout(previewTimer);
  previewTimer = setTimeout(() => { void renderPreview(); }, 180);
  scheduleSave();
}

function ask(title, content, confirmation = "Confirmar") {
  $("#dialog-title").textContent = title;
  dialogContent.replaceChildren(...content);
  dialogConfirm.hidden = !confirmation;
  dialogConfirm.textContent = confirmation || "";
  dialog.returnValue = "cancel";
  dialog.showModal();
  return new Promise(resolve => dialog.addEventListener("close",
    () => resolve(dialog.returnValue === "confirm"), { once: true }));
}

function input(label, type = "text", initial = "") {
  const wrapper = node("label", label);
  const field = node("input");
  field.type = type;
  if (type === "checkbox") {
    wrapper.className = "checkbox";
    field.checked = Boolean(initial);
    wrapper.prepend(field);
  } else {
    if (initial) field.value = initial;
    wrapper.append(field);
  }
  return { field, wrapper };
}

function selection() {
  return { start: markdown.selectionStart, end: markdown.selectionEnd,
    selected: markdown.value.substring(markdown.selectionStart, markdown.selectionEnd) };
}

function insert(source, range = selection()) {
  markdown.setRangeText(source, range.start, range.end, "end");
  markdown.focus();
  edited();
}

function setCover(path, alt, caption, size = "", align = "") {
  const values = { cover: path, cover_alt: alt, cover_caption: caption, cover_size: size, cover_align: align };
  for (const [key, value] of Object.entries(values)) form.elements[key].value = value;
  edited();
}

async function image(place) {
  const range = selection();
  const file = input("Arquivo", "file");
  file.field.accept = "image/jpeg,image/png,image/webp,image/gif,image/avif";
  file.field.required = true;
  const alt = input("Texto alternativo");
  alt.field.required = true;
  const caption = input("Legenda");
  const optimize = input("Otimizar para a web", "checkbox", true);
  const preserve = input("Guardar uma cópia original no computador", "checkbox");
  if (!await ask("Inserir imagem", [file.wrapper, alt.wrapper, caption.wrapper, optimize.wrapper, preserve.wrapper], "Inserir")) return;
  if (!alt.field.value.trim()) throw new Error("Informe o texto alternativo.");
  const query = "?optimize=" + Number(optimize.field.checked) + "&preserve=" + Number(preserve.field.checked);
  const result = await api("image", file.field.files[0], query);
  if (place === "cover") {
    setCover(result.path, alt.field.value.trim(), caption.field.value.trim());
  } else {
    const captionText = caption.field.value.trim();
    insert('\n\n<figure><img src="' + result.path + '" alt="' + escapeHtml(alt.field.value.trim()) +
      '" loading="lazy" decoding="async">' +
      (captionText ? "<figcaption>" + escapeHtml(captionText) + "</figcaption>" : "") + "</figure>\n\n", range);
  }
}

function gitReviewList(items, selectable) {
  const rows = node("ul");
  rows.className = "review-files";
  const toggles = [];
  for (const item of items) {
    const li = node("li");
    if (selectable) {
      const { field, wrapper } = input(item.status + " " + item.path, "checkbox");
      field.value = item.path;
      toggles.push(field);
      li.append(wrapper);
    } else li.textContent = item;
    rows.append(li);
  }
  return { rows, toggles };
}

async function gitDialog() {
  await flush();
  const commitButton = node("button", "Revisar commit");
  const pushButton = node("button", "Revisar envio");
  commitButton.type = pushButton.type = "button";
  let operation = "";
  for (const [button, value] of [[commitButton, "commit"], [pushButton, "push"]]) {
    button.addEventListener("click", () => { operation = value; dialog.close(); });
  }
  await ask("Publicação com Git", [node("p", "Após publicar localmente, revise o commit e o envio ao GitHub. Você também pode usar o GitHub Desktop."),
    commitButton, pushButton], "");
  if (operation === "commit") {
    const review = await api("commit/review");
    if (!review.files.length) { notice("Não há arquivos elegíveis para commit."); return; }
    const { rows, toggles } = gitReviewList(review.files, true);
    const all = input("Selecionar todos os arquivos da lista", "checkbox");
    all.field.addEventListener("change", () => { toggles.forEach(field => { field.checked = all.field.checked; }); });
    const msg = input("Mensagem do commit");
    msg.field.required = true;
    const scope = node("p", review.omitted ? review.omitted + " arquivo(s) fora da estrutura editorial foram omitidos." :
      "Selecione os arquivos que deseja incluir.");
    const reviewContent = [scope, all.wrapper, rows, msg.wrapper];
    if (!review.goby_names)
      reviewContent.push(node("p", "O Git pode publicar nomes de autoria diferentes de Goby."));
    if (!review.no_reply_email)
      reviewContent.push(node("p", "Confira os e-mails de autor e de committer. Eles poderão ficar públicos no GitHub."));
    if (await ask("Confirmar commit local", reviewContent, "Criar commit")) {
      const commit = await api("commit", { token: review.token, message: msg.field.value,
        files: toggles.filter(field => field.checked).map(field => field.value) });
      await window.editorSync.refresh();
      notice("Commit local criado. " + commit.commit);
    }
  }
  if (operation === "push") {
    const review = await api("push/review");
    if (!review.commits.length) { notice("Não há commits pendentes de envio."); return; }
    const commits = gitReviewList(review.commits, false);
    const files = gitReviewList(review.files, false);
    if (await ask("Confirmar envio ao GitHub", [node("p", "Branch de destino: " + review.branch), node("h3", "Commits"),
      commits.rows, node("h3", "Arquivos afetados"), files.rows], "Enviar commits")) {
      await api("push", { token: review.token });
      await window.editorSync.refresh();
      notice("Commits enviados.");
    }
  }
}

form.addEventListener("submit", event => event.preventDefault());
form.addEventListener("input", event => { if (event.target.id !== "preview-theme") edited(); });
$("#preview-theme").addEventListener("change", () => { void renderPreview(); });
$("#filter").addEventListener("input", libraryList);
window.addEventListener("beforeunload", event => {
  if (changes !== savedChanges) event.preventDefault();
});

$("#new").addEventListener("click", () => act(async () => {
  await flush();
  const label = node("label", "Idioma do texto");
  const select = node("select");
  select.append(new Option("Português", "pt"), new Option("Inglês", "en"));
  label.append(select);
  if (!await ask("Novo texto", [label], "Criar rascunho")) return;
  const record = await api("new", { lang: select.value });
  await refresh();
  openRecord(record);
  form.elements.title.focus();
}));

$("#save").addEventListener("click", () => act(() => flush(true)));
$("#publish").addEventListener("click", () => act(async () => {
  await flush();
  if (!await ask("Publicar neste computador", [
    node("p", "Esta versão entrará na estante e no próximo build local. O envio ao GitHub tem uma confirmação própria."),
  ], "Publicar localmente")) return;
  const record = await api("publish", { id: active.meta.id, lang: active.meta.lang, revision: active.revision });
  await refreshEditor(record);
  await window.editorSync.refresh();
  notice("Versão pública no build local.");
}));

for (const operation of ["delete", "unpublish"]) {
  $("#" + operation).addEventListener("click", () => act(async () => {
    $(".more").open = false;
    const deleting = operation === "delete";
    const choice = await window.editorSync.chooseRemoval(deleting ? "Excluir esta versão?" : "Despublicar esta versão?", [
      node("p", deleting ? "A versão pública local e o rascunho deste idioma serão excluídos, se existirem." :
        "A versão ficará disponível como rascunho privado."),
      node("p", "Uma remoção do site público pode deixar o texto no histórico Git."),
    ], active.published, deleting ? "Excluir" : "Despublicar");
    if (!choice) return;
    if (!deleting) await flush();
    const { id, lang } = active.meta;
    const record = await api(operation, { id, lang, revision: active.revision });
    await refreshEditor(record);
    await window.editorSync.refresh();
    notice(deleting ? "Versão excluída." : "Versão despublicada neste computador.");
    if (choice === "online") await window.editorSync.send(id, lang, false);
  }));
}

$("#duplicate").addEventListener("click", () => act(async () => {
  await flush();
  $(".more").open = false;
  const record = await api("new", { lang: active.meta.lang, source: active.meta.id });
  await refresh();
  openRecord(record);
  notice("Cópia salva como rascunho privado.");
}));

$("#new-category").addEventListener("click", () => act(async () => {
  const id = input("Identificador (exemplo: astronomia)");
  const pt = input("Nome em português");
  const en = input("Nome em inglês");
  for (const field of [id.field, pt.field, en.field]) field.required = true;
  if (!await ask("Criar assunto bilíngue", [id.wrapper, pt.wrapper, en.wrapper], "Criar assunto")) return;
  library.categories = await api("category", { id: id.field.value, pt: pt.field.value, en: en.field.value });
  options(form.elements.category, Object.entries(library.categories).map(([key, labels]) => [key, labels[active.meta.lang]]),
    id.field.value);
  edited();
}));

$("#inline-image").addEventListener("click", () => act(() => image("inline"), false));
$("#upload-cover").addEventListener("click", () => act(() => image("cover"), false));
$("#clear-cover").addEventListener("click", () => {
  setCover("", "", "");
});

$("#add-reference").addEventListener("click", () => act(async () => {
  const source = input("Autor, obra e ano");
  const url = input("Endereço (opcional)", "url");
  source.field.required = true;
  if (!await ask("Adicionar referência", [source.wrapper, url.wrapper], "Adicionar")) return;
  const refs = form.elements.references;
  const text = source.field.value;
  const entry = url.field.value ? "[" + text + "](" + url.field.value + ")" : text;
  refs.value = (refs.value.trim() ? refs.value.trimEnd() + "\n" : "") + "- " + entry + "\n";
  refs.closest("details").open = true;
  refs.focus();
  edited();
}, false));

document.querySelectorAll("[data-mark]").forEach(button => button.addEventListener("click", () => {
  const range = selection();
  const text = range.selected;
  const formats = {
    bold: "**" + (text || "texto") + "**",
    italic: "*" + (text || "texto") + "*",
    heading: "\n## " + (text || "Título") + "\n",
    quote: "\n> " + (text || "Citação").split("\n").join("\n> ") + "\n",
    list: "\n- " + (text || "Item").split("\n").join("\n- ") + "\n",
    table: "\n\n| Coluna A | Coluna B |\n| --- | --- |\n| A | B |\n\n",
    math: "$" + (text || "x^2") + "$",
    code: "\n\n~~~\n" + (text || "código") + "\n~~~\n\n",
  };
  const mark = button.dataset.mark;
  if (mark in formats) { insert(formats[mark], range); return; }
  if (mark === "footnote") {
    let id = 1;
    while (markdown.value.includes("[^" + id + "]")) id += 1;
    const ref = "[^" + id + "]";
    markdown.setRangeText(text + ref, range.start, range.end, "end");
    markdown.value += "\n\n" + ref + ": Texto da nota.\n";
    markdown.focus();
    edited();
  }
  if (mark === "link") void act(async () => {
    const label = input("Texto do link", "text", text);
    const url = input("Endereço");
    label.field.required = url.field.required = true;
    if (await ask("Inserir link", [label.wrapper, url.wrapper], "Inserir"))
      insert("[" + label.field.value + "](<" + url.field.value + ">)", range);
  }, false);
}));

$("#settings").addEventListener("click", () => act(async () => {
  const index = input("Permitir indexação por mecanismos de busca", "checkbox", library.indexable);
  if (await ask("Configurações", [index.wrapper], "Salvar")) {
    await api("settings", { indexable: index.field.checked });
    await refresh();
    notice("Preferência de indexação salva.");
  }
}));

$("#validate").addEventListener("click", () => act(async () => {
  await flush();
  const result = await api("validate");
  notice("Build validado. " + result.count + " versões públicas.");
}));

$("#view-site").addEventListener("click", () => {
  if (busy) return;
  const tab = window.open("about:blank", "_blank");
  void act(async () => {
    try {
      await flush();
      await api("validate");
      const lang = active?.meta.lang || "pt";
      if (tab) { tab.opener = null; tab.location = "/" + lang + "/"; }
      else window.location.assign("/" + lang + "/");
    } catch (error) { tab?.close(); throw error; }
  });
});
$("#git").addEventListener("click", () => act(gitDialog));

void act(async () => {
  await refreshEditor(null);
});

