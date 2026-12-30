"use strict";
// Extras for the administrator sign-in page. Without this script the form still works as a plain POST.
{
  const form = document.getElementById("login-form");
  const password = document.getElementById("id_password");
  const reveal = document.getElementById("toggle-password");
  const submit = form.querySelector("button[type=submit]");
  const label = submit.querySelector(".submit-label");
  const idleText = label.textContent;

  const showPassword = (visible) => {
    password.type = visible ? "text" : "password";
    reveal.setAttribute("aria-pressed", String(visible));
  };
  const setBusy = (busy) => {
    submit.disabled = busy;
    submit.setAttribute("aria-busy", String(busy));
    label.textContent = busy ? submit.dataset.busyText : idleText;
  };

  reveal.hidden = false;
  reveal.addEventListener("click", () => showPassword(password.type === "password"));

  // Fires only after the browser's own checks pass, so the button never locks on an empty form.
  form.addEventListener("submit", () => {
    showPassword(false);
    setBusy(true);
  });
  // Coming back with the Back button can restore the page exactly as it was left.
  window.addEventListener("pageshow", () => setBusy(false));
}
