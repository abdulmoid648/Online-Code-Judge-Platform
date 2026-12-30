// The colour theme, on every page including Django's admin (it replaces admin/js/theme.js).
// Load it in <head> without "defer": the theme is set before anything is drawn, so the page never flashes.
//
// Only "light" and "dark" are saved. Without a saved choice the theme is "auto": tokens.css then follows the
// device through prefers-color-scheme, also when the device changes while the page is open.
(function () {
  "use strict";
  var root = document.documentElement;

  function saved() {
    var choice = null;
    try { choice = localStorage.getItem("theme"); } catch (error) { /* storage is blocked: follow the device */ }
    return choice === "light" || choice === "dark" ? choice : "auto";
  }

  function show(choice) {
    root.dataset.theme = choice;
    document.querySelectorAll("[data-theme-choice]").forEach(function (button) {
      button.setAttribute("aria-pressed", String(button.dataset.themeChoice === choice));
    });
  }

  function choose(choice) {
    try {
      if (choice === "auto") { localStorage.removeItem("theme"); } else { localStorage.setItem("theme", choice); }
    } catch (error) { /* not saved, but still shown on this page */ }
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
