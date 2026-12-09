(function () {
  "use strict";

  var root = document.querySelector("[data-qw]");
  if (!root) return;
  var form = root.querySelector("[data-qw-form]");
  var panels = Array.prototype.slice.call(root.querySelectorAll("[data-qw-panel]"));
  var stepLabel = root.querySelector("[data-qw-step-label]");
  var bar = root.querySelector("[data-qw-bar]");
  var back = root.querySelector("[data-qw-back]");
  var next = root.querySelector("[data-qw-next]");
  var saved = root.querySelector("[data-qw-saved]");
  var previewTarget = root.querySelector("[data-qw-preview-target]");
  var previewUrl = form ? form.getAttribute("data-preview-url") : "";
  var previewTimer = null;
  var previewController = null;
  var previewObjectUrl = null;
  var current = 1;
  var startStep = parseInt(root.getAttribute("data-start-step") || "1", 10);
  if (isNaN(startStep) || startStep < 1) startStep = 1;
  var total = panels.length;
  var DRAFT_KEY = root.getAttribute("data-draft-key") || "rrs-invoice-wizard-draft";
  var AMINIA_MODE = false;
  try {
    AMINIA_MODE = new URLSearchParams(window.location.search).get("aminia") === "1";
  } catch (error) {
    AMINIA_MODE = false;
  }

  function money(value) {
    var number = Number(value) || 0;
    return number.toLocaleString("fr-FR", {
      style: "currency",
      currency: "EUR",
      minimumFractionDigits: 2
    });
  }

  function numberValue(input) {
    if (!input) return 0;
    var raw = String(input.value || "").replace(/\s/g, "").replace(",", ".");
    var value = parseFloat(raw);
    return isNaN(value) ? 0 : value;
  }

  function visibleRows() {
    return Array.prototype.slice.call(root.querySelectorAll(".invoice-line-row")).filter(function (row) {
      return !row.hidden;
    });
  }

  function lineData(row) {
    var desc = row.querySelector('[name$="-description"]');
    var qty = row.querySelector('input[name$="-quantity"]');
    var price = row.querySelector('input[name$="-unit_price"]');
    var vat = row.querySelector('input[name$="-vat_rate"]');
    return {
      description: desc ? desc.value.trim() : "",
      quantity: numberValue(qty),
      price: numberValue(price),
      vat: numberValue(vat)
    };
  }

  function totals() {
    var ht = 0;
    var vat = 0;
    visibleRows().forEach(function (row) {
      var line = lineData(row);
      var lineHt = line.quantity * line.price;
      ht += lineHt;
      vat += lineHt * line.vat / 100;
    });
    return { ht: ht, vat: vat, ttc: ht + vat };
  }

  function dateField() {
    return root.querySelector("#id_due_date") || root.querySelector("#id_valid_until");
  }

  function stepValid(step) {
    if (step === 1) {
      var name = root.querySelector("#id_client_name");
      return !!(name && name.value.trim());
    }
    if (step === 2) {
      var date = dateField();
      return !!(date && date.value);
    }
    if (step === 3) {
      return visibleRows().some(function (row) {
        var line = lineData(row);
        return line.description && line.quantity > 0;
      });
    }
    return true;
  }

  function refreshNav() {
    stepLabel.textContent = String(current);
    bar.style.width = Math.round((current / total) * 100) + "%";
    back.hidden = current === 1;
    next.hidden = current === total;
    next.disabled = !stepValid(current);
    next.setAttribute("aria-disabled", next.disabled ? "true" : "false");
    next.textContent = current === total - 1 ? "Vérifier →" : "Suivant →";
  }

  function show(step) {
    current = Math.max(1, Math.min(total, step));
    panels.forEach(function (panel) {
      panel.hidden = Number(panel.getAttribute("data-qw-panel")) !== current;
    });
    root.classList.remove("is-preview-open");
    refreshNav();
    paintPreview();
    root.querySelector(".qw-left").scrollTop = 0;
  }

  function updateTotals() {
    var sum = totals();
    root.querySelectorAll("[data-preview-ht]").forEach(function (el) { el.textContent = money(sum.ht); });
    root.querySelectorAll("[data-preview-vat]").forEach(function (el) { el.textContent = money(sum.vat); });
    root.querySelectorAll("[data-preview-ttc]").forEach(function (el) { el.textContent = money(sum.ttc); });
  }

  function paintPreview() {
    var clientName = root.querySelector("#id_client_name");
    var clientSiren = root.querySelector("#id_client_siren");
    var clientTva = root.querySelector("#id_client_tva_intra");
    var previewClient = root.querySelector("[data-pv-client]");
    var previewMeta = root.querySelector("[data-pv-client-meta]");
    if (previewClient) previewClient.textContent = clientName && clientName.value.trim() || "Client";
    if (previewMeta) {
      var meta = [];
      if (clientSiren && clientSiren.value.trim()) meta.push("SIREN " + clientSiren.value.trim());
      if (clientTva && clientTva.value.trim()) meta.push("TVA " + clientTva.value.trim());
      previewMeta.textContent = meta.join(" · ");
    }

    var body = root.querySelector("[data-pv-lines]");
    if (body) {
      body.textContent = "";
      var rows = visibleRows().filter(function (row) {
        return lineData(row).description;
      });
      if (!rows.length) {
        var empty = document.createElement("tr");
        var cell = document.createElement("td");
        cell.colSpan = 5;
        cell.className = "qw-muted";
        cell.textContent = "Ajoutez une ligne…";
        empty.appendChild(cell);
        body.appendChild(empty);
      } else {
        rows.forEach(function (row) {
          var line = lineData(row);
          var tr = document.createElement("tr");
          [line.description, String(line.quantity), money(line.price), line.vat + " %", money(line.quantity * line.price)].forEach(function (text, index) {
            var td = document.createElement("td");
            td.textContent = text;
            if (index >= 1) td.style.textAlign = "right";
            tr.appendChild(td);
          });
          body.appendChild(tr);
        });
      }
    }

    var due = dateField();
    var pvDue = root.querySelector("[data-pv-due]");
    if (pvDue) {
      if (due && due.value) {
        var parts = due.value.split("-");
        pvDue.textContent = parts.length === 3 ? parts[2] + "/" + parts[1] + "/" + parts[0] : due.value;
      } else {
        pvDue.textContent = "—";
      }
    }

    var note = root.querySelector("[data-qw-note]");
    var pvNote = root.querySelector("[data-pv-note]");
    if (pvNote) pvNote.textContent = note ? note.value.trim() : "";

    var bankToggle = root.querySelector("[data-qw-bank-toggle]");
    var pvBank = root.querySelector("[data-pv-bank]");
    if (pvBank) pvBank.style.display = !bankToggle || bankToggle.checked ? "" : "none";

    updateTotals();
    paintRecap();
    scheduleRealPreview();
  }

  function fitRealPreview() {
    if (!previewTarget) return;
    var width = previewTarget.clientWidth;
    if (!width) return;
    var image = previewTarget.querySelector("img.qw-a4-image");
    if (image) {
      previewTarget.style.height = Math.round((width * 1123) / 794) + "px";
      image.style.width = "100%";
      image.style.height = "auto";
      return;
    }
    var sheet = previewTarget.querySelector(".sheet");
    if (!sheet) return;
    var scale = width / 794;
    sheet.style.width = "794px";
    sheet.style.transform = "scale(" + scale + ")";
    previewTarget.style.height = Math.round(1123 * scale) + "px";
  }

  function loadRealPreview() {
    if (!previewTarget || !previewUrl || !form) return;
    if (previewController) previewController.abort();
    previewController = typeof AbortController !== "undefined" ? new AbortController() : null;
    var isQuote = previewUrl.indexOf("/devis/") !== -1;
    var options = {
      method: "POST",
      body: new FormData(form),
      credentials: "same-origin",
      headers: {
        "X-Requested-With": "XMLHttpRequest"
      }
    };
    if (!isQuote) options.headers["X-Preview-Format"] = "png";
    if (previewController) options.signal = previewController.signal;
    if (isQuote) {
      fetch(previewUrl, options)
        .then(function (response) {
          return response.ok ? response.json() : null;
        })
        .then(function (data) {
          if (data && data.html) {
            previewTarget.innerHTML = data.html;
            fitRealPreview();
          }
        })
        .catch(function (error) {
          if (error && error.name === "AbortError") return;
          if (!previewTarget.querySelector(".sheet")) {
            previewTarget.innerHTML = "<div class='qw-a4-loading'>Aperçu indisponible. Le PDF final reste inchangé.</div>";
          }
        });
      return;
    }
    fetch(previewUrl, options)
      .then(function (response) {
        if (!response.ok) throw new Error("preview");
        return response.blob();
      })
      .then(function (blob) {
        if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
        previewObjectUrl = URL.createObjectURL(blob);
        previewTarget.innerHTML =
          '<img class="qw-a4-image" alt="Aperçu de la facture" src="' +
          previewObjectUrl +
          '">';
        var image = previewTarget.querySelector("img.qw-a4-image");
        if (image) image.onload = fitRealPreview;
        fitRealPreview();
      })
      .catch(function (error) {
        if (error && error.name === "AbortError") return;
        if (!previewTarget.querySelector(".sheet")) {
          previewTarget.innerHTML = "<div class='qw-a4-loading'>Aperçu indisponible. Le PDF final reste inchangé.</div>";
        }
      });
  }

  function scheduleRealPreview() {
    if (!previewTarget || !previewUrl) return;
    if (previewTimer) clearTimeout(previewTimer);
    previewTimer = setTimeout(loadRealPreview, 350);
  }

  function paintRecap() {
    var recap = root.querySelector("[data-qw-recap]");
    if (!recap) return;
    var clientName = root.querySelector("#id_client_name");
    var due = dateField();
    var sum = totals();
    recap.innerHTML = "";
    var dateLabel = root.getAttribute("data-date-label") || "Échéance";
    var pairs = [
      ["Client", clientName && clientName.value.trim() || "À renseigner"],
      [dateLabel, due && due.value || "À renseigner"],
      ["Total HT", money(sum.ht)],
      ["TVA", money(sum.vat)],
      ["Total TTC", money(sum.ttc)]
    ];
    var recurring = root.querySelector("[data-qw-recurring-toggle]");
    if (recurring && recurring.checked) {
      var day = root.querySelector("#qw-recurring-day");
      pairs.push(["Facturation", "Mensuelle le " + ((day && day.value) || "1") + " du mois"]);
    }
    pairs.forEach(function (pair) {
      var p = document.createElement("p");
      var label = document.createElement("span");
      label.textContent = pair[0];
      var value = document.createElement("b");
      value.textContent = pair[1];
      p.appendChild(label);
      p.appendChild(value);
      recap.appendChild(p);
    });
  }

  function setDue(kind) {
    var field = dateField();
    if (!field) return;
    var date = new Date();
    date.setHours(12, 0, 0, 0);
    if (kind === "eom") {
      date = new Date(date.getFullYear(), date.getMonth() + 1, 0, 12);
    } else if (!isNaN(Number(kind))) {
      date.setDate(date.getDate() + Number(kind));
    }
    var pad = function (value) { return (value < 10 ? "0" : "") + value; };
    field.value = date.getFullYear() + "-" + pad(date.getMonth() + 1) + "-" + pad(date.getDate());
    field.dispatchEvent(new Event("input", { bubbles: true }));
    root.querySelectorAll("[data-qw-due]").forEach(function (chip) {
      chip.classList.toggle("is-on", chip.getAttribute("data-qw-due") === kind);
    });
    paintPreview();
  }

  function autosave() {
    try {
      var fields = {};
      ["client_name", "client_siren", "client_tva_intra", "due_date", "valid_until"].forEach(function (name) {
        var el = root.querySelector('[name="' + name + '"]');
        if (el) fields[name] = el.value;
      });
      var lines = visibleRows().map(lineData);
      localStorage.setItem(DRAFT_KEY, JSON.stringify({ step: current, fields: fields, lines: lines, at: Date.now() }));
      saved.textContent = "Brouillon enregistré ✓";
    } catch (error) {
      saved.textContent = "Brouillon local";
    }
  }

  function restoreDraft() {
    try {
      var raw = localStorage.getItem(DRAFT_KEY);
      if (!raw) return;
      var data = JSON.parse(raw);
      if (!data || !data.fields) return;
      Object.keys(data.fields).forEach(function (name) {
        var el = root.querySelector('[name="' + name + '"]');
        if (el && !el.value) el.value = data.fields[name];
      });
      if (data.lines && data.lines.length) {
        var rows = visibleRows();
        data.lines.forEach(function (line, index) {
          var row = rows[index];
          if (!row) return;
          var map = { description: "-description", quantity: "-quantity", price: "-unit_price", vat: "-vat_rate" };
          Object.keys(map).forEach(function (key) {
            var input = row.querySelector('[name$="' + map[key] + '"]');
            if (input && !input.value) input.value = line[key];
          });
        });
      }
    } catch (error) { /* brouillon local illisible */ }
  }

  root.querySelectorAll("[data-qw-due]").forEach(function (chip) {
    chip.addEventListener("click", function () { setDue(chip.getAttribute("data-qw-due")); });
  });

  root.querySelectorAll("[data-client-card]").forEach(function (card) {
    card.addEventListener("click", function () {
      var select = root.querySelector("#id_client");
      var id = card.getAttribute("data-fill-id");
      if (select && id) select.value = id;
      ["name", "siren", "tva", "address"].forEach(function (key) {
        var input = root.querySelector(
          "#id_client_" + (key === "tva" ? "tva_intra" : key)
        );
        var value = card.getAttribute("data-fill-" + key) || "";
        if (input && value) input.value = value;
      });
      paintPreview();
    });
  });

  var clientSelect = root.querySelector("#id_client");
  if (clientSelect) {
    clientSelect.addEventListener("change", function () {
      var option = clientSelect.options[clientSelect.selectedIndex];
      var name = root.querySelector("#id_client_name");
      if (name && option && option.text && !name.value.trim()) name.value = option.text;
      paintPreview();
    });
  }

  form.addEventListener("input", function () { paintPreview(); refreshNav(); });
  form.addEventListener("change", function () { paintPreview(); refreshNav(); });

  next.addEventListener("click", function () {
    if (!stepValid(current)) return;
    autosave();
    show(current + 1);
  });
  back.addEventListener("click", function () { show(current - 1); });

  var bankToggle = root.querySelector("[data-qw-bank-toggle]");
  if (bankToggle) bankToggle.addEventListener("change", paintPreview);

  var recurringToggle = root.querySelector("[data-qw-recurring-toggle]");
  var recurringBox = root.querySelector("[data-qw-recurring]");
  function paintRecurring() {
    if (recurringBox) recurringBox.hidden = !(recurringToggle && recurringToggle.checked);
  }
  if (recurringToggle) recurringToggle.addEventListener("change", paintRecurring);
  paintRecurring();

  root.querySelector("[data-qw-preview]") &&
    root.querySelector("[data-qw-preview]").addEventListener("click", function () {
      root.classList.add("is-preview-open");
      requestAnimationFrame(function () { requestAnimationFrame(fitRealPreview); });
    });
  root.querySelector("[data-qw-preview-close]") &&
    root.querySelector("[data-qw-preview-close]").addEventListener("click", function () {
      root.classList.remove("is-preview-open");
    });

  window.addEventListener("resize", fitRealPreview);

  form.addEventListener("submit", function () { autosave(); });

  if (!AMINIA_MODE) restoreDraft();
  show(startStep);
  paintPreview();
})();
