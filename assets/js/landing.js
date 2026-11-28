(() => {
  const action = document.querySelector('meta[name="garden-action"]').content;
  let stored;
  try { stored = localStorage.getItem("garden.lang"); } catch { /* Browser default. */ }
  const detected = navigator.languages?.find(language => /^(pt|en)(-|$)/i.test(language))
    || navigator.language || "";
  let lang = ["pt", "en"].includes(stored) ? stored : /^pt\b/i.test(detected) ? "pt" : "en";
  if (action === "404") {
    const base = new URL(document.baseURI);
    const route = location.pathname.slice(base.pathname.length);
    const requested = route.match(/^(pt|en)(\/|$)/)?.[1];
    lang = requested || lang;
  }
  location.replace(new URL(action === "404" ? lang + "/404.html" : lang + "/", document.baseURI));
})();

