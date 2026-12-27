// Runs before paint: apply the saved light/dark choice so the page never flashes.
(function () {
  var t = localStorage.getItem("theme");
  if (t === "light" || t === "dark") document.documentElement.dataset.theme = t;
})();
