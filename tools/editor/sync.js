"use strict";

window.editorSync = (() => {
  const messages = {
    pending: "Alterações não sincronizadas",
    sent: "Enviado ao GitHub",
    confirmed: "Publicação confirmada online",
    push_error: "Erro de sincronização",
    deploy_error: "Erro de sincronização",
    query_error: "Erro de sincronização",
  };
  let entries = {};
  let watching = 0;

  function renderActive() {
    const entry = active && entries[active.meta.lang + "/" + active.meta.id];
    $("#sync-state").textContent = entry && entry.present ? messages[entry.state] : "";
    $("#publish-online").textContent = entry?.online_version ? "Atualizar publicação online" : "Publicar online";
  }

  async function refresh() {
    entries = await api("sync/status");
    renderActive();
    const list = $("#sync-list");
    list.replaceChildren();
    for (const entry of Object.values(entries)) {
      const row = node("li");
      const title = library?.posts.find(post => post.id === entry.id && post.lang === entry.lang)?.title || entry.title;
      const state = !entry.present && entry.state === "confirmed" ? "Remoção confirmada online" : messages[entry.state];
      const description = node("span", (title || entry.id) + " (" + entry.lang.toUpperCase() + ") · " + state);
      row.append(description);
      const button = node("button", ["pending", "push_error"].includes(entry.state) ? "Revisar envio" : "Verificar deploy");
      button.type = "button";
      button.addEventListener("click", () => void act(async () => {
        if (["pending", "push_error"].includes(entry.state)) await send(entry.id, entry.lang, entry.present);
        else await check(entry.id, entry.lang, entry.present);
      }));
      row.append(button);
      if (entry.message) row.append(node("small", entry.message));
      list.append(row);
    }
    $("#sync-panel").hidden = !list.children.length;
  }

  async function check(id, lang, present, quietly = false) {
    const result = await api("sync/check", { id, lang });
    await refresh();
    if (result.state === "confirmed") {
      notice(present ? "Publicação confirmada online." : "Remoção confirmada online.");
    } else if (!quietly || result.state !== "sent") {
      notice(result.message, result.state !== "sent");
    }
    return result.state;
  }

  function watch(id, lang, present) {
    const currentWatch = ++watching;
    const next = remaining => setTimeout(async () => {
      if (currentWatch !== watching) return;
      if (busy) { next(remaining); return; }
      try {
        if (await check(id, lang, present, true) === "sent" && remaining > 1) next(remaining - 1);
      } catch (error) {
        notice(error.message + " Use Verificar deploy para tentar novamente.", true);
      }
    }, 15000);
    next(12);
  }

  async function send(id, lang, present) {
    const review = await api("sync/review", { id, lang, present });
    const content = [
      node("p", "O envio vai para " + review.name + " no branch main. Ao confirmar, a Escrivaninha criará o commit, quando necessário, e fará o push. O GitHub Actions reconstruirá o site."),
    ];
    if (review.files.length) content.push(node("h3", "Arquivos para o commit"), gitReviewList(review.files.map(file => file.status + " " + file.path), false).rows);
    if (review.commits.length) content.push(
      node("h3", "Commits locais que também serão enviados"), gitReviewList(review.commits, false).rows,
      node("h3", "Arquivos dos commits locais"), gitReviewList(review.outgoing, false).rows);
    if (!review.goby_names || !review.no_reply_email) {
      content.push(node("p", "Confira o nome e o e-mail efetivos do Git. Esses metadados podem ficar públicos."));
    }
    if (!await ask("Revisar publicação online", content, "Confirmar envio")) return;
    $("#sync-panel").open = true;
    notice("Enviando ao GitHub…");
    try {
      await api("sync/send", { token: review.token });
    } finally {
      await refresh();
    }
    notice("Enviado ao GitHub. Aguardando a confirmação do deploy.");
    watch(id, lang, present);
  }

  async function chooseRemoval(title, copy, canSync, verb) {
    if (!canSync) return await ask(title, copy, "Confirmar") ? "local" : "";
    const options = [[verb + " apenas localmente", "local"], [verb + " localmente e atualizar o site público", "online"]];
    let choice = "";
    const buttons = options.map(([caption, value]) => {
      const button = node("button", caption);
      button.type = "button";
      button.addEventListener("click", () => { choice = value; dialog.close(); });
      return button;
    });
    await ask(title, [...copy, ...buttons], "");
    return choice;
  }

  $("#sync-refresh").addEventListener("click", () => void act(refresh));
  $("#publish-online").addEventListener("click", () => void act(async () => {
    await flush();
    const { id, lang } = active.meta;
    if (!active.published || active.draft) {
      if (!await ask("Preparar publicação online", [
        node("p", "A versão será salva e validada no site local para você revisar os arquivos do envio."),
      ], "Preparar versão")) return;
      const record = await api("publish", { id, lang, revision: active.revision });
      await refreshEditor(record);
      await refresh();
      notice("Versão pública no build local. Revise o envio ao GitHub.");
    }
    await send(id, lang, true);
  }));

  return { refresh, renderActive, send, chooseRemoval };
})();
void window.editorSync.refresh().catch(() => {});

