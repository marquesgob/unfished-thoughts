(() => {
  try {
    const theme = localStorage.getItem("garden.theme");
    if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
  } catch {
    // System colors also work when storage is unavailable.
  }
})();

