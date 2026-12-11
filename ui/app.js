const state = {
  layout: null,
  image: null,
  imageSize: null,
  printers: [],
  selectedPrinter: null,
  selectedSides: "one-sided",
  toastTimer: null,
  lastIgnoredVersion: null,
  version: "1.0.0"
};

const $ = (id) => document.getElementById(id);
const canvas = $("sheet-preview");
const context = canvas.getContext("2d");

function showToast(message, error = false) {
  const toast = $("toast");
  toast.textContent = message;
  toast.classList.toggle("error", error);
  toast.classList.add("visible");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => toast.classList.remove("visible"), 3600);
}

function drawPreview() {
  if (!state.layout) return;
  const layout = state.layout;
  const scale = canvas.width / layout.sheet_width_mm;
  context.clearRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = "#f7f7f3";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = "#eaede7";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = "#fafaf7";
  context.fillRect(1, 1, canvas.width - 2, canvas.height - 2);

  for (let row = 0; row < layout.rows; row++) {
    for (let column = 0; column < layout.columns; column++) {
      const xMm = layout.left_mm + column * (layout.label_width_mm + layout.horizontal_gap_mm) + layout.offset_x_mm;
      const yMm = layout.top_mm + row * (layout.label_height_mm + layout.vertical_gap_mm) + layout.offset_y_mm;
      const x = xMm * scale;
      const y = yMm * scale;
      const width = layout.label_width_mm * scale;
      const height = layout.label_height_mm * scale;
      context.save();
      context.beginPath();
      context.rect(x, y, width, height);
      context.clip();
      if (state.image) {
        context.drawImage(state.image, x, y, width, height);
      } else {
        context.fillStyle = "#f0f2ed";
        context.fillRect(x, y, width, height);
        context.strokeStyle = "#d4d9d0";
        context.setLineDash([3, 4]);
        context.strokeRect(x + 2, y + 2, width - 4, height - 4);
        context.setLineDash([]);
        context.fillStyle = "#a8b19f";
        context.font = "11px sans-serif";
        context.textAlign = "center";
        context.fillText("MOTIV", x + width / 2, y + height / 2 + 4);
      }
      context.restore();
      context.strokeStyle = "#ccd1c9";
      context.lineWidth = .7;
      context.strokeRect(x, y, width, height);
    }
  }
}

function renderPrinters(printers, preferred = null) {
  state.printers = printers || [];
  const select = $("printer-select");
  select.replaceChildren();
  for (const printer of state.printers) {
    const option = document.createElement("option");
    option.value = printer.id;
    option.textContent = printer.name;
    select.append(option);
  }
  const selected = preferred || state.selectedPrinter || (state.printers[0] && state.printers[0].id);
  if (selected && state.printers.some((printer) => printer.id === selected)) {
    select.value = selected;
    state.selectedPrinter = selected;
  } else {
    state.selectedPrinter = null;
  }
  renderTrays();
}

function renderTrays() {
  const printer = state.printers.find((item) => item.id === $("printer-select").value);
  const wrap = $("tray-wrap");
  const select = $("tray-select");
  select.replaceChildren();
  const message = $("printer-message");
  message.classList.remove("error");
  if (!printer) {
    wrap.classList.add("hidden");
    message.textContent = "Kein Drucker erkannt. Prüfe die lokale Druckerinstallation.";
    message.classList.add("error");
    $("print-button").disabled = true;
    $("test-button").disabled = true;
    return;
  }
  $("test-button").disabled = false;
  $("print-button").disabled = !state.image;
  if (printer.trays && printer.trays.length) {
    for (const tray of printer.trays) {
      const option = document.createElement("option");
      option.value = String(tray.value);
      option.textContent = tray.name;
      select.append(option);
    }
    if (printer.selected_tray !== null && printer.selected_tray !== undefined) {
      select.value = String(printer.selected_tray);
    }
    wrap.classList.remove("hidden");
  } else {
    wrap.classList.add("hidden");
  }
  renderSides(printer);
  updatePrinterMessage(printer);
}

