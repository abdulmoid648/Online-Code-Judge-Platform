"use strict";
// Shows the statement as students will see it. The server renders and sanitizes it, exactly as in the solve view.
{
  const button = document.getElementById("preview-button");
  const box = document.getElementById("preview");
  const form = button.closest("form");

  button.hidden = false;
  button.addEventListener("click", async () => {
    const body = new FormData();
    body.append("text", document.getElementById("id_statement").value);
    const headers = { "X-CSRFToken": form.querySelector("[name=csrfmiddlewaretoken]").value };
    const response = await fetch(form.dataset.previewUrl, { method: "POST", credentials: "same-origin", headers, body });
    if (response.ok) { box.innerHTML = (await response.json()).html || "<p>Nothing to show yet.</p>"; } else { box.textContent = "The preview could not be loaded."; }
  });
}
