(function () {
  "use strict";

  var reduceMotion = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);

  function themePath(path) {
    if (document.documentElement.getAttribute("data-theme") === "dark" && path.charAt(0) === "/" && path.indexOf("/dark/") !== 0) {
      return "/dark" + path;
    }
    return path;
  }

  function initVoiceStage(stage, reduceMotion, allowGlobalReplay) {
    var messages = Array.prototype.slice.call(stage.querySelectorAll(".voice-msg"));
    var dotsWrap = stage.querySelector("[data-voice-dots]");
    var toggle = stage.querySelector("[data-voice-toggle]");
    var status = stage.querySelector("[data-voice-status]");
    var indexEl = stage.querySelector("[data-voice-index]");
    var playIcon = stage.querySelector('[data-voice-icon="play"]');
    var pauseIcon = stage.querySelector('[data-voice-icon="pause"]');
    var replay = allowGlobalReplay ? document.querySelector("[data-voice-replay]") : null;
    var current = 0;
    var playing = false;
    var timer = null;
    var inView = false;

    if (reduceMotion) {
      /* La fenêtre de l'agent reste pilotée par la voix réelle : pas de statique. */
      if (!(stage.closest && stage.closest("[data-agent-panel]"))) {
        stage.classList.add("is-static");
        if (status) status.textContent = "Démo vocale";
      }
      return;
    }

    messages.forEach(function (msg, i) {
      msg.classList.toggle("is-off", i !== 0);
    });

    var dots = messages.map(function (msg, i) {
      var dot = document.createElement("button");
      dot.type = "button";
      dot.setAttribute("aria-label", "Message " + (i + 1) + " sur " + messages.length);
      dot.addEventListener("click", function () {
        current = i;
        playing = false;
        paint();
        clearTimer();
      });
      if (dotsWrap) dotsWrap.appendChild(dot);
      return dot;
    });

    function clearTimer() {
      if (timer) {
        window.clearTimeout(timer);
        timer = null;
      }
    }

    function paint() {
      messages.forEach(function (msg, i) {
        msg.classList.toggle("is-off", i > current);
      });
      dots.forEach(function (dot, i) {
        dot.classList.toggle("is-on", i === current);
      });
      if (indexEl) indexEl.textContent = String(current + 1);
      var isAgent = messages.length ? current % 2 === 1 : true;
      stage.classList.toggle("is-speaking", playing && isAgent);
      if (status) {
        status.textContent = !playing
          ? "Démo en pause"
          : isAgent
            ? "Aminia vous répond"
            : "L'artisan parle";
      }
      if (toggle) {
        toggle.setAttribute("aria-label", playing ? "Mettre la démo en pause" : "Lancer la démo");
        toggle.setAttribute("aria-pressed", playing ? "false" : "true");
      }
      if (playIcon) playIcon.hidden = playing;
      if (pauseIcon) pauseIcon.hidden = !playing;
    }

    function schedule() {
      clearTimer();
      if (!playing || !inView || !messages.length) return;
      var delay = current === messages.length - 1 ? 5200 : 2400;
      timer = window.setTimeout(function () {
        current = current === messages.length - 1 ? 0 : current + 1;
        paint();
        schedule();
      }, delay);
    }

    function setPlaying(next) {
      playing = next;
      paint();
      if (playing) schedule();
      else clearTimer();
    }

    if (toggle) {
      toggle.addEventListener("click", function () {
        setPlaying(!playing);
      });
    }

    if (replay) {
      replay.addEventListener("click", function () {
        current = 0;
        inView = true;
        setPlaying(true);
        if (window.matchMedia && window.matchMedia("(max-width: 768px)").matches) {
          stage.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      });
    }

    if ("IntersectionObserver" in window) {
      var observer = new IntersectionObserver(
        function (entries) {
          entries.forEach(function (entry) {
            inView = entry.isIntersecting;
            if (inView && playing) schedule();
            else if (!inView) clearTimer();
          });
        },
        { threshold: 0.25 }
      );
      observer.observe(stage);
    } else {
      inView = true;
    }

    paint();
  }

  function initVoiceDemo(reduceMotion) {
    var stages = document.querySelectorAll("[data-voice-demo]");
    for (var i = 0; i < stages.length; i++) {
      initVoiceStage(stages[i], reduceMotion, i === 0);
    }
  }

  function initSirenSearch() {
    var form = document.querySelector("[data-siren-search]");
    if (!form) return;

    var input = form.querySelector('input[name="siren"]');
    var result = document.querySelector("[data-siren-result]");
    var button = form.querySelector('button[type="submit"]');
    if (!input || !result || !button) return;

    var controller = null;
    var requestId = 0;

    var digits = function (value) {
      return String(value || "").replace(/\D/g, "").slice(0, 9);
    };

    var validSiren = function (siren) {
      if (!/^\d{9}$/.test(siren)) return false;
      var sum = 0;
      for (var i = 0; i < siren.length; i++) {
        var digit = parseInt(siren.charAt(i), 10);
        if (i % 2 === 1) {
          digit *= 2;
          if (digit > 9) digit -= 9;
        }
        sum += digit;
      }
      return sum % 10 === 0;
    };

    var formatSiren = function (siren) {
      return siren.replace(/^(\d{3})(\d{3})(\d{3})$/, "$1 $2 $3");
    };

    var escapeHtml = function (value) {
      return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
        return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
      });
    };

    var show = function (html) {
      result.innerHTML = html;
      result.hidden = false;
    };

    var showError = function (message) {
      show('<p class="siren-error">' + escapeHtml(message) + "</p>");
    };

    var render = function (item) {
      var siege = item.siege || {};
      var address = siege.adresse || [siege.code_postal, siege.libelle_commune].filter(Boolean).join(" ");
      var activity = item.activite_principale ? "Activité " + item.activite_principale : "";
      var created = item.date_creation ? "Créée en " + item.date_creation.slice(0, 4) : "";
      var meta = [activity, created].filter(Boolean).join(" · ");
      var name = item.nom_complet || "SIREN " + formatSiren(item.siren);
      var subject = "Ouverture cockpit — " + name;
      var body = "Bonjour,\n\nJe souhaite ouvrir mon cockpit Road Runner Solutions.\n\n" +
        "Activité : " + name + "\n" +
        "SIREN : " + formatSiren(item.siren) + "\n" +
        (address ? "Adresse : " + address + "\n" : "") +
        "\nMerci.";
      var mailto = "mailto:contact@roadrunner-solutions.fr?subject=" +
        encodeURIComponent(subject) + "&body=" + encodeURIComponent(body);

      show(
        '<div class="siren-card">' +
          "<div>" +
            '<span class="siren-kicker">SIREN ' + escapeHtml(formatSiren(item.siren)) + "</span>" +
            "<strong>" + escapeHtml(name) + "</strong>" +
            (address ? '<span class="siren-meta">' + escapeHtml(address) + "</span>" : "") +
            (meta ? '<span class="siren-meta">' + escapeHtml(meta) + "</span>" : "") +
          "</div>" +
          '<a class="btn btn-primary" href="compte/demo/?next=' + encodeURIComponent("/cockpit/?siren=" + (item.siren || "")) + '">Ouvrir mon cockpit</a>' +
        "</div>"
      );
    };

    var search = function () {
      var siren = digits(input.value);
      input.value = siren;

      if (siren.length !== 9) {
        showError("Le SIREN doit contenir exactement 9 chiffres.");
        input.focus();
        return;
      }

      if (!validSiren(siren)) {
        showError("Ce SIREN n'est pas valide. Vérifiez les 9 chiffres.");
        input.focus();
        return;
      }

      if (controller) controller.abort();
      controller = new AbortController();
      var currentId = ++requestId;
      button.disabled = true;
      show('<p class="siren-loading">Recherche dans la base Sirene…</p>');

      fetch("https://recherche-entreprises.api.gouv.fr/search?q=" + encodeURIComponent(siren) + "&page=1&per_page=1", {
        signal: controller.signal,
        headers: { Accept: "application/json" }
      })
        .then(function (response) {
          if (!response.ok) throw new Error("HTTP " + response.status);
          return response.json();
        })
        .then(function (data) {
          var item = (data.results || []).filter(function (row) {
            return row.siren === siren;
          })[0];

          if (!item) {
            showError("Aucune activité trouvée pour ce SIREN. Vérifiez les 9 chiffres.");
            return;
          }
          render(item);
        })
        .catch(function (error) {
          if (error.name === "AbortError") return;
          showError("Recherche indisponible pour le moment. Réessayez dans un instant.");
        })
        .finally(function () {
          if (currentId === requestId) button.disabled = false;
        });
    };

    input.addEventListener("input", function () {
      input.value = digits(input.value);
    });

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      search();
    });

    var params = new URLSearchParams(window.location.search);
    var initial = digits(params.get("siren") || "");
    if (initial.length === 9) {
      input.value = initial;
      search();
    }
  }

  function initClientLookup() {
    var root = document.querySelector("[data-client-lookup]");
    if (!root) return;

    var input = root.querySelector("[data-client-lookup-input]");
    var button = root.querySelector("[data-client-lookup-submit]");
    var status = root.querySelector("[data-client-lookup-status]");
    var results = root.querySelector("[data-client-lookup-results]");
    if (!input || !button || !status || !results) return;

    // Cibles configurables : data-target-name / -siren / -address sur le bloc.
    var nameField = document.querySelector(
      root.getAttribute("data-target-name") || "#id_name"
    );
    var sirenField = document.querySelector(
      root.getAttribute("data-target-siren") || "#id_siren"
    );
    var addressField = document.querySelector(
      root.getAttribute("data-target-address") || "#id_address"
    );
    var controller = null;
    var requestId = 0;

    var formatSiren = function (siren) {
      return String(siren || "").replace(/^(\d{3})(\d{3})(\d{3})$/, "$1 $2 $3");
    };

    var setStatus = function (message, isError) {
      status.textContent = message || "";
      status.hidden = !message;
      status.classList.toggle("is-error", !!isError);
    };

    var clearResults = function () {
      results.replaceChildren();
      results.hidden = true;
    };

    var notify = function (field) {
      if (!field) return;
      field.dispatchEvent(new Event("input", { bubbles: true }));
      field.dispatchEvent(new Event("change", { bubbles: true }));
    };

    var apply = function (item) {
      var siren = String(item.siren || "").replace(/\D/g, "").slice(0, 9);
      if (nameField) {
        nameField.value = item.denomination || "";
        notify(nameField);
      }
      if (sirenField && siren) {
        sirenField.value = siren;
        notify(sirenField);
      }
      var address = [item.adresse, item.ville, item.code_postal].filter(Boolean).join(" ");
      if (addressField && address) {
        addressField.value = address;
        notify(addressField);
      }
      clearResults();
      setStatus("Fiche remplie : " + (item.denomination || "SIREN " + formatSiren(siren)) + ". Vérifiez les champs avant d'enregistrer.");
      input.value = "";
    };

    var render = function (items) {
      results.replaceChildren();
      items.forEach(function (item) {
        var card = document.createElement("div");
        card.className = "client-lookup-card";

        var info = document.createElement("div");
        var kicker = document.createElement("span");
        kicker.className = "client-lookup-kicker";
        kicker.textContent = "SIREN " + formatSiren(item.siren) + (item.siret ? " · SIRET " + item.siret : "");
        var name = document.createElement("strong");
        name.textContent = item.denomination || "SIREN " + formatSiren(item.siren);
        var meta = document.createElement("span");
        meta.className = "client-lookup-meta";
        meta.textContent = [
          item.deja_client ? "Déjà client de la société" : "",
          item.adresse, item.ville, item.code_postal,
          item.naf ? "Activité " + item.naf : "",
        ].filter(Boolean).join(" · ");
        info.append(kicker, name, meta);

        var use = document.createElement("button");
        use.type = "button";
        use.className = "btn btn-ghost btn-sm";
        use.textContent = item.deja_client ? "Vérifier cette fiche" : "Utiliser cette fiche";
        use.addEventListener("click", function () { apply(item); });

        card.append(info, use);
        results.appendChild(card);
      });
      results.hidden = !items.length;
    };

    var search = function () {
      var query = (input.value || "").trim();
      if (query.length < 2) {
        setStatus("Saisissez un SIREN, un SIRET ou au moins deux caractères du nom.", true);
        input.focus();
        return;
      }

      if (controller) controller.abort();
      controller = new AbortController();
      var currentId = ++requestId;
      button.disabled = true;
      clearResults();
      setStatus("Recherche dans l'annuaire officiel…", false);

      // La requête passe par le backend : anti-doublon et limites de débit
      // (429/Retry-After) sont gérés côté serveur, pas par le navigateur.
      fetch("/agent/recherche/?query=" + encodeURIComponent(query) + "&limit=5", {
        signal: controller.signal,
        credentials: "same-origin",
        headers: { Accept: "application/json" }
      })
        .then(function (response) {
          return response.json().then(function (data) {
            return { status: response.status, data: data };
          });
        })
        .then(function (payload) {
          var data = payload.data || {};
          if (payload.status === 429) {
            var wait = data.retry_after_seconds || 60;
            setStatus("Annuaire momentanément saturé : réessayez dans environ " + wait + " s.", true);
            return;
          }
          if (payload.status === 401) {
            setStatus("Connectez-vous au cockpit pour utiliser la recherche.", true);
            return;
          }
          if (data.error) {
            setStatus(data.error, true);
            return;
          }
          var items = data.results || [];
          if (!items.length) {
            setStatus("Aucune entreprise trouvée. Vérifiez la saisie ou remplissez la fiche manuellement.", true);
            return;
          }
          setStatus(items.length + " résultat" + (items.length > 1 ? "s" : "") + " — choisissez la bonne fiche.");
          render(items);
        })
        .catch(function (error) {
          if (error.name === "AbortError") return;
          setStatus("Recherche indisponible pour le moment. Remplissez la fiche manuellement.", true);
        })
        .finally(function () {
          if (currentId === requestId) button.disabled = false;
        });
    };

    button.addEventListener("click", search);
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        search();
      }
    });
  }

  function initActivityDemo() {
    var select = document.querySelector("[data-activity-select]");
    if (!select) return;

    var activities = {
      btp: {
        company: "BTP Martin — SARL",
        regime: "Réel simplifié",
        ca: "128 400 €",
        encaisse: "18 200 €",
        tva: "9 640 €",
        delta: "+18,2 %",
        encaisseMeta: "4 factures",
        tvaMeta: "CA3 · janv.",
        bar: "72%",
        floatTva: "9 640 € · CA3 janvier",
        floatExpense: "Achat béton · 2 480 €",
        items: ["Facture FAC-2026-00087 · Gros œuvre", "Achat béton · 2 480 €", "Attestation TVA · à jour"],
        note: "Plan comptable BTP : achats 601, outillage 6063, entretien 615. TVA CA3 mensuelle."
      },
      plomberie: {
        company: "Plomberie Bernard — SARL",
        regime: "Réel simplifié",
        ca: "86 200 €",
        encaisse: "7 450 €",
        tva: "4 310 €",
        delta: "+9,6 %",
        encaisseMeta: "2 factures",
        tvaMeta: "CA3 · janv.",
        bar: "58%",
        floatTva: "4 310 € · CA3 janvier",
        floatExpense: "Achat tuyauterie · 1 180 €",
        items: ["Facture FAC-2026-00054 · Salle de bain", "Achat tuyauterie · 1 180 €", "Extrait RNE · KBIS"],
        note: "Plan comptable plomberie : achats 601, outillage 6063, entretien 615. TVA CA3."
      },
      electricite: {
        company: "Élec Durand — SARL",
        regime: "Réel simplifié",
        ca: "94 800 €",
        encaisse: "12 600 €",
        tva: "5 740 €",
        delta: "+11,3 %",
        encaisseMeta: "3 factures",
        tvaMeta: "CA3 · janv.",
        bar: "64%",
        floatTva: "5 740 € · CA3 janvier",
        floatExpense: "Achat câbles · 1 640 €",
        items: ["Facture FAC-2026-00061 · Tableau", "Achat câbles · 1 640 €", "Attestation TVA · à jour"],
        note: "Plan comptable électricité : achats 601, outillage 6063, entretien 615. TVA CA3."
      },
      menuiserie: {
        company: "Menuiserie Dupont — SARL",
        regime: "Réel simplifié",
        ca: "48 250 €",
        encaisse: "7 320 €",
        tva: "2 145 €",
        delta: "+12,4 %",
        encaisseMeta: "3 factures",
        tvaMeta: "CA12 · janv.",
        bar: "64%",
        floatTva: "2 145 € · CA12 janvier",
        floatExpense: "Achat outillage · 1 240 €",
        items: ["Facture FAC-2026-00042 · Cadres", "Écriture · Achat outillage", "Extrait RNE · KBIS"],
        note: "Plan comptable menuiserie : achats 601, outillage 6063, entretien 615. TVA CA12."
      },
      coiffure: {
        company: "Salon Léa — SARL",
        regime: "Micro",
        ca: "32 600 €",
        encaisse: "1 240 €",
        tva: "1 630 €",
        delta: "+6,1 %",
        encaisseMeta: "1 facture",
        tvaMeta: "CA12 · janv.",
        bar: "45%",
        floatTva: "1 630 € · CA12 janvier",
        floatExpense: "Achat produits · 420 €",
        items: ["Facture FAC-2026-00023 · Prestations", "Achat produits · 420 €", "Déclaration TVA · CA12"],
        note: "Plan comptable coiffure : achats 606, produits 607, entretien 615. TVA CA12."
      },
      restauration: {
        company: "Restaurant Chez Paul — SARL",
        regime: "Réel simplifié",
        ca: "156 900 €",
        encaisse: "4 800 €",
        tva: "7 845 €",
        delta: "+14,7 %",
        encaisseMeta: "2 factures",
        tvaMeta: "CA3 · janv.",
        bar: "81%",
        floatTva: "7 845 € · CA3 janvier",
        floatExpense: "Achat denrées · 2 310 €",
        items: ["Facture FAC-2026-00112 · Traiteur", "Achat denrées · 2 310 €", "Déclaration TVA · CA3"],
        note: "Plan comptable restauration : denrées 601, petit équipement 6063, entretien 615. TVA CA3."
      }
    };

    var setText = function (selector, value) {
      var node = document.querySelector(selector);
      if (node && value != null) node.textContent = value;
    };

    var update = function () {
      var data = activities[select.value];
      if (!data) return;

      setText("[data-demo-company]", data.company);
      setText("[data-demo-regime]", data.regime);
      setText('[data-demo-kpi="ca"]', data.ca);
      setText('[data-demo-kpi="encaisse"]', data.encaisse);
      setText('[data-demo-kpi="tva"]', data.tva);
      setText('[data-demo-delta="ca"]', data.delta);
      setText('[data-demo-meta="encaisse"]', data.encaisseMeta);
      setText('[data-demo-meta="tva"]', data.tvaMeta);
      setText("[data-demo-float-tva]", data.floatTva);
      setText("[data-demo-float-expense]", data.floatExpense);

      var items = document.querySelectorAll("[data-demo-item]");
      for (var i = 0; i < items.length; i++) {
        if (data.items[i]) items[i].textContent = data.items[i];
      }

      var note = document.querySelector("[data-activity-note]");
      if (note) note.textContent = data.note;

      var bar = document.querySelector("[data-demo-bar]");
      if (bar) bar.style.width = data.bar;
    };

    select.addEventListener("change", update);
    update();
  }

  function initAgent() {
    var root = document.querySelector("[data-agent]");
    if (!root) return;

    var openBtn = root.querySelector("[data-agent-open]");
    var panel = root.querySelector("[data-agent-panel]");
    var dialog = root.querySelector(".agent-dialog");
    var mic = root.querySelector("[data-agent-mic]");
    var status = root.querySelector("[data-agent-status]");
    var chooser = root.querySelector("[data-agent-chooser]");
    var chat = root.querySelector("[data-agent-chat]");
    if (!openBtn) return;

    var closeButtons = root.querySelectorAll("[data-agent-close]");
    var lastFocus = null;
    var timers = [];
    var listening = false;

    var clearTimers = function () {
      for (var i = 0; i < timers.length; i++) window.clearTimeout(timers[i]);
      timers = [];
    };

    var setStatus = function (message) {
      if (status) status.textContent = message;
    };

    var setState = function (state) {
      if (!dialog) return;
      dialog.classList.remove("is-listening", "is-thinking", "is-done");
      if (state) dialog.classList.add(state);
      if (mic) mic.classList.toggle("is-listening", state === "is-listening");
    };

    var reset = function () {
      clearTimers();
      listening = false;
      setState("");
      setStatus("Appuyez pour parler");
    };

    var isOpen = function (el) {
      return !!(el && el.hidden === false);
    };

    var closeChooser = function () {
      if (chooser) chooser.hidden = true;
    };

    var openChooser = function () {
      lastFocus = document.activeElement;
      if (panel) panel.hidden = true;
      if (chat) chat.hidden = true;
      if (!chooser) return;
      /* Masquer le FAB (body.agent-open) pour ne pas couvrir le sélecteur, surtout mobile. */
      chooser.hidden = false;
      openBtn.setAttribute("aria-expanded", "true");
      openBtn.setAttribute("aria-controls", "agent-chooser");
      document.body.classList.add("agent-open");
      var first = chooser.querySelector("[data-agent-pick]");
      window.setTimeout(function () { if (first) first.focus(); }, 30);
    };

    var openVoice = function () {
      closeChooser();
      if (!panel || !dialog) {
        document.dispatchEvent(new CustomEvent("aminia:open-voice"));
        return;
      }
      lastFocus = document.activeElement;
      panel.hidden = false;
      openBtn.setAttribute("aria-expanded", "true");
      openBtn.setAttribute("aria-controls", "agent-panel");
      document.body.classList.add("agent-open");
      reset();
      window.setTimeout(function () {
        if (mic) mic.focus();
      }, 30);
      document.dispatchEvent(new CustomEvent("aminia:open-voice"));
    };

    var closeVoice = function () {
      clearTimers();
      if (panel) panel.hidden = true;
      openBtn.setAttribute("aria-expanded", "false");
      document.body.classList.remove("agent-open");
      setState("");
      if (lastFocus && typeof lastFocus.focus === "function") lastFocus.focus();
      else openBtn.focus();
    };

    var openChat = function () {
      closeChooser();
      if (!chat) return;
      lastFocus = document.activeElement;
      if (panel) panel.hidden = true;
      chat.hidden = false;
      openBtn.setAttribute("aria-expanded", "true");
      openBtn.setAttribute("aria-controls", "agent-chat");
      document.body.classList.add("agent-open");
      var input = chat.querySelector("[data-agent-chat-input]");
      window.setTimeout(function () { if (input) input.focus(); }, 30);
    };

    var closeChat = function () {
      if (chat) chat.hidden = true;
      openBtn.setAttribute("aria-expanded", "false");
      document.body.classList.remove("agent-open");
      if (lastFocus && typeof lastFocus.focus === "function") lastFocus.focus();
      else openBtn.focus();
    };

    var preview = function () {
      if (listening) return;
      listening = true;
      setState("is-listening");
      setStatus("Je vous écoute…");

      timers.push(window.setTimeout(function () {
        setStatus("« Combien de TVA sur cette facture ? »");
      }, 1300));
      timers.push(window.setTimeout(function () {
        setState("is-thinking");
        setStatus("Aminia prépare la réponse…");
      }, 2400));
      timers.push(window.setTimeout(function () {
        setState("is-done");
        setStatus("Aperçu : la réponse vocale arrive bientôt.");
        listening = false;
      }, 3700));
      timers.push(window.setTimeout(reset, 7200));
    };

    openBtn.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      if (isOpen(chooser)) {
        closeChooser();
        openBtn.setAttribute("aria-expanded", "false");
        document.body.classList.remove("agent-open");
        return;
      }
      if (isOpen(panel)) {
        closeVoice();
        return;
      }
      if (isOpen(chat)) {
        closeChat();
        return;
      }
      openChooser();
    });

    if (chooser) {
      var picks = chooser.querySelectorAll("[data-agent-pick]");
      for (var pi = 0; pi < picks.length; pi++) {
        picks[pi].addEventListener("click", function (ev) {
          var mode = ev.currentTarget.getAttribute("data-agent-pick");
          if (ev.currentTarget.getAttribute("data-plan-locked") === "1") {
            var upgrade = ev.currentTarget.getAttribute("data-upgrade-url");
            if (upgrade) window.location.href = upgrade;
            return;
          }
          if (mode === "voice") openVoice();
          else if (mode === "chat") openChat();
        });
      }
      var chooserClose = chooser.querySelector("[data-agent-chooser-close]");
      if (chooserClose) {
        chooserClose.addEventListener("click", function () {
          closeChooser();
          openBtn.setAttribute("aria-expanded", "false");
          document.body.classList.remove("agent-open");
          openBtn.focus();
        });
      }
    }

    for (var i = 0; i < closeButtons.length; i++) {
      closeButtons[i].addEventListener("click", closeVoice);
    }
    var chatClose = root.querySelector("[data-agent-chat-close]");
    if (chatClose) chatClose.addEventListener("click", closeChat);

    if (mic) mic.addEventListener("click", function () {
      if (window.SIP && window.SIP.SimpleUser) {
        var evt;
        try { evt = new CustomEvent("aminia:open-call"); } catch (e) { return; }
        document.dispatchEvent(evt);
        return;
      }
      preview();
    });

    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      if (isOpen(chooser)) {
        closeChooser();
        openBtn.setAttribute("aria-expanded", "false");
        document.body.classList.remove("agent-open");
        openBtn.focus();
        return;
      }
      if (isOpen(chat)) {
        closeChat();
        return;
      }
      if (isOpen(panel)) closeVoice();
    });

    /* Clic extérieur : fermer le sélecteur (pas le panneau vocal/chat déjà modal). */
    document.addEventListener("click", function (event) {
      if (!isOpen(chooser)) return;
      var t = event.target;
      if (chooser.contains(t) || openBtn.contains(t)) return;
      closeChooser();
      openBtn.setAttribute("aria-expanded", "false");
      document.body.classList.remove("agent-open");
    });
  }

  function csrfTokenFrom(root) {
    var input = (root && root.querySelector("input[name=csrfmiddlewaretoken]"))
      || document.querySelector("[data-agent] input[name=csrfmiddlewaretoken]")
      || document.querySelector("input[name=csrfmiddlewaretoken]");
    return input ? input.value : "";
  }

  function appendChatBubble(log, role, text) {
    if (!log) return;
    var empty = log.querySelector(".agent-chat-empty");
    if (empty) empty.remove();
    var bubble = document.createElement("div");
    bubble.className = "agent-chat-bubble agent-chat-bubble--" + role;
    var p = document.createElement("p");
    p.textContent = text;
    bubble.appendChild(p);
    log.appendChild(bubble);
    log.scrollTop = log.scrollHeight;
  }

  function wireChatForm(container) {
    if (!container || container.getAttribute("data-chat-wired") === "1") return;
    var form = container.querySelector("[data-agent-chat-form]");
    var input = container.querySelector("[data-agent-chat-input]");
    var log = container.querySelector("[data-agent-chat-log]");
    var err = container.querySelector("[data-agent-chat-error]");
    var sendBtn = container.querySelector("[data-agent-chat-send]");
    if (!form || !input || !log) return;
    container.setAttribute("data-chat-wired", "1");
    var conversationId = container.getAttribute("data-conversation-id") || "";

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var text = (input.value || "").trim();
      if (!text) return;
      if (err) { err.hidden = true; err.textContent = ""; }
      appendChatBubble(log, "user", text);
      input.value = "";
      input.disabled = true;
      if (sendBtn) sendBtn.disabled = true;
      appendChatBubble(log, "assistant", "…");
      var pending = log.lastElementChild;

      fetch(themePath("/agent/chat/message/"), {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfTokenFrom(container)
        },
        body: JSON.stringify({
          message: text,
          conversation_id: conversationId || undefined
        })
      }).then(function (res) {
        return res.json().then(function (data) {
          return { ok: res.ok, status: res.status, data: data };
        });
      }).then(function (payload) {
        var data = payload.data || {};
        if (data.conversation_id) {
          conversationId = data.conversation_id;
          container.setAttribute("data-conversation-id", conversationId);
        }
        var reply = data.reply || data.error || "Réponse indisponible.";
        if (!payload.ok || data.ok === false) {
          reply = data.error || reply;
          if (err) {
            err.hidden = false;
            err.textContent = reply;
          }
        }
        if (pending) {
          var pp = pending.querySelector("p");
          if (pp) pp.textContent = reply;
        } else {
          appendChatBubble(log, "assistant", reply);
        }
      }).catch(function () {
        var msg = "Impossible de joindre Aminia. Réessayez.";
        if (pending) {
          var pp = pending.querySelector("p");
          if (pp) pp.textContent = msg;
        }
        if (err) { err.hidden = false; err.textContent = msg; }
      }).finally(function () {
        input.disabled = false;
        if (sendBtn) sendBtn.disabled = false;
        input.focus();
      });
    });
  }

  function initAgentChat() {
    var floating = document.querySelector("[data-agent-chat]");
    if (floating) wireChatForm(floating);
    var page = document.querySelector("[data-agent-chat-page]");
    if (page) wireChatForm(page);
    var boxes = document.querySelectorAll("[data-agent-chat-box]");
    for (var i = 0; i < boxes.length; i++) wireChatForm(boxes[i]);
  }

  function initPhone() {
    var root = document.querySelector("[data-agent]");
    if (!root) return;

    var panel = root.querySelector("[data-agent-panel]");
    var callBtn = root.querySelector("[data-phone-call]");
    if (!panel || !callBtn) return;

    var phone = root.querySelector("[data-phone]");
    var phoneStatus = root.querySelector("[data-phone-status]");
    var phoneTimer = root.querySelector("[data-phone-timer]");
    var muteBtn = root.querySelector("[data-phone-mute]");
    var hangupBtn = root.querySelector("[data-phone-hangup]");
    var keys = root.querySelectorAll("[data-phone-keys] .phone-key");
    var phoneBox = phone;

    var cfg = null;
    var sipLib = null;
    var simple = null;
    var muted = 0;
    var timerId = null;
    var callStart = null;
    var busy = 0;

    var speak = function (text) {
      try {
        if (!("speechSynthesis" in window)) return;
        var u = window.speechSynthesis ? new SpeechSynthesisUtterance(text) : null;
        if (!u) return;
        u.lang = "fr-FR";
        u.rate = 1.02;
        window.speechSynthesis.cancel();
        window.speechSynthesis.speak(u);
      } catch (e) { /* TTS indisponible : le texte reste affiché */ }
    };

    var setStatus = function (message) {
      if (phoneStatus) phoneStatus.textContent = message;
    };

    var stopTimer = function () {
      if (timerId) { window.clearInterval(timerId); timerId = null; }
      if (phoneTimer) phoneTimer.hidden = true;
      callStart = null;
    };

    var startTimer = function () {
      callStart = Date.now();
      if (phoneTimer) phoneTimer.hidden = false;
      timerId = window.setInterval(function () {
        if (callStart === null) return;
        var s = Math.floor((Date.now() - callStart) / 1000);
        var mm = (s / 60 | 0) < 10 ? "0" + (s / 60 | 0) : "" + (s / 60 | 0);
        var ss = (s % 60) < 10 ? "0" + (s % 60) : "" + (s % 60);
        if (phoneTimer) phoneTimer.textContent = mm + ":" + ss;
      }, 500);
    };

    var resetPhone = function (message) {
      stopTimer();
      simple = null;
      muted = 0;
      busy = 0;
      if (phoneBox) phoneBox.classList.remove("is-live");
      if (muteBtn) muteBtn.textContent = "Muet";
      callBtn.hidden = false;
      if (phone) phone.hidden = false;
      setStatus(message || "Appel terminé");
    };

    var loadSip = function (done) {
      if (window.SIP) { done(); return; }
      import("https://cdn.jsdelivr.net/npm/sip.js@0.21.2/lib/platform/web/index.js")
        .then(function (mod) {
          window.SIP = mod;
          done();
        })
        .catch(function () { done(null); });
    };

    var fetchConfig = function (done) {
      if (cfg) { done(cfg); return; }
      fetch(themePath("/agent-config"), { headers: { Accept: "application/json" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (data) { cfg = data && data.sip ? data : null; done(cfg); })
        .catch(function () { cfg = null; done(null); });
    };

    var demoGuide = function () {
      var steps = [
        "Mode démo : je vous guide par la voix.",
        "Le tableau de bord est à gauche. Vos écritures sont dans le grand livre.",
        "Pour la TVA, ouvrez la balance, puis la période à déclarer.",
        "Sur le cockpit réel, je resterai à vos côtés pendant les appels."
      ];
      for (var i = 0; i < steps.length; i++) {
        (function (t, delay) {
          window.setTimeout(function () { setStatus(t); speak(t); }, delay);
        })(steps[i], i * 3600);
      }
      window.setTimeout(function () {
        resetPhone("Fin du guidage vocal");
      }, (steps.length + 1) * 3600);
    };

    var startCall = function () {
      if (busy) return;
      busy = 1;
      callBtn.hidden = true;
      if (phone) phone.hidden = false;
      if (phoneTimer) phoneTimer.hidden = true;
      setStatus("Connexion au standard…");
      speak("Je vous connecte au standard Aminia, poste 9999. Veuillez patienter.");

      fetchConfig(function (config) {
        if (!config) {
          setStatus("Standard indisponible ici — guidage vocal en mode démo.");
          busy = 0;
          demoGuide();
          return;
        }
        loadSip(function () {
          sipLib = sipLib || window.SIP || null;
          if (!sipLib) {
            setStatus("Bibliothèque SIP chargée impossible — guidage vocal en mode démo.");
            busy = 0;
            demoGuide();
            return;
          }
          var sip = config.sip;
          var SavedWebSocket = window.WebSocket;
          if (!window.__sipWebSocketPatched) {
            window.__sipWebSocketPatched = true;
            window.WebSocket = function (url, protocols) {
              return new SavedWebSocket(url, protocols || "sip");
            };
          }
          var sipHostEl = root.querySelector("[data-sip-host]");
          var sipExtEl = root.querySelector("[data-sip-ext]");
          var sipCalleeEl = root.querySelector("[data-sip-callee]");
          var host = (sipHostEl && sipHostEl.value) || sip.host;
          var wssList = sip.wss || [];
          var portInput = root.querySelector("[data-phone-ws-port]");
          var port = portInput ? parseInt(portInput.value, 10) : 0;
          var ext = (sipExtEl && sipExtEl.value) || sip.user;
          var callee = (sipCalleeEl && sipCalleeEl.value) || sip.callee;
          if (port > 0) {
            var first = wssList[0] || ("wss://" + sip.host + ":443" + (sip.wssPath || "/ws"));
            var slash = first.indexOf("/", "wss://".length);
            var path = slash === -1 ? "/ws" : first.slice(slash);
            wssList = [
              "wss://" + sip.host + ":" + port + path,
              wssList[1] || ("wss://" + sip.host + ":443" + (sip.wssPath || "/ws"))
            ];
          }
          var tryWss = function (i) {
            if (i >= wssList.length) {
              setStatus("Le standard SIP n'a pas répondu — guidage vocal en mode démo.");
              busy = 0;
              demoGuide();
              return;
            }
            try {
              simple = new sipLib.SimpleUser(wssList[i], {
                aor: "sip:" + ext + "@" + host,
                transportOptions: { server: wssList[i], traceSip: false, wsProtocol: "sip" },
                userAgentConfiguration: {
                  authorizationUsername: sip.user,
                  authorizationPassword: sip.password
                },
                displayName: "Aminia — Road Runner",
                media: { constraints: { audio: true, video: false } }
              });
            } catch (err) {
              tryWss(i + 1);
              return;
            }
            var connected = 0;
            simple.delegate = {
              onCallCreated: function () {
                setStatus("Appel vers le poste " + sip.callee + " en cours…");
              },
              onCallReceived: function () { /* entrant : non accepté en démo */ },
              onCallProgress: function () { setStatus("Sonnerie au poste " + sip.callee + "…"); },
              onCallEstablished: function () {
                connected = 1;
                if (phoneBox) phoneBox.classList.add("is-live");
                setStatus("En ligne — Aminia vous guide par la voix.");
                startTimer();
                speak("Vous êtes en ligne. Je reste avec vous durant l'appel. Dites raccrocher quand vous voulez terminer.");
              },
              onCallHangup: function () {
                speak("Appel terminé. À bientôt !");
                resetPhone("Appel terminé");
              },
              onRegistered: function () {
                setStatus("SIP enregistré — appel du poste " + callee);
                simple.call("sip:" + callee + "@" + host, {}).catch(function () {
                  tryWss(i + 1);
                });
              },
              onRegisterFailed: function () {
                if (!connected) { tryWss(i + 1); }
              },
              onUnregistered: function () { /* fin de session */ }
            };
            var watch = window.setInterval(function () {
              var session = simple && simple.session ? simple.session : null;
              if (session && session.state === "Established" && !connected) {
                connected = 1;
                if (phoneBox) phoneBox.classList.add("is-live");
                setStatus("En ligne — Aminia vous guide par la voix.");
                startTimer();
                speak("Vous êtes en ligne. Je reste avec vous durant l'appel.");
              }
              if (session && session.state === "Terminated") {
                window.clearInterval(watch);
                resetPhone(connected ? "Appel terminé" : "Le standard n'a pas décroché");
              }
            }, 700);
            var go = (simple.connect ? simple.connect() : Promise.resolve())
              .then(function () {
                return simple.register ? simple.register() : null;
              })
              .catch(function () { tryWss(i + 1); });
          };
          tryWss(0);
        });
      });
    };

    var hangUp = function () {
      if (simple) {
        try { simple.hangup(); } catch (e) { /* déjà raccroché */ }
        try { simple.stop ? simple.stop() : null; } catch (e) { }
      }
      resetPhone("Appel terminé");
    };

    var toggleMute = function () {
      if (!simple) return;
      muted = muted ? 0 : 1;
      try {
        if (muted) simple.mute ? simple.mute() : null;
        else simple.unmute ? simple.unmute() : null;
      } catch (e) { /* fonctionnalités selon la session */ }
      if (muteBtn) muteBtn.textContent = muted ? "Réactiver" : "Muet";
      setStatus(muted ? "Micro coupé" : "Micro actif");
    };

    for (var k = 0; k < keys.length; k++) {
      (function (key) {
        key.addEventListener("click", function () {
          if (simple && simple.session) {
            try { simple.sendDTMF ? simple.sendDTMF(key.getAttribute("data-key")) : null; } catch (e) { }
          }
          setStatus("Touche " + key.getAttribute("data-key"));
        });
      })(keys[k]);
    }

    callBtn.addEventListener("click", startCall);
    if (muteBtn) muteBtn.addEventListener("click", toggleMute);
    if (hangupBtn) hangupBtn.addEventListener("click", hangUp);

    document.addEventListener("aminia:open-call", function () { startCall(); });

    if (window.MutationObserver) {
      new MutationObserver(function () {
        if (panel.hidden) {
          stopTimer();
          if (simple) {
            try { simple.stop ? simple.stop() : null; } catch (e) { }
          }
          try { window.speechSynthesis ? window.speechSynthesis.cancel() : null; } catch (e) { }
          resetPhone("Prêt à appeler");
          if (phone) phone.hidden = true;
        }
      }).observe(panel, { attributes: true, attributeFilter: ["hidden"] });
    }
  }



  function parseTicketDecimal(raw) {
    if (raw == null) return null;
    var s = String(raw).trim().replace(/\s/g, "").replace(",", ".");
    if (!s) return null;
    var n = Number(s);
    return Number.isFinite(n) ? n : null;
  }

  function formatTicketEuro(n) {
    try {
      return new Intl.NumberFormat("fr-FR", {
        style: "currency",
        currency: "EUR",
      }).format(n);
    } catch (e) {
      return n.toFixed(2).replace(".", ",") + " €";
    }
  }

  function initAgentBubble() {
    /* La bulle Aminia : un appui sur la bulle la replie/l'agrandit en carte.
       Les éléments interactifs (boutons, liens, champs) ne doivent jamais
       être interceptés : sinon Terminer, Envoyer et la saisie devenaient
       morts sur mobile. */
    var panel = document.querySelector("[data-agent-panel]");
    if (!panel || panel.dataset.bubbleBound) return;
    panel.dataset.bubbleBound = "1";
    panel.addEventListener(
      "click",
      function (event) {
        var interactive = event.target.closest(
          "button, a, input, textarea, select, label, .agent-mic, .agent-close, .agent-close-top, [data-agent-draft], [data-agent-reconnect]"
        );
        if (interactive) return;
        if (!panel.classList.contains("is-expanded")) {
          event.preventDefault();
          event.stopPropagation();
        }
        panel.classList.toggle("is-expanded");
      },
      true
    );
  }

  function initTicketFormUx() {
    var form = document.querySelector("[data-ticket-form]");
    if (!form) return;

    var ttc = form.querySelector('[data-ticket-money="montant_ttc"]');
    var tva = form.querySelector('[data-ticket-money="montant_tva"]');
    var taux = form.querySelector('[data-ticket-money="taux_tva"]');
    var htValue = form.querySelector("[data-ticket-ht-value]");

    function refreshHt() {
      if (!htValue) return;
      var ttcN = parseTicketDecimal(ttc && ttc.value);
      var tvaN = parseTicketDecimal(tva && tva.value);
      var tauxN = parseTicketDecimal(taux && taux.value);
      var ht = null;
      if (ttcN != null && tvaN != null) {
        ht = ttcN - tvaN;
      } else if (ttcN != null && tauxN != null && tauxN >= 0) {
        ht = ttcN / (1 + tauxN / 100);
      }
      if (ht == null || !Number.isFinite(ht)) {
        htValue.textContent = "—";
        return;
      }
      htValue.textContent = formatTicketEuro(ht);
    }

    ["input", "change"].forEach(function (evt) {
      if (ttc) ttc.addEventListener(evt, refreshHt);
      if (tva) tva.addEventListener(evt, refreshHt);
      if (taux) taux.addEventListener(evt, refreshHt);
    });
    refreshHt();

    var camera = form.querySelector("[data-ticket-form-camera]");
    var imageInput = form.querySelector("#id_image");
    if (camera && imageInput) {
      camera.addEventListener("change", function () {
        if (!camera.files || !camera.files.length) return;
        try {
          var dt = new DataTransfer();
          dt.items.add(camera.files[0]);
          imageInput.files = dt.files;
        } catch (e) {
          camera.setAttribute("name", "image");
          imageInput.removeAttribute("name");
        }
        var label = form.querySelector("label[for='id_image']");
        if (label) {
          var note = form.querySelector("[data-ticket-camera-picked]");
          if (!note) {
            note = document.createElement("p");
            note.className = "sub";
            note.setAttribute("data-ticket-camera-picked");
            imageInput.parentNode.appendChild(note);
          }
          note.textContent = "Photo sélectionnée : " + (camera.files[0].name || "ticket.jpg");
        }
      });
    }
  }


  function initPageActionMenus() {
    var menus = document.querySelectorAll("details.page-actions");
    if (!menus.length) return;
    var mq = window.matchMedia ? window.matchMedia("(min-width: 769px)") : null;

    function sync() {
      var desktop = !mq || mq.matches;
      menus.forEach(function (menu) {
        menu.open = desktop;
      });
    }
    sync();
    if (mq) {
      if (mq.addEventListener) mq.addEventListener("change", sync);
      else if (mq.addListener) mq.addListener(sync);
    }
  }

  function initMobileNav() {
    var shell = document.querySelector("[data-app-shell]");
    if (!shell) return;
    var toggles = Array.prototype.slice.call(shell.querySelectorAll("[data-nav-toggle]"));
    var desktopToggle = shell.querySelector(".nav-desktop-toggle");
    var drawer = shell.querySelector("[data-app-drawer]") || document.getElementById("app-drawer");
    var backdrop = shell.querySelector("[data-nav-backdrop]");
    var closeBtn = shell.querySelector("[data-nav-close]");
    if (!toggles.length || !drawer) return;

    var lastFocus = null;
    var collapseKey = "rrs-sidebar-collapsed";
    var mq = window.matchMedia ? window.matchMedia("(max-width: 768px)") : null;

    function isMobile() {
      return !mq || mq.matches;
    }

    function readCollapsed() {
      try {
        return window.localStorage.getItem(collapseKey) === "1";
      } catch (e) {
        return false;
      }
    }

    function writeCollapsed(collapsed) {
      try {
        if (collapsed) window.localStorage.setItem(collapseKey, "1");
        else window.localStorage.removeItem(collapseKey);
      } catch (e) { /* stockage indisponible */ }
    }

    function syncToggles(open, collapsed) {
      toggles.forEach(function (btn) {
        if (btn === desktopToggle) {
          btn.setAttribute("aria-expanded", collapsed ? "false" : "true");
          btn.setAttribute("aria-label", collapsed ? "Afficher le menu" : "Masquer le menu");
          btn.setAttribute("title", collapsed ? "Afficher le menu" : "Masquer le menu");
        } else {
          btn.setAttribute("aria-expanded", open ? "true" : "false");
          btn.setAttribute("aria-label", open ? "Fermer le menu" : "Ouvrir le menu");
        }
      });
    }

    function setCollapsed(collapsed) {
      collapsed = !!collapsed && !isMobile();
      document.body.classList.toggle("sidebar-collapsed", collapsed);
      writeCollapsed(collapsed);
      syncToggles(document.body.classList.contains("nav-open"), collapsed);
      if (isMobile()) return;
      if (collapsed) drawer.setAttribute("aria-hidden", "true");
      else drawer.removeAttribute("aria-hidden");
    }

    function getFocusable() {
      return Array.prototype.slice.call(
        drawer.querySelectorAll(
          'a[href], button:not([disabled]), textarea, input, select, [tabindex]:not([tabindex="-1"])'
        )
      ).filter(function (el) {
        return el.offsetParent !== null || el === document.activeElement;
      });
    }

    function setOpen(open) {
      if (!isMobile() && open) {
        open = false;
      }
      if (open) document.body.classList.remove("sidebar-collapsed");
      document.body.classList.toggle("nav-open", !!open);
      syncToggles(!!open, document.body.classList.contains("sidebar-collapsed"));
      drawer.setAttribute("aria-hidden", open ? "false" : "true");
      if (backdrop) {
        if (open) {
          backdrop.hidden = false;
          backdrop.setAttribute("aria-hidden", "false");
        } else {
          backdrop.hidden = true;
          backdrop.setAttribute("aria-hidden", "true");
        }
      }
      if (open) {
        lastFocus = document.activeElement;
        window.setTimeout(function () {
          var focusables = getFocusable();
          var target = closeBtn || focusables[0] || drawer;
          try { target.focus(); } catch (e) { /* ignore */ }
        }, 10);
      } else if (lastFocus && typeof lastFocus.focus === "function") {
        try { lastFocus.focus(); } catch (e) { /* ignore */ }
        lastFocus = null;
      }
    }

    // État initial : drawer hors flux mobile → aria-hidden.
    // Sur desktop, le bouton de la barre supérieure replie la colonne.
    if (isMobile()) {
      drawer.setAttribute("aria-hidden", "true");
      syncToggles(false, false);
    } else {
      setCollapsed(readCollapsed());
    }

    toggles.forEach(function (btn) {
      btn.addEventListener("click", function () {
        if (isMobile()) {
          setOpen(!document.body.classList.contains("nav-open"));
        } else {
          setCollapsed(!document.body.classList.contains("sidebar-collapsed"));
        }
      });
    });
    if (closeBtn) {
      closeBtn.addEventListener("click", function () { setOpen(false); });
    }
    if (backdrop) {
      backdrop.addEventListener("click", function () { setOpen(false); });
    }
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && document.body.classList.contains("nav-open")) {
        ev.preventDefault();
        setOpen(false);
        return;
      }
      if (ev.key !== "Tab" || !document.body.classList.contains("nav-open")) return;
      var focusables = getFocusable();
      if (!focusables.length) return;
      var first = focusables[0];
      var last = focusables[focusables.length - 1];
      if (ev.shiftKey && document.activeElement === first) {
        ev.preventDefault();
        last.focus();
      } else if (!ev.shiftKey && document.activeElement === last) {
        ev.preventDefault();
        first.focus();
      }
    });

    // Synchroniser au changement de format.
    function onMq() {
      if (!isMobile()) {
        setOpen(false);
        setCollapsed(readCollapsed());
      } else {
        document.body.classList.remove("sidebar-collapsed");
        drawer.setAttribute("aria-hidden", document.body.classList.contains("nav-open") ? "false" : "true");
        syncToggles(document.body.classList.contains("nav-open"), false);
      }
    }
    if (mq) {
      if (typeof mq.addEventListener === "function") mq.addEventListener("change", onMq);
      else if (typeof mq.addListener === "function") mq.addListener(onMq);
    }

    // Fermer après navigation interne (même page SPA non, mais liens)
    drawer.addEventListener("click", function (ev) {
      var a = ev.target && ev.target.closest ? ev.target.closest("a.side-link") : null;
      if (a) setOpen(false);
    });
  }

  function initTicketCamera() {
    var form = document.querySelector("[data-ticket-upload-form]");
    if (!form) return;
    var camera = form.querySelector("[data-ticket-camera]");
    var fileInput = form.querySelector("#id_fichier") || form.querySelector('input[type="file"][name="fichier"]');
    var submitBtn = form.querySelector("[data-ticket-ocr-submit]");
    var csrfInput = form.querySelector("[name=csrfmiddlewaretoken]");
    var scanning = false;
    var scanRun = 0;
    var popup = null;

    function scanPopupOf() {
      if (popup) return popup;
      popup = document.createElement("div");
      popup.className = "scan-popup-backdrop";
      popup.hidden = true;
      popup.innerHTML =
        '<div class="scan-popup" role="status" aria-label="Lecture du ticket">' +
        '  <button class="scan-close" type="button" data-scan-close-x aria-label="Fermer la lecture du ticket">×</button>' +
        '  <div class="scan-head">' +
        '    <span class="scan-orb" aria-hidden="true"></span>' +
        '    <b data-scan-label>L\'agent IA lit votre ticket…</b>' +
        '    <span class="scan-pct" data-scan-pct>0 %</span>' +
        '  </div>' +
        '  <div class="scan-progress" role="progressbar" aria-label="Progression de la lecture">' +
        '    <i data-scan-fill></i>' +
        '  </div>' +
        '  <pre class="scan-text" data-scan-text></pre>' +
        '  <div class="scan-foot" data-scan-actions>' +
        '    <button class="btn btn-ghost btn-sm" type="button" data-scan-close hidden>Fermer</button>' +
        '  </div>' +
        '</div>';
      var slot = document.querySelector(".shell[data-app-shell]") || document.body;
      slot.appendChild(popup);
      var closeBtn = popup.querySelector("[data-scan-close]");
      var closeX = popup.querySelector("[data-scan-close-x]");
      function closeScan() {
        scanRun += 1;
        scanning = false;
        if (popup) popup.hidden = true;
        scanUi(false);
      }
      if (closeBtn) closeBtn.addEventListener("click", closeScan);
      if (closeX) closeX.addEventListener("click", closeScan);
      return popup;
    }

    function scanUi(show) {
      var box = show ? scanPopupOf() : popup;
      if (box) box.hidden = !show;
      if (submitBtn) {
        submitBtn.disabled = show;
        submitBtn.setAttribute("aria-busy", show ? "true" : "false");
      }
    }

    function compressImage(file) {
    /* Les photos téléphone font 3-8 Mo : l'infrastructure (plafond de
       requête ~4,5 Mo) les refuse avant même le contrôle serveur. On
       redimensionne côté navigateur (2000 px max, JPEG 0.82). */
    return new Promise(function (resolve) {
      var settled = false;
      function finish(value) {
        if (settled) return;
        settled = true;
        resolve(value);
      }
      window.setTimeout(function () { finish(file); }, 8000);
      try {
        if (!file || file.type === "application/pdf") { finish(file); return; }
        if (!/^image\//i.test(file.type)) { finish(file); return; }
        if (file.size <= 1150 * 1024) { finish(file); return; }
        var url = URL.createObjectURL(file);
        var img = new Image();
        img.onload = function () {
          try {
            var maxSide = Math.max(img.naturalWidth, img.naturalHeight) || 1;
            var scale = Math.min(1, 2000 / maxSide);
            var canvas = document.createElement("canvas");
            canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
            canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
            canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
            canvas.toBlob(function (blob) {
              URL.revokeObjectURL(url);
              if (blob && blob.size < file.size) {
                var name = String(file.name || "ticket").replace(/\.[^.]+$/i, "") + ".jpg";
                finish(new File([blob], name, { type: "image/jpeg", lastModified: Date.now() }));
              } else {
                finish(file);
              }
            }, "image/jpeg", 0.82);
          } catch (e) {
            URL.revokeObjectURL(url);
            finish(file);
          }
        };
        img.onerror = function () { URL.revokeObjectURL(url); finish(file); };
        img.src = url;
      } catch (e) {
        finish(file);
      }
    });
  }

  function paint(event) {
      var box = popup || scanPopupOf();
      var fill = box.querySelector("[data-scan-fill]");
      var label = box.querySelector("[data-scan-label]");
      var pct = box.querySelector("[data-scan-pct]");
      var text = box.querySelector("[data-scan-text]");
      if (event.progress != null && fill) {
        fill.style.width = event.progress + "%";
      }
      if (event.label && label) label.textContent = event.label;
      if (event.progress != null && pct) pct.textContent = event.progress + " %";
      if (event.text && text) {
        var line = document.createElement("span");
        line.textContent = event.text;
        text.appendChild(line);
        text.scrollTop = text.scrollHeight;
      }
    }

    function runScan(file) {
      if (scanning || !file) return;
      if (!window.fetch || !(window.TextDecoder)) {
        if (typeof form.requestSubmit === "function") form.requestSubmit();
        else form.submit();
        return;
      }
      scanning = true;
      var run = scanRun + 1;
      scanRun = run;
      var finished = false;
      scanUi(true);
      var box = scanPopupOf();
      var fill = box.querySelector("[data-scan-fill]");
      var label = box.querySelector("[data-scan-label]");
      var pct = box.querySelector("[data-scan-pct]");
      var closeBtn = box.querySelector("[data-scan-close]");
      if (fill) fill.style.width = "6%";
      if (label) label.textContent = "Optimisation de la photo…";
      if (pct) pct.textContent = "6 %";
      if (closeBtn) closeBtn.hidden = false;
      window.setTimeout(function () {
        if (run !== scanRun || !scanning) return;
        if (label) label.textContent = "La lecture prend du temps… Vous pouvez fermer et réessayer.";
        if (closeBtn) closeBtn.hidden = false;
      }, 15000);
      compressImage(file).then(function (prepared) {
        if (run !== scanRun) return;
        var body = new FormData();
        body.append("fichier", prepared);
        var category = form.querySelector('select[name="categorie"], input[name="categorie"]');
        if (category && category.value) body.append("categorie", category.value);
        var scanner = fetch("/factures/tickets/scan/", {
          method: "POST",
          headers: {
            "X-CSRFToken": csrfInput ? csrfInput.value : "",
            "Accept": "text/event-stream"
          },
          credentials: "same-origin",
          body: body
        }).then(function (response) {
          if (!response.ok) throw new Error("scan-http-" + response.status);
          var reader = response.body && response.body.getReader ? response.body.getReader() : null;
          if (!reader) throw new Error("stream-indisponible");
          var decoder = new TextDecoder();
          var buffer = "";
          function read() {
            return reader.read().then(function (chunk) {
              if (chunk.done) return null;
              buffer += decoder.decode(chunk.value, { stream: true });
              var parts = buffer.split("\n\n");
              buffer = parts.pop() || "";
              parts.forEach(function (block) {
                if (run !== scanRun) return;
                block.split("\n").forEach(function (raw) {
                  if (raw.indexOf("data:") !== 0) return;
                  var payload;
                  try { payload = JSON.parse(raw.slice(5).trim()); } catch (e) { return; }
                  paint(payload);
                  if (payload.stage === "fin" && payload.redirect) {
                    /* Le brouillon est pret : la popup reste un instant a l'ecran. */
                    finished = true;
                    if (run === scanRun) {
                      window.setTimeout(function () {
                        if (run === scanRun) window.location.href = payload.redirect;
                      }, 900);
                    }
                  }
                  if (payload.stage === "erreur") {
                    scanning = false;
                    finished = true;
                    if (closeBtn) closeBtn.hidden = false;
                  }
                });
              });
              return read();
            });
          }
          return read().then(function () {
            if (run !== scanRun) return;
            if (scanning && !finished) {
              scanning = false;
              if (label) label.textContent = "La lecture n'a pas abouti. Réessayez.";
              if (closeBtn) closeBtn.hidden = false;
            }
          }).catch(function () {
            scanning = false;
            scanUi(false);
            if (typeof form.requestSubmit === "function") form.requestSubmit();
            else form.submit();
          });
        }).catch(function () {
          scanning = false;
          scanUi(false);
          if (typeof form.requestSubmit === "function") form.requestSubmit();
          else form.submit();
        });
      });
    }

    if (!camera || !fileInput) return;

    camera.addEventListener("change", function () {
      if (!camera.files || !camera.files.length) return;
      try {
        var dt = new DataTransfer();
        dt.items.add(camera.files[0]);
        fileInput.files = dt.files;
      } catch (e) {
        /* Safari ancien : soumettre via le champ camera en lui donnant le name */
        camera.setAttribute("name", "fichier");
        fileInput.removeAttribute("name");
        runScan(camera.files[0]);
        return;
      }
      if (submitBtn) submitBtn.textContent = "Lecture en cours…";
      runScan(camera.files[0]);
    });

    form.addEventListener("submit", function (event) {
      var file = fileInput.files && fileInput.files[0];
      if (!file || scanning) return;
      event.preventDefault();
      if (submitBtn) submitBtn.textContent = "Lecture en cours…";
      runScan(file);
    });

    var params = new URLSearchParams(window.location.search || "");
    if (params.get("camera") === "1") {
      window.setTimeout(function () {
        try { camera.click(); } catch (e) { /* geste utilisateur requis sur certains OS */ }
      }, 200);
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    var nav = document.querySelector(".nav");
    if (nav) {
      var onScroll = function () {
        nav.classList.toggle("is-scrolled", window.scrollY > 8);
      };
      window.addEventListener("scroll", onScroll, { passive: true });
      onScroll();
    }

  function initClientSuggest() {
    var field = document.getElementById("id_client_name");
    if (!field || field._clientSuggest) return;
    field._clientSuggest = true;
    var notifyField = function (element) {
      if (!element) return;
      element.dispatchEvent(new Event("input", { bubbles: true }));
      element.dispatchEvent(new Event("change", { bubbles: true }));
    };
    var box = document.createElement("div");
    box.className = "client-suggest";
    box.hidden = true;
    field.insertAdjacentElement("afterend", box);
    var mobileQuery = window.matchMedia("(max-width: 767px)");
    box.classList.toggle("is-mobile", mobileQuery.matches);
    var wrapper = field.closest(".form-grid > div") || field.parentNode;
    if (wrapper && getComputedStyle(wrapper).position === "static") {
      wrapper.style.position = "relative";
    }
    var timer = null;
    var lastQuery = "";
    var selectedCard = null;

    function ensureSelectedCard() {
      if (selectedCard && document.body.contains(selectedCard)) return selectedCard;
      selectedCard = document.createElement("div");
      selectedCard.className = "client-selected";
      selectedCard.hidden = true;
      box.insertAdjacentElement("afterend", selectedCard);
      return selectedCard;
    }

    function clearSelected() {
      if (selectedCard) selectedCard.hidden = true;
    }

    function renderSelected(data) {
      var card = ensureSelectedCard();
      card.textContent = "";
      var kicker = document.createElement("span");
      kicker.className = "client-selected-kicker";
      kicker.textContent = "Fiche sélectionnée";
      var title = document.createElement("strong");
      title.textContent = data.name || "";
      card.appendChild(kicker);
      card.appendChild(title);
      var meta = document.createElement("div");
      meta.className = "client-selected-meta";
      [
        data.siren ? "SIREN " + data.siren : "",
        data.tva ? "TVA " + data.tva : "",
        data.address || "",
      ].filter(Boolean).forEach(function (value) {
        var item = document.createElement("span");
        item.textContent = value;
        meta.appendChild(item);
      });
      if (meta.children.length) card.appendChild(meta);
      card.hidden = false;
    }

    function resetSelection() {
      field.removeAttribute("data-selected-label");
      ["id_client", "id_client_siren", "id_client_tva_intra", "id_client_address"].forEach(function (id) {
        var input = document.getElementById(id);
        if (input && input.value) {
          input.value = "";
          notifyField(input);
        }
      });
      clearSelected();
    }

    var positionBox = function () {
      if (!box.classList.contains("is-mobile") || box.hidden) return;
      var viewport = window.visualViewport;
      var keyboard = 0;
      if (viewport) {
        keyboard = Math.max(0, window.innerHeight - (viewport.height + viewport.offsetTop));
      }
      var available = viewport ? viewport.height : window.innerHeight;
      box.style.bottom = (keyboard + 12) + "px";
      box.style.maxHeight = Math.max(180, Math.min(available * 0.55, 440)) + "px";
    };

    var syncMobile = function () {
      box.classList.toggle("is-mobile", mobileQuery.matches);
      positionBox();
    };
    if (mobileQuery.addEventListener) mobileQuery.addEventListener("change", syncMobile);
    else if (mobileQuery.addListener) mobileQuery.addListener(syncMobile);
    window.addEventListener("resize", positionBox);
    if (window.visualViewport) {
      window.visualViewport.addEventListener("resize", positionBox);
      window.visualViewport.addEventListener("scroll", positionBox);
    }

    var render = function (items) {
      box.textContent = "";
      if (!items.length) {
        box.hidden = true;
        return;
      }
      items.forEach(function (item) {
        var row = document.createElement("button");
        row.type = "button";
        row.className = "client-suggest-row"
          + (item.source === "client" ? " is-internal" : "");
        row.setAttribute("data-label", item.label);
        row.setAttribute("data-siren", item.siren || "");
        row.setAttribute("data-id", item.id || "");
        row.setAttribute("data-tva", item.tva || "");
        row.setAttribute("data-address", item.address || "");
        var title = document.createElement("strong");
        title.textContent = item.label;
        var meta = document.createElement("small");
        meta.textContent = item.meta;
        row.appendChild(title);
        if (meta.textContent) row.appendChild(meta);
        row.addEventListener("click", function () {
          field.value = row.getAttribute("data-label");
          notifyField(field);
          var sirenValue = row.getAttribute("data-siren");
          var sirenField = document.getElementById("id_client_siren");
          if (sirenValue && sirenField) {
            sirenField.value = sirenValue.slice(0, 9);
            notifyField(sirenField);
          }
          var clientId = row.getAttribute("data-id");
          var clientSelect = document.getElementById("id_client");
          if (clientId && clientSelect) {
            clientSelect.value = clientId;
            notifyField(clientSelect);
          }
          var tvaValue = row.getAttribute("data-tva");
          var tvaField = document.getElementById("id_client_tva_intra");
          if (tvaValue && tvaField) {
            tvaField.value = tvaValue;
            notifyField(tvaField);
          }
          var addressValue = row.getAttribute("data-address");
          var addressField = document.getElementById("id_client_address");
          if (addressValue && addressField) {
            addressField.value = addressValue;
            notifyField(addressField);
          }
          box.hidden = true;
          field.setAttribute("data-selected-label", field.value.trim());
          renderSelected({
            name: row.getAttribute("data-label") || field.value.trim(),
            siren: row.getAttribute("data-siren") || "",
            tva: row.getAttribute("data-tva") || "",
            address: row.getAttribute("data-address") || "",
          });
        });
        box.appendChild(row);
      });
      box.hidden = false;
      positionBox();
    };

    var run = function () {
      var value = field.value.trim();
      if (value.length < 2) {
        lastQuery = "";
        box.hidden = true;
        return;
      }
      if (value === lastQuery) return;
      lastQuery = value;
      var internal = fetch(
        "/factures/clients/chercher/?q=" + encodeURIComponent(value),
        { credentials: "same-origin" }
      )
        .then(function (response) {
          return response.ok ? response.json() : { clients: [] };
        })
        .then(function (data) {
          return (data.clients || []).map(function (client) {
            return {
              label: client.name,
              meta: (client.siren ? "SIREN " + client.siren : "")
                + (client.address ? " · " + client.address : ""),
              siren: client.siren || "",
              id: client.id || "",
              tva: client.tva_intra || "",
              address: client.address || "",
              source: "client",
            };
          });
        });
      var directory = fetch(
        "/agent/recherche/?query=" + encodeURIComponent(value) + "&limit=4",
        { credentials: "same-origin" }
      )
        .then(function (response) {
          return response.ok ? response.json() : { results: [] };
        })
        .then(function (data) {
          return (data.results || []).map(function (hit) {
            return {
              label: hit.denomination,
              meta: ["SIREN " + hit.siren, hit.adresse].filter(Boolean).join(" · "),
              siren: hit.siren || "",
              address: hit.adresse || "",
              source: "annuaire",
            };
          });
        });
      Promise.allSettled([internal, directory]).then(function (outcomes) {
        var items = (outcomes[0].value || []).slice();
        var annuaire = (outcomes[1].value || []).slice();
        annuaire.forEach(function (item) {
          var exists = items.some(function (other) {
            return other.label.toLowerCase() === item.label.toLowerCase()
              || (item.siren && other.siren === item.siren);
          });
          if (!exists) items.push(item);
        });
        render(items.slice(0, 9));
      });
    };

    field.addEventListener("input", function () {
      var chosen = field.getAttribute("data-selected-label") || "";
      if (chosen && field.value.trim() !== chosen) resetSelection();
      window.clearTimeout(timer);
      timer = window.setTimeout(run, 280);
    });
    field.addEventListener("focus", run);
    field.addEventListener("blur", function () {
      window.setTimeout(function () { box.hidden = true; }, 240);
    });
  }

    initVoiceDemo(reduceMotion);
    initSirenSearch();
    initClientLookup();
    initClientSuggest();
    initActivityDemo();
    initAgent();
    initAgentChat();
    initTicketCamera();
    initMobileNav();
    initPageActionMenus();
    initAgentBubble();
    initTicketFormUx();
    initPhone();

    if (reduceMotion) return;

    var targets = document.querySelectorAll(
      ".trust .container, section .sec-head, .voice-copy, .voice-stage, .feature, .plan, " +
      ".quick-card, .cta-band, .card, .kpi, .company, .page-head, .auth-card"
    );

    if ("IntersectionObserver" in window && targets.length) {
      var observer = new IntersectionObserver(
        function (entries) {
          entries.forEach(function (entry) {
            if (!entry.isIntersecting) return;
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          });
        },
        { threshold: 0.12, rootMargin: "0px 0px -40px 0px" }
      );

      targets.forEach(function (el, index) {
        if (el.classList.contains("auth-card")) return;
        /* Cockpit : pas de reveal (casse position:fixed de la barre Actions + flash KPI). */
        if (el.closest && el.closest(".shell")) return;
        el.classList.add("reveal");
        el.style.transitionDelay = (index % 6) * 45 + "ms";
        observer.observe(el);
      });
    }

    var counters = document.querySelectorAll("[data-count]");
    if (!counters.length) return;

    var format = function (value) {
      return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 }).format(value);
    };

    var animate = function (el) {
      var target = parseFloat(el.getAttribute("data-count")) || 0;
      var suffix = el.getAttribute("data-suffix") || "";
      var prefix = el.getAttribute("data-prefix") || "";
      var duration = 1100;
      var start = null;

      var step = function (timestamp) {
        if (start === null) start = timestamp;
        var progress = Math.min((timestamp - start) / duration, 1);
        var eased = 1 - Math.pow(1 - progress, 3);
        el.textContent = prefix + format(Math.round(target * eased)) + suffix;
        if (progress < 1) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    };

    var counterObserver = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          animate(entry.target);
          counterObserver.unobserve(entry.target);
        });
      },
      { threshold: 0.5 }
    );

    counters.forEach(function (el) {
      counterObserver.observe(el);
    });
  });
})();

/* Bascule clair / sombre de l'application : cookie posé côté client pour
   fonctionner même quand un service worker contrôle la navigation. */
document.addEventListener("click", function (event) {
  var button = event.target.closest && event.target.closest("[data-app-theme-toggle]");
  if (!button) return;
  event.preventDefault();
  var next = button.getAttribute("data-theme-next") || "light";
  document.cookie = "rrs_app_theme=" + next + "; path=/; max-age=31536000; samesite=lax";
  var path = window.location.pathname;
  if (next === "light" && (path === "/dark" || path.indexOf("/dark/") === 0)) {
    path = path === "/dark" ? "/" : path.slice(5);
  }
  window.location.href = path + window.location.search + window.location.hash;
});
