const state = {
  layout: null,
  motifs: [], // { id, dataUrl, image, path, name }
  slots: Array(12).fill(null), // Array of motif IDs or null
  activeMotifId: null,
  image: null, // Legacy: used for "fill all" mode if only one image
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

function showEmptySlot(x, y, width, height) {
  context.fillStyle = "#f0f2ed";
  context.fillRect(x, y, width, height);
  context.strokeStyle = "#d4d9d0";
  context.setLineDash([3, 4]);
  context.strokeRect(x + 2, y + 2, width - 4, height - 4);
  context.setLineDash([]);
  context.fillStyle = "#a8b19f";
  context.font = "11px sans-serif";
  context.textAlign = "center";
  context.fillText("LEER", x + width / 2, y + height / 2 + 4);
}

function drawPreview() {
  if (!state.layout) return;
  const layout = state.layout;
  const scale = canvas.width / layout.sheet_width_mm;
  context.clearRect(0, 0, canvas.width, canvas.height);
  
  // Background
  context.fillStyle = "#f7f7f3";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = "#eaede7";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = "#fafaf7";
  context.fillRect(1, 1, canvas.width - 2, canvas.height - 2);

  for (let row = 0; row < layout.rows; row++) {
    for (let column = 0; column < layout.columns; column++) {
      const slotIndex = row * layout.columns + column;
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

      const motifId = state.slots[slotIndex];
      const motif = state.motifs.find(m => m.id === motifId);
      
      // If we have a specific motif for this slot
      if (motifId !== "none" && motif && motif.image) {
        context.drawImage(motif.image, x, y, width, height);
      } 
      // Fallback: If no specific assignment (and not explicitly empty)
      // If only one motif exists, use it for all.
      // If multiple exist but no assignment, maybe show nothing or first?
      // The user wants: "standart ist (wenn man nur 1 datei auswählt) einfach auf alle drauf"
      else if (motifId !== "none" && !motifId && state.motifs.length > 0) {
        // If all slots are null, and we have motifs, use the first one as default
        if (state.slots.every(s => s === null)) {
            if (state.motifs[0].image) {
                context.drawImage(state.motifs[0].image, x, y, width, height);
            }
        } else {
            // Some slots are assigned, this one is null -> show empty
            showEmptySlot(x, y, width, height);
        }
      }
      else {
        showEmptySlot(x, y, width, height);
      }
      
      context.restore();
      
      // Slot border
      context.strokeStyle = "#ccd1c9";
      context.lineWidth = 0.7;
      context.strokeRect(x, y, width, height);

      // Hover effect indicator (optional, but let's keep it clean)
    }
  }
}

function updatePalette() {
  const container = $("motif-palette");
  if (state.motifs.length === 0) {
    container.innerHTML = '<div class="palette-empty">Noch keine Motive geladen</div>';
    return;
  }
  
  container.innerHTML = '';
  
  // Brush for "Empty"
  const emptyItem = document.createElement("div");
  emptyItem.className = `palette-item ${state.activeMotifId === "empty" ? 'active' : ''}`;
  emptyItem.title = "Etikett leeren (Radiergummi)";
  emptyItem.style.display = "flex";
  emptyItem.style.alignItems = "center";
  emptyItem.style.justifyContent = "center";
  emptyItem.innerHTML = '<span style="font-size: 20px; color: #646d77;">⌫</span>';
  emptyItem.onclick = () => {
    state.activeMotifId = state.activeMotifId === "empty" ? null : "empty";
    updatePalette();
  };
  container.appendChild(emptyItem);

  state.motifs.forEach(motif => {
    const item = document.createElement("div");
    item.className = `palette-item ${state.activeMotifId === motif.id ? 'active' : ''}`;
    item.dataset.id = motif.id;
    item.title = motif.name;
    
    const img = document.createElement("img");
    img.src = motif.dataUrl;
    item.appendChild(img);
    
    const removeBtn = document.createElement("button");
    removeBtn.className = "remove-btn";
    removeBtn.innerHTML = "&times;";
    removeBtn.onclick = (e) => {
      e.stopPropagation();
      removeMotif(motif.id);
    };
    item.appendChild(removeBtn);
    
    item.onclick = () => {
      state.activeMotifId = state.activeMotifId === motif.id ? null : motif.id;
      updatePalette();
    };
    
    container.appendChild(item);
  });
}

function removeMotif(id) {
  state.motifs = state.motifs.filter(m => m.id !== id);
  // Clear slots using this motif
  state.slots = state.slots.map(s => s === id ? null : s);
  if (state.activeMotifId === id) state.activeMotifId = null;
  updatePalette();
  drawPreview();
  renderTrays();
}

async function addMotif(xcfOnly = false, allowMultiple = true) {
  try {
    const result = await window.pywebview.api.choose_motif(xcfOnly, allowMultiple);
    if (result.cancelled) return;
    
    const items = allowMultiple ? result.results : [result.results];
    
    for (const item of items) {
      const img = new Image();
      await new Promise((resolve, reject) => {
        img.onload = resolve;
        img.onerror = () => reject(new Error(`Das Vorschaubild für "${item.name}" konnte nicht dekodiert werden.`));
        img.src = item.dataUrl;
      });

      const motifId = Date.now().toString() + Math.random().toString(36).substr(2, 5);
      const newMotif = {
        id: motifId,
        dataUrl: item.dataUrl,
        image: img,
        path: item.path,
        name: item.name,
        size: item.size
      };
      
      state.motifs.push(newMotif);
      state.activeMotifId = motifId;
    }
    
    updatePalette();
    drawPreview();
    renderTrays();
    showToast(items.length > 1 ? `${items.length} Motive hinzugefügt.` : `Motiv "${items[0].name}" hinzugefügt.`);
  } catch (error) {
    showToast(error.message || String(error), true);
  }
}

// Coordinate to Slot mapping
canvas.addEventListener("click", (event) => {
  if (!state.layout) return;
  
  const rect = canvas.getBoundingClientRect();
  const scale = canvas.width / rect.width;
  const clickX = (event.clientX - rect.left) * scale;
  const clickY = (event.clientY - rect.top) * scale;
  
  const layout = state.layout;
  const mmScale = canvas.width / layout.sheet_width_mm;
  
  for (let row = 0; row < layout.rows; row++) {
    for (let column = 0; column < layout.columns; column++) {
      const slotIndex = row * layout.columns + column;
      const xMm = layout.left_mm + column * (layout.label_width_mm + layout.horizontal_gap_mm) + layout.offset_x_mm;
      const yMm = layout.top_mm + row * (layout.label_height_mm + layout.vertical_gap_mm) + layout.offset_y_mm;
      const x = xMm * mmScale;
      const y = yMm * mmScale;
      const width = layout.label_width_mm * mmScale;
      const height = layout.label_height_mm * mmScale;
      
      if (clickX >= x && clickX <= x + width && clickY >= y && clickY <= y + height) {
        // Toggle or assign
        if (state.activeMotifId === "empty") {
          state.slots[slotIndex] = "none"; // Explicitly empty
        } else if (state.activeMotifId) {
          state.slots[slotIndex] = state.activeMotifId;
        } else {
          // No active motif: if already set, maybe clear it? 
          // User said "man kann auch nichts auswählen dann kann man einfach ein leeres etikett machen"
          state.slots[slotIndex] = null; 
        }
        drawPreview();
        return;
      }
    }
  }
});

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
  $("print-button").disabled = state.motifs.length === 0;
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
  await addMotif(xcfOnly);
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
    
    // Prepare slots data for backend
    // If only one motif and slots are empty, use that one for all
    let slotsToSend = [...state.slots];
    if (state.motifs.length === 1 && slotsToSend.every(s => s === null)) {
      slotsToSend.fill(state.motifs[0].id);
    }
    // Convert "none" to null for backend (which should treat None as empty)
    slotsToSend = slotsToSend.map(s => s === "none" ? null : s);
    
    const motifData = state.motifs.map(m => ({
      id: m.id,
      path: m.path
    }));
    
    const result = await window.pywebview.api.print_sheet(
      printerId, 
      testPrint, 
      trayValue, 
      sides, 
      motifData, 
      slotsToSend
    );
    showToast(`${result.testPrint ? "Testbogen" : "Etikettenbogen"} an ${result.printer} gesendet.`);
  } catch (error) {
    showToast(error.message || String(error), true);
  } finally {
    button.disabled = state.motifs.length === 0 && !testPrint;
    if (testPrint && state.printers.length) $("test-button").disabled = false;
  }
}

