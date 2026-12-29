// Ask before a form with data-confirm="..." is sent. Kept in a file, not onsubmit="...", so the
// Content-Security-Policy can block every inline event handler.
document.addEventListener("submit", function (event) {
  var message = event.target.getAttribute("data-confirm");
  if (message && !window.confirm(message)) { event.preventDefault(); }
});
