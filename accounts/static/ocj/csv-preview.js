"use strict";
// Shows the first rows of the chosen CSV before it is sent. The server still checks every row.
{
  const input = document.getElementById("id_file");
  const box = document.getElementById("csv-preview");
  const SHOWN = 5;

  // One line into cells: commas split, "quoted, text" stays together, "" is a quote.
  const cells = (line) => [...line.matchAll(/(?:^|,)(?:"((?:[^"]|"")*)"|([^,]*))/g)]
    .map((match) => (match[1] === undefined ? match[2] : match[1].replaceAll('""', '"')).trim());
  const element = (tag, text) => Object.assign(document.createElement(tag), { textContent: text });

  input.addEventListener("change", async () => {
    box.replaceChildren();
    const file = input.files[0];
    if (!file) { return; }
    const lines = (await file.text()).replace(/^\uFEFF/, "").split(/\r?\n/).filter((line) => line.trim());
    if (lines.length < 2) { box.append(element("p", "This file has no student rows.")); return; }
    const [head, ...rows] = lines.map(cells);
    const missing = ["email", "first_name", "last_name"].filter((name) => !head.includes(name));
    const note = missing.length ? `Missing column: ${missing.join(", ")}.`
      : `${rows.length} row${rows.length === 1 ? "" : "s"} found. Showing the first ${Math.min(SHOWN, rows.length)}.`;
    const table = document.createElement("table");
    const row = (tag, values) => { const tr = document.createElement("tr"); tr.append(...values.map((v) => element(tag, v))); return tr; };
    const thead = table.createTHead();
    thead.append(row("th", head));
    table.createTBody().append(...rows.slice(0, SHOWN).map((values) => row("td", values)));
    const wrap = document.createElement("div");
    wrap.className = "table-wrap";
    wrap.append(table);
    box.append(element("p", note), wrap);
  });
}