let updateData = null;

async function checkUpdates(manual = false) {
  const dot = $("status-dot");
  const text = $("status-text");
  const refreshBtn = $("refresh-update-btn");
  
  if (refreshBtn) refreshBtn.classList.add("spinning");
  
  try {
    const result = await window.pywebview.api.check_updates();
    if (result.status === "available") {
      updateData = result;
      dot.className = "status-dot yellow";
      text.innerHTML = `v${result.latest_version} verfügbar! <a class="update-link" id="open-update-modal-link">Jetzt laden</a>`;
      
      // Link Event Listener
      document.getElementById("open-update-modal-link").onclick = (e) => {
          e.preventDefault();
          showUpdateModal(result);
      };

      if (!manual && state.lastIgnoredVersion !== result.latest_version) {
        showUpdateModal(result);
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

function showUpdateModal(result) {
    $("curr-v").textContent = state.version;
    $("new-v").textContent = result.latest_version;
    $("update-modal").classList.remove("hidden");
}

$("update-later-btn").onclick = () => {
    $("update-modal").classList.add("hidden");
    state.lastIgnoredVersion = updateData.latest_version;
    $("status-dot").className = "status-dot grey";
    $("status-text").textContent = "Neuere Version verfügbar!!";
};

$("update-now-btn").onclick = async () => {
    if (!updateData || !updateData.download_url) {
        showToast("Kein direkter Download-Link verfügbar. Bitte manuell laden.", true);
        return;
    }
    
    $("update-modal").classList.add("hidden");
    $("loading-overlay").classList.remove("hidden");
    
    try {
        const success = await window.pywebview.api.perform_update(updateData.download_url);
        if (!success) {
            $("loading-overlay").classList.add("hidden");
            showToast("Update-Download fehlgeschlagen.", true);
        }
    } catch (error) {
        $("loading-overlay").classList.add("hidden");
        showToast("Fehler beim Update: " + error, true);
    }
};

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
    // Automatischer Import-Dialog für XCF-Dateien bei Start
    setTimeout(() => addMotif(true, true), 500);
  } catch (error) {
    showToast(error.message || String(error), true);
  }
});

$("choose-button").addEventListener("click", () => selectMotif(true));
$("add-motif-btn").addEventListener("click", () => addMotif(true));
$("clear-brush-btn").addEventListener("click", () => {
  state.activeMotifId = null;
  updatePalette();
});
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