function updatePrinterMessage(printer) {
  const message = $("printer-message");
  const tray = printer.trays && printer.trays.find((item) => String(item.value) === $("tray-select").value);
  const sideName = $("sides-select").value === "one-sided" ? "Simplex" : "Duplex";
  if (printer.settings_error) {
    message.textContent = `Druckeroptionen konnten nicht vollständig gelesen werden; Treiber meldet: ${printer.settings_error}`;
    message.classList.add("error");
    return;
  }
  message.classList.remove("error");
  if (printer.platform === "windows") {
    const source = tray ? `Papierfach „${tray.name}“` : "Treiber-Standardfach";
    message.textContent = `${sideName}, A4 und ${source} werden direkt an den Windows-Druckertreiber übergeben.`;
  } else {
    const source = tray ? `Papierfach „${tray.name}“` : "Standardfach";
    message.textContent = `${sideName}, A4 und ${source} werden an CUPS übergeben.`;
  }
}

function renderSides(printer) {
  const select = $("sides-select");
  select.replaceChildren();
  const values = printer.sides_options || ["one-sided"];
  const names = {
    "one-sided": "Simplex (kein Duplex)",
    "two-sided-long-edge": "Duplex (lange Kante)",
    "two-sided-short-edge": "Duplex (kurze Kante)"
  };
  for (const value of values) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = names[value] || value;
    select.append(option);
  }
  state.selectedSides = values.includes(state.selectedSides) ? state.selectedSides : "one-sided";
  if (!values.includes(state.selectedSides)) state.selectedSides = values[0] || "one-sided";
  select.value = state.selectedSides;
}

async function selectMotif(xcfOnly = false) {
  try {
    const result = await window.pywebview.api.choose_motif(xcfOnly);
    if (result.cancelled) return;
    const img = new Image();
    await new Promise((resolve, reject) => {
      img.onload = resolve;
      img.onerror = () => reject(new Error("Das Vorschaubild konnte nicht dekodiert werden."));
      img.src = result.dataUrl;
    });
    if (!img.naturalWidth || !img.naturalHeight) {
      throw new Error("Das Motiv enthält kein anzeigbares Bild.");
    }
    state.image = img;
    state.imageSize = result.size;
    $("file-info").classList.remove("hidden");
    $("file-name").textContent = result.path.split(/[\\/]/).pop();
    $("file-size").textContent = `${result.size[0]} × ${result.size[1]} px`;
    $("file-type").textContent = result.path.split(".").pop().toUpperCase();
    $("picker-title").textContent = "Anderes Motiv wählen";
    $("preview-status").textContent = "Motiv geladen · wird auf alle 12 Etiketten verteilt.";
    renderTrays();
    drawPreview();
  } catch (error) {
    $("preview-status").textContent = "Motiv konnte nicht geladen werden.";
    showToast(error.message || String(error), true);
  }
}

let updateTimer;
async function saveOffsets() {
  const x = Number($("offset-x").value);
  const y = Number($("offset-y").value);
  if (!Number.isFinite(x) || !Number.isFinite(y)) {
    showToast("Bitte gültige Versatzwerte eingeben.", true);
    return;
  }
  try {
    state.layout = await window.pywebview.api.set_layout({ offset_x_mm: x, offset_y_mm: y });
    drawPreview();
  } catch (error) {
    showToast(error.message || String(error), true);
    $("offset-x").value = state.layout.offset_x_mm.toFixed(1);
    $("offset-y").value = state.layout.offset_y_mm.toFixed(1);
  }
}

async function startPrint(testPrint) {
  const button = testPrint ? $("test-button") : $("print-button");
  button.disabled = true;
  try {
    const printerId = $("printer-select").value || null;
    const trayValue = $("tray-select").value || null;
    const sides = $("sides-select").value || "one-sided";
    const result = await window.pywebview.api.print_sheet(printerId, testPrint, trayValue, sides);
    showToast(`${result.testPrint ? "Testbogen" : "Etikettenbogen"} an ${result.printer} gesendet.`);
  } catch (error) {
    showToast(error.message || String(error), true);
  } finally {
    button.disabled = !state.image && !testPrint;
    if (testPrint && state.printers.length) $("test-button").disabled = false;
  }
}

