// Aplica o tema escuro antes de a página ser desenhada (ficheiro próprio para cumprir a Content-Security-Policy).
(function () {
  try {
    var t = localStorage.getItem("dx-theme");
    if (t === "dark" || (!t && window.matchMedia("(prefers-color-scheme: dark)").matches))
      document.documentElement.classList.add("dark");
  } catch (e) {}
})();
