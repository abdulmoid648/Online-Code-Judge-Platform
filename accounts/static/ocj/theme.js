// The colour theme, on every page including Django's admin (it replaces admin/js/theme.js).
// Load it in <head> without "defer": the theme is set before anything is drawn, so the page never flashes.
//
// Every visitor starts with the light theme, whatever their device uses. The moon and the sun save a choice.
(function () {
  "use strict";
  var root = document.documentElement;

  function saved() {
    var choice = null;
    try { choice = localStorage.getItem("theme"); } catch (error) { /* storage is blocked: start light */ }
    return choice === "dark" ? "dark" : "light";
  }

  function show(choice) {
    root.dataset.theme = choice;
    document.querySelectorAll("[data-theme-choice]").forEach(function (button) {
      button.setAttribute("aria-pressed", String(button.dataset.themeChoice === choice));
    });
  }

  function choose(choice) {
    try { localStorage.setItem("theme", choice); } catch (error) { /* not saved, but still shown on this page */ }
    show(choice);
  }

  show(saved());
  document.addEventListener("DOMContentLoaded", function () {
    show(root.dataset.theme);
    document.querySelectorAll("[data-theme-choice]").forEach(function (button) {
      button.addEventListener("click", function () { choose(button.dataset.themeChoice); });
    });
  });
  // The choice was changed in another tab.
  window.addEventListener("storage", function (event) {
    if (event.key === "theme" || event.key === null) { show(saved()); }
  });
})();
