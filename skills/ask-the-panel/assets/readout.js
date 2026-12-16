(() => {
  const tabs = document.querySelector("#tabs");
  const buttons = [...tabs.querySelectorAll("button")];
  const filter = document.querySelector("#segment-filter");

  function activate(button) {
    for (const item of buttons) {
      const selected = item === button;
      item.setAttribute("aria-selected", String(selected));
      item.tabIndex = selected ? 0 : -1;
      document.getElementById(item.getAttribute("aria-controls")).hidden = !selected;
    }
  }

  for (const button of buttons) {
    const pane = document.getElementById(button.getAttribute("aria-controls"));
    pane.setAttribute("role", "tabpanel");
    button.addEventListener("click", () => activate(button));
  }
  tabs.addEventListener("keydown", event => {
    const index = buttons.indexOf(event.target);
    if (index < 0) return;
    const keys = {
      ArrowRight: (index + 1) % buttons.length,
      ArrowLeft: (index + buttons.length - 1) % buttons.length,
      Home: 0,
      End: buttons.length - 1,
    };
    if (!Object.hasOwn(keys, event.key)) return;
    event.preventDefault();
    activate(buttons[keys[event.key]]);
    buttons[keys[event.key]].focus();
  });

  filter.addEventListener("change", () => {
    const selected = filter.value;
    // Keep the verdict and report data on the same selected scope.
    for (const item of document.querySelectorAll("[data-scope]")) {
      item.hidden = item.dataset.scope !== selected;
    }
    for (const container of document.querySelectorAll("[data-filter-list]")) {
      const items = [...container.querySelectorAll("[data-segment]")];
      for (const item of items) {
        item.hidden = Boolean(selected && item.dataset.segment !== selected);
      }
      const empty = container.querySelector("[data-empty]");
      if (empty) empty.hidden = items.some(item => !item.hidden);
    }
  });
  if (filter.options.length > 1) {
    document.querySelector("#segment-controls").hidden = false;
    filter.dispatchEvent(new Event("change"));
  }

  const download = document.querySelector("#download");
  const downloadCsv = document.querySelector("#download-csv");
  const raw = document.querySelector("#readout-data").textContent;

  function saveFile(name, content, type) {
    const url = URL.createObjectURL(new Blob([content], { type }));
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function csvCell(value) {
    let text = String(value ?? "");
    if (/^\s*[=+@-]|^[\r\n\t]/.test(text)) text = "'" + text;
    return '"' + text.replaceAll('"', '""') + '"';
  }

  download.addEventListener("click", () => saveFile("ask-the-panel-summary.json", raw, "application/json"));
  downloadCsv.addEventListener("click", () => {
    const { panelists, follow_ups } = JSON.parse(raw);
    const rows = [["Panelist", "Segment", "Stance", "Reaction", "Objection", "Question", "Answer"]];
    for (const row of panelists) {
      rows.push([row.display_name, row.segment_name, row.stance, row.reaction, row.objection, "", ""]);
    }
    for (const interview of follow_ups) {
      for (const turn of interview.turns) {
        rows.push([interview.display_name, interview.segment_name, "", "", "", turn.question, turn.answer]);
      }
    }
    saveFile("ask-the-panel-responses.csv", rows.map(row => row.map(csvCell).join(",")).join("\r\n"), "text/csv");
  });
  download.hidden = false;
  downloadCsv.hidden = false;
  tabs.hidden = false;
  activate(buttons[0]);
})();
