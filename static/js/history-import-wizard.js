/* Import d'historique : wizard unique (dépôt, analyse, vérification, import). */
(function () {
  "use strict";

  var root = document.querySelector("[data-import-wizard]");
  if (!root) return;

  var form = root.querySelector("[data-iw-form]");
  if (!form) return;

  var panels = {};
  root.querySelectorAll("[data-iw-panel]").forEach(function (panel) {
    panels[panel.getAttribute("data-iw-panel")] = panel;
  });

  var stepEls = Array.prototype.slice.call(root.querySelectorAll("[data-iw-step]"));
  var uploadError = root.querySelector("[data-iw-error-upload]");
  var analyzeError = root.querySelector("[data-iw-error-analyze]");
  var reviewError = root.querySelector("[data-iw-error-review]");
  var importError = root.querySelector("[data-iw-error-import]");
  var statusEl = root.querySelector("[data-iw-status]");
  var progressBar = root.querySelector("[data-iw-bar]");
  var progressText = root.querySelector("[data-iw-progress-text]");
  var activityEl = root.querySelector("[data-iw-activity]");
  var summaryEl = root.querySelector("[data-iw-summary]");
  var statsEl = root.querySelector("[data-iw-stats]");
  var docsEl = root.querySelector("[data-iw-docs]");
  var reviewSummary = root.querySelector("[data-iw-review-summary]");
  var reviewNote = root.querySelector("[data-iw-review-note]");
  var confirmBtn = root.querySelector("[data-iw-confirm]");
  var importStatus = root.querySelector("[data-iw-import-status]");
  var doneSummary = root.querySelector("[data-iw-done-summary]");
  var groupsEl = root.querySelector("[data-iw-groups]");
  var linksEl = root.querySelector("[data-iw-links]");
  var batchLink = root.querySelector("[data-iw-batch-link]");

  var state = {
    batch: null,
    processUrl: "",
    importUrl: "",
    batchUrl: "",
    docs: [],
    stats: null,
    attempts: 0,
  };

  function csrfToken() {
    var input = form.querySelector("input[name=csrfmiddlewaretoken]");
    return input ? input.value : "";
  }

  function jsonHeaders() {
    return {
      "X-Requested-With": "XMLHttpRequest",
      "X-CSRFToken": csrfToken(),
    };
  }

  function parseResponse(response) {
    return response
      .json()
      .catch(function () { return {}; })
      .then(function (data) {
        if (!response.ok || data.ok === false) {
          throw new Error(data.error || "Une erreur est survenue. Réessayez.");
        }
        return data;
      });
  }

  function postJson(url) {
    return fetch(url, { method: "POST", headers: jsonHeaders() }).then(parseResponse);
  }

  function make(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function showError(node, message) {
    if (!node) return;
    node.textContent = message || "";
    node.hidden = !message;
  }

  function clearErrors() {
    [uploadError, analyzeError, reviewError, importError].forEach(function (node) {
      if (node) {
        node.hidden = true;
        node.textContent = "";
      }
    });
  }

  function showPanel(name) {
    Object.keys(panels).forEach(function (key) {
      panels[key].hidden = key !== name;
    });
    var order = ["upload", "analyze", "review", "done"];
    var index = order.indexOf(name === "importing" ? "done" : name);
    stepEls.forEach(function (step, position) {
      step.classList.toggle("is-on", position === index);
      step.classList.toggle("is-done", position < index);
    });
    if (window.matchMedia && window.matchMedia("(max-width: 767px)").matches) {
      root.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  function selectedFiles() {
    var total = 0;
    root.querySelectorAll("[data-iw-input]").forEach(function (input) {
      total += input.files ? input.files.length : 0;
    });
    return total;
  }

  function refreshFileSummary() {
    if (!summaryEl) return;
    var total = selectedFiles();
    summaryEl.textContent = total
      ? total + " fichier" + (total > 1 ? "s" : "") + " sélectionné" + (total > 1 ? "s" : "") + "."
      : "Aucun fichier sélectionné.";
  }

  function setAnalysisProgress(processed, total, message) {
    var percent = total ? Math.round((processed / total) * 100) : 0;
    if (progressBar) progressBar.style.width = percent + "%";
    if (progressText) progressText.textContent = processed + " / " + total + " document(s)";
    if (statusEl && message) statusEl.textContent = message;
  }

  function renderActivities(events) {
    if (!activityEl) return;
    activityEl.textContent = "";
    if (!Array.isArray(events) || !events.length) {
      activityEl.appendChild(make("li", "", "Aucune activité pour le moment."));
      return;
    }
    events.forEach(function (event) {
      var item = make("li");
      item.appendChild(make("time", "", event.time || ""));
      var body = make("span");
      body.appendChild(make("b", "", event.label || "Activité"));
      if (event.document) body.appendChild(document.createTextNode(" · " + event.document));
      if (event.detail) body.appendChild(make("small", "", " " + event.detail));
      item.appendChild(body);
      activityEl.appendChild(item);
    });
  }

  function paintProgress(data) {
    var stats = data.stats || {};
    var total = data.total || stats.total || 0;
    var pending = data.pending || stats.pending || 0;
    var processed = Math.max(total - pending, 0);
    setAnalysisProgress(
      processed,
      total,
      pending ? "Aminia analyse vos documents…" : "Analyse terminée."
    );
    renderActivities(data.activities || []);
  }

  function badgeClass(status) {
    if (status === "ready" || status === "imported") return "badge badge-green";
    if (status === "review" || status === "error") return "badge badge-amber";
    if (status === "duplicate") return "badge badge-blue";
    return "badge";
  }

  function documentCard(documentData) {
    var card = make("article", "iw-doc");
    var main = make("div", "iw-doc-main");
    var title = make("div", "iw-doc-title");
    title.appendChild(make("span", "iw-doc-kind", documentData.kind_label || "Document"));
    title.appendChild(make("strong", "", documentData.name || "Document"));
    title.appendChild(make("span", badgeClass(documentData.status), documentData.status_label || ""));
    main.appendChild(title);

    if (documentData.summary) {
      main.appendChild(make("p", "iw-doc-summary", documentData.summary));
    }
    if (Array.isArray(documentData.meta) && documentData.meta.length) {
      var meta = make("div", "iw-doc-meta");
      documentData.meta.forEach(function (item) {
        meta.appendChild(make("span", "", item));
      });
      main.appendChild(meta);
    }
    if (Array.isArray(documentData.preview) && documentData.preview.length) {
      var preview = make("ul", "iw-doc-preview");
      documentData.preview.forEach(function (item) {
        preview.appendChild(make("li", "", item));
      });
      main.appendChild(preview);
    }
    if (Array.isArray(documentData.warnings) && documentData.warnings.length) {
      main.appendChild(make("p", "iw-doc-warning", documentData.warnings.join(" · ")));
    }
    if (documentData.duplicate_reason) {
      main.appendChild(make("p", "iw-doc-warning", documentData.duplicate_reason));
    }
    card.appendChild(main);

    var actions = make("div", "iw-doc-actions");
    if (documentData.open_url && documentData.status !== "ready") {
      var link = make("a", "btn btn-ghost btn-sm", "Vérifier");
      link.href = documentData.open_url;
      actions.appendChild(link);
    }
    card.appendChild(actions);
    return card;
  }

  function statBox(label, value, tone) {
    var box = make("div", "iw-stat" + (tone ? " iw-stat--" + tone : ""));
    box.appendChild(make("small", "", label));
    box.appendChild(make("b", "", value));
    return box;
  }

  function renderReview() {
    var stats = state.stats || {};
    var ready = stats.ready || 0;
    var review = stats.review || 0;
    var duplicates = stats.duplicates || 0;
    var errors = stats.errors || 0;

    if (reviewSummary) {
      reviewSummary.textContent =
        (stats.total || state.docs.length) +
        " document(s) analysé(s) · " +
        ready +
        " prêt(s) à importer";
    }
    if (statsEl) {
      statsEl.textContent = "";
      statsEl.appendChild(statBox("Documents", stats.total || state.docs.length, ""));
      statsEl.appendChild(statBox("Prêts", ready, "ready"));
      statsEl.appendChild(statBox("À vérifier", review, "review"));
      statsEl.appendChild(statBox("Doublons", duplicates, "duplicate"));
    }
    if (docsEl) {
      docsEl.textContent = "";
      if (!state.docs.length) {
        docsEl.appendChild(make("p", "empty", "Aucun document analysé."));
      } else {
        state.docs.forEach(function (documentData) {
          docsEl.appendChild(documentCard(documentData));
        });
      }
    }
    if (confirmBtn) {
      confirmBtn.disabled = ready === 0;
      confirmBtn.textContent = ready
        ? "Confirmer l'importation (" + ready + ")"
        : "Aucun document prêt";
    }
    if (reviewNote) {
      var notes = [];
      if (review) notes.push(review + " document(s) à vérifier ne seront pas importés.");
      if (duplicates) notes.push(duplicates + " doublon(s) seront ignorés.");
      if (errors) notes.push(errors + " document(s) en erreur.");
      reviewNote.textContent = notes.join(" ");
    }
  }

  function finishAnalysis(data) {
    state.docs = data.documents || state.docs || [];
    state.stats = data.stats || state.stats || {};
    renderReview();
    showPanel("review");
  }

  function pollAnalysis() {
    state.attempts = 0;
    function tick() {
      postJson(state.processUrl)
        .then(function (data) {
          paintProgress(data);
          if ((data.pending || 0) > 0) {
            window.setTimeout(tick, 700);
          } else {
            finishAnalysis(data);
          }
        })
        .catch(function () {
          state.attempts += 1;
          if (state.attempts < 8) {
            window.setTimeout(tick, 1200);
          } else {
            showError(
              analyzeError,
              "L'analyse a été interrompue. Rechargez la page pour reprendre le lot."
            );
          }
        });
    }
    window.setTimeout(tick, 300);
  }

  function confirmImport() {
    if (!state.importUrl) return;
    clearErrors();
    showPanel("importing");
    if (importStatus) importStatus.textContent = "Création des fiches, factures et opérations…";
    postJson(state.importUrl)
      .then(function (data) {
        renderDone(data);
        showPanel("done");
      })
      .catch(function (error) {
        showPanel("review");
        showError(reviewError, error.message);
      });
  }

  function renderDone(data) {
    var imported = data.imported || 0;
    var errors = data.errors || 0;
    if (doneSummary) {
      doneSummary.textContent =
        imported +
        " document(s) importé(s)" +
        (errors ? " · " + errors + " erreur(s)" : "") +
        ".";
    }
    if (groupsEl) {
      groupsEl.textContent = "";
      (data.groups || []).forEach(function (group) {
        var row = make("div", "iw-group");
        var text = make("div");
        text.appendChild(make("b", "", group.label || group.kind));
        var details = [];
        if (group.created) details.push(group.created + " créé(s)");
        if (group.updated) details.push(group.updated + " mis à jour");
        if (group.skipped) details.push(group.skipped + " ignoré(s)");
        if (group.errors) details.push(group.errors + " erreur(s)");
        text.appendChild(make("small", "", details.join(" · ") || "Aucune création"));
        row.appendChild(text);
        row.appendChild(make("span", "iw-group-count", String(group.created + group.updated)));
        groupsEl.appendChild(row);
      });
      if (!(data.groups || []).length) {
        groupsEl.appendChild(make("p", "empty", "Aucun document importé."));
      }
    }
    if (linksEl) {
      linksEl.textContent = "";
      (data.links || []).forEach(function (link) {
        var anchor = make("a", "btn btn-ghost btn-sm", link.label);
        anchor.href = link.url;
        linksEl.appendChild(anchor);
      });
    }
    if (batchLink) {
      batchLink.href = data.batch_url || "#";
      batchLink.hidden = !data.batch_url;
    }
  }

  function resetWizard() {
    state = {
      batch: null,
      processUrl: "",
      importUrl: "",
      batchUrl: "",
      docs: [],
      stats: null,
      attempts: 0,
    };
    form.reset();
    var hiddenBatch = form.querySelector("input[name=batch]");
    if (hiddenBatch) hiddenBatch.value = "";
    clearErrors();
    refreshFileSummary();
    showPanel("upload");
  }

  root.querySelectorAll("[data-iw-input]").forEach(function (input) {
    input.addEventListener("change", refreshFileSummary);
  });
  refreshFileSummary();

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    clearErrors();
    if (!selectedFiles()) {
      showError(uploadError, "Sélectionnez au moins un fichier.");
      return;
    }
    showPanel("analyze");
    setAnalysisProgress(0, 0, "Envoi des fichiers et préparation de l'analyse…");
    if (activityEl) activityEl.textContent = "";

    fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      headers: jsonHeaders(),
    })
      .then(parseResponse)
      .then(function (data) {
        state.batch = data.batch;
        state.processUrl = data.process_url;
        state.importUrl = data.import_url;
        state.batchUrl = data.batch_url;
        state.docs = data.documents || [];
        state.stats = data.stats || {};
        paintProgress(data);
        if ((data.pending || 0) > 0) {
          pollAnalysis();
        } else {
          finishAnalysis(data);
        }
      })
      .catch(function (error) {
        showPanel("upload");
        showError(uploadError, error.message);
      });
  });

  if (confirmBtn) confirmBtn.addEventListener("click", confirmImport);

  var backButton = root.querySelector("[data-iw-back]");
  if (backButton) {
    backButton.addEventListener("click", function () {
      form.reset();
      var hiddenBatch = form.querySelector("input[name=batch]");
      if (hiddenBatch) hiddenBatch.value = state.batch || "";
      refreshFileSummary();
      clearErrors();
      showPanel("upload");
    });
  }

  var restartButton = root.querySelector("[data-iw-restart]");
  if (restartButton) restartButton.addEventListener("click", resetWizard);
})();