async function checkUpdates(manual = false) {
  const dot = $("status-dot");
  const text = $("status-text");
  const refreshBtn = $("refresh-update-btn");
  
  if (refreshBtn) refreshBtn.classList.add("spinning");
  
  try {
    const result = await window.pywebview.api.check_updates();
    if (result.status === "available") {
      dot.className = "status-dot yellow";
      text.innerHTML = `v${result.latest_version} verfügbar! <a href="${result.url}" target="_blank" class="update-link">Jetzt laden</a>`;
      if (!manual && state.lastIgnoredVersion !== result.latest_version) {
        const wantsUpdate = await window.confirm(`Eine neue Version (v${result.latest_version}) ist verfügbar. Jetzt herunterladen?`);
        if (!wantsUpdate) {
          state.lastIgnoredVersion = result.latest_version;
          dot.className = "status-dot grey";
          text.textContent = "Neuere Version verfügbar!!";
        }
      }
    } else if (result.status === "up_to_date") {
      dot.className = "status-dot green";
      text.textContent = "Am neuesten Stand";
    } else {
      dot.className = "status-dot red";
      text.textContent = "Offline";
    }
  } catch (error) {
    dot.className = "status-dot red";
    text.textContent = "Offline";
  } finally {
    if (refreshBtn) refreshBtn.classList.remove("spinning");
  }
}

window.addEventListener("pywebviewready", async () => {
  try {
    const initial = await window.pywebview.api.get_initial_state();
    state.layout = initial.layout;
    state.printers = initial.printers;
    state.selectedPrinter = initial.selectedPrinter;
    state.version = initial.version;
    $("offset-x").value = initial.layout.offset_x_mm.toFixed(1);
    $("offset-y").value = initial.layout.offset_y_mm.toFixed(1);
    $("version-tag").textContent = `v${state.version}`;
    renderPrinters(initial.printers, initial.selectedPrinter);
    if (initial.message) showToast(initial.message);
    drawPreview();
    checkUpdates(false);
    await selectMotif(true);
  } catch (error) {
    showToast(error.message || String(error), true);
  }
});

$("choose-button").addEventListener("click", () => selectMotif(false));
$("manual-update").addEventListener("click", () => checkUpdates(true));
$("refresh-update-btn").addEventListener("click", () => checkUpdates(true));
$("offset-x").addEventListener("input", () => { clearTimeout(updateTimer); updateTimer = setTimeout(saveOffsets, 200); });
$("offset-y").addEventListener("input", () => { clearTimeout(updateTimer); updateTimer = setTimeout(saveOffsets, 200); });
$("printer-select").addEventListener("change", (event) => {
  state.selectedPrinter = event.target.value;
  state.selectedSides = "one-sided";
  renderTrays();
});
$("tray-select").addEventListener("change", () => {
  const printer = state.printers.find((item) => item.id === $("printer-select").value);
  const tray = printer && printer.trays.find((item) => String(item.value) === $("tray-select").value);
  if (printer && tray) printer.selected_tray = tray.value;
  if (printer) updatePrinterMessage(printer);
});
$("sides-select").addEventListener("change", (event) => {
  state.selectedSides = event.target.value;
  const printer = state.printers.find((item) => item.id === $("printer-select").value);
  if (printer) updatePrinterMessage(printer);
});
$("refresh-printers").addEventListener("click", async () => {
  try {
    renderPrinters(await window.pywebview.api.refresh_printers(), state.selectedPrinter);
    showToast("Druckerliste aktualisiert.");
  } catch (error) {
    showToast(error.message || String(error), true);
  }
});
$("test-button").addEventListener("click", () => startPrint(true));
$("print-button").addEventListener("click", () => startPrint(false));
