// The three theme buttons. Django's admin/js/theme.js applies the saved choice before the page is drawn;
// this file only marks the current one and saves a new one, under the same name.
(function () {
  "use strict";
  var root = document.documentElement;
  var buttons = document.querySelectorAll("[data-theme-choice]");

  function mark() {
    buttons.forEach(function (button) {
      button.setAttribute("aria-pressed", String(button.dataset.themeChoice === root.dataset.theme));
    });
  }

  buttons.forEach(function (button) {
    button.addEventListener("click", function () {
      root.dataset.theme = button.dataset.themeChoice;
      try { localStorage.setItem("theme", button.dataset.themeChoice); } catch (error) { /* private window: not saved */ }
      mark();
    });
  });
  mark();
})();
