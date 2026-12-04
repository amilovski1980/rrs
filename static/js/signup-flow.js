(function () {
  "use strict";

  var root = document.querySelector("[data-signup-flow]");
  if (!root) return;

  var panels = Array.prototype.slice.call(root.querySelectorAll("[data-sf-panel]"));
  var label = root.querySelector("[data-sf-step-label]");
  var bar = root.querySelector("[data-sf-bar]");
  var back = root.querySelector("[data-sf-back]");
  var next = root.querySelector("[data-sf-next]");
  var submit = root.querySelector("[data-sf-submit]");
  var search = root.querySelector("[data-sf-search]");
  var results = root.querySelector("[data-sf-results]");
  var status = root.querySelector("[data-sf-search-status]");
  var headerStatus = root.querySelector("[data-sf-status]");
  var profile = root.querySelector("[data-sf-profile]");
  var submitStatus = root.querySelector("[data-sf-submit-status]");
  var profileUrl = root.getAttribute("data-sf-profile-url") || "/inscription/";
  var signupUrl = root.getAttribute("data-sf-signup-url") || "/inscription/choisir/";
  var TOTAL_STEPS = 4;
  var current = 1;
  var profileIndex = 0;
  var substeps = [];

  function scrollTop() {
    var left = root.querySelector(".qw-left");
    if (left) left.scrollTop = 0;
  }

  function setNav() {
    label.textContent = String(current);
    bar.style.width = Math.round((current / TOTAL_STEPS) * 100) + "%";
    back.hidden = current === 1;
    next.hidden = current >= 3;
    submit.hidden = current !== 4 || !substeps.length;
    if (headerStatus) {
      headerStatus.textContent =
        current === 1 ? "Votre compte" :
        current === 2 ? "Votre identité" :
        current === 3 ? "Votre société" : "Fiche officielle";
    }
  }

  function paintProfile() {
    substeps.forEach(function (step, index) {
      step.hidden = index !== profileIndex;
    });
    setNav();
    scrollTop();
  }

  function show(step) {
    current = Math.max(1, Math.min(TOTAL_STEPS, step));
    panels.forEach(function (panel) {
      panel.hidden = Number(panel.getAttribute("data-sf-panel")) !== current;
    });
    if (current === 4 && substeps.length) paintProfile();
    else setNav();
    scrollTop();
  }

  function panelValid(step) {
    if (!step) return false;
    var fields = step.querySelectorAll("input, select, textarea");
    for (var index = 0; index < fields.length; index += 1) {
      var field = fields[index];
      if (field.disabled || field.type === "hidden") continue;
      if (!field.checkValidity()) {
        field.reportValidity();
        return false;
      }
    }
    return true;
  }

  function accountValid(step) {
    if (step === 3) return true;
    return panelValid(panels[step - 1]);
  }

  function fieldValue(selector) {
    var field = root.querySelector(selector);
    return field ? String(field.value || "").trim() : "";
  }

  function syncFormFields(form) {
    if (!form) return;
    [
      ["email", "#sf-email"],
      ["password1", "#sf-password1"],
      ["password2", "#sf-password2"],
      ["last_name", "#sf-last-name"],
      ["first_name", "#sf-first-name"],
      ["phone", "#sf-phone"],
      ["address", "#sf-address"],
    ].forEach(function (pair) {
      var target = form.querySelector('[name="' + pair[0] + '"]');
      if (target) target.value = fieldValue(pair[1]);
    });
    var terms = form.querySelector('[name="terms"]');
    var termsSource = root.querySelector("#sf-terms");
    if (terms && termsSource) terms.checked = !!termsSource.checked;
  }

  function setStatus(text, isError) {
    if (!status) return;
    status.textContent = text;
    status.classList.toggle("is-error", !!isError);
  }

  function setSubmitStatus(text, isError) {
    if (!submitStatus) return;
    submitStatus.hidden = !text;
    submitStatus.textContent = text || "";
    submitStatus.classList.toggle("is-error", !!isError);
    if (text) submitStatus.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  function clear(node) {
    while (node && node.firstChild) node.removeChild(node.firstChild);
  }

  function make(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function renderResults(rows, message) {
    clear(results);
    if (!rows || !rows.length) {
      results.appendChild(make("p", "qw-muted sf-empty", message || "Aucune société trouvée. Essayez le SIREN exact."));
      return;
    }
    rows.forEach(function (row) {
      var link = document.createElement("a");
      link.className = "sf-result";
      link.href = signupUrl + "?siren=" + encodeURIComponent(row.siren || "");
      link.setAttribute("data-sf-siren", row.siren || "");

      var copy = make("span", "sf-result-copy");
      var kicker = "SIREN " + (row.siren || "");
      if (row.forme) kicker += " · " + row.forme;
      if (row.etat) kicker += " · " + row.etat;
      copy.appendChild(make("span", "sf-kicker", kicker));
      copy.appendChild(make("strong", "", row.denomination || "Société sans nom"));
      if (row.adresse) copy.appendChild(make("span", "sf-meta", row.adresse));
      var meta = [];
      if (row.naf) meta.push("NAF " + row.naf);
      else if (row.code_naf) meta.push("NAF " + row.code_naf);
      if (row.siret) meta.push("SIRET " + row.siret);
      if (meta.length) copy.appendChild(make("span", "sf-meta", meta.join(" · ")));

      link.appendChild(copy);
      link.appendChild(make("span", "qw-secondary sf-choose", "Choisir"));
      results.appendChild(link);
    });
  }

  function runSearch(query) {
    if (!query) {
      setStatus("Saisissez un nom, un SIREN ou un SIRET.", true);
      return;
    }
    setStatus("Recherche dans l'annuaire…");
    var url = new URL(search.action, window.location.origin);
    url.searchParams.set("q", query);
    url.searchParams.set("format", "json");
    fetch(url.toString(), {
      credentials: "same-origin",
      headers: { "X-Requested-With": "XMLHttpRequest" }
    })
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        var rows = (payload && payload.results) || [];
        renderResults(rows, payload && payload.error);
        if (rows.length) {
          setStatus(rows.length + " société" + (rows.length > 1 ? "s" : "") + " trouvée" + (rows.length > 1 ? "s" : "") + ". Choisissez la vôtre.");
        } else {
          setStatus((payload && payload.error) || "Aucune société trouvée. Essayez le SIREN exact.", true);
        }
      })
      .catch(function () {
        setStatus("L'annuaire est momentanément indisponible. Réessayez.", true);
      });
  }

  function fieldNames(node) {
    return Array.prototype.map.call(
      node.querySelectorAll("input, select, textarea"),
      function (field) { return field.name || ""; }
    );
  }

  function stepFor(node) {
    var names = fieldNames(node);
    if (names.some(function (name) { return name.indexOf("password") >= 0; })) return 2;
    if (names.some(function (name) {
      return ["email", "phone", "first_name", "last_name"].indexOf(name) >= 0;
    })) return 1;
    return 0;
  }

  function styleProfile() {
    profile.querySelectorAll(".btn-primary, .btn-gradient").forEach(function (button) {
      button.classList.remove("btn", "btn-primary", "btn-gradient");
      button.classList.add("qw-primary");
    });
    profile.querySelectorAll(".btn-ghost, .btn-white").forEach(function (button) {
      button.classList.remove("btn", "btn-ghost", "btn-white");
      button.classList.add("qw-secondary");
    });
    var form = profile.querySelector("form");
    if (form && !form.getAttribute("action")) form.setAttribute("action", profileUrl);
    var actions = profile.querySelector(".form-actions, .form-actions-bar");
    if (actions) actions.style.display = "none";
    profile.querySelectorAll("input, select, textarea").forEach(function (field) {
      field.addEventListener("input", function () { setStatus("Fiche officielle prête."); });
    });
  }

  function buildProfile(html) {
    var doc = new DOMParser().parseFromString(html, "text/html");
    var sourceForm = doc.querySelector("form[data-signup-wizard-form]");
    var grid = doc.querySelector(".search-page .grid.g2, .page .wizard-grid");
    var officialColumn = grid ? grid.children[0] : null;
    var cardColumn = grid ? grid.children[1] : null;
    if (!sourceForm && cardColumn) sourceForm = cardColumn.querySelector("form");
    if (!sourceForm && !grid) return false;

    clear(profile);
    substeps = [];
    setSubmitStatus("", false);

    if (!sourceForm) {
      profile.innerHTML = (officialColumn ? officialColumn.innerHTML : "")
        + (cardColumn ? cardColumn.innerHTML : "");
      setNav();
      return true;
    }

    var form = document.importNode(sourceForm, true);
    form.id = "sf-profile-form";
    form.setAttribute("action", profileUrl);
    var existingSteps = Array.prototype.slice.call(form.querySelectorAll("[data-sf-substep]"));

    if (existingSteps.length) {
      var companyStep = form.querySelector("[data-sf-company-step]") || existingSteps[0];
      substeps = existingSteps;
      profileIndex = Math.max(0, existingSteps.indexOf(companyStep));
      syncFormFields(form);
      profile.appendChild(form);
      styleProfile();
      setNav();
      return true;
    }

    var official = document.createElement("div");
    official.className = "sf-official";
    official.innerHTML = officialColumn ? officialColumn.innerHTML : "";
    var officialCard = official.querySelector(".card") || official;

    var groups = [0, 1, 2].map(function (index) {
      var step = document.createElement("div");
      step.className = "sf-substep";
      step.setAttribute("data-sf-substep", String(index));
      return step;
    });
    groups[0].appendChild(officialCard);

    var children = Array.prototype.slice.call(form.children);
    children.forEach(function (node) {
      if (node.matches && node.matches('input[type="hidden"]')) return;
      if (node.classList && node.classList.contains("form-errors")) return;
      if (node.classList && node.classList.contains("form-actions")) return;
      if (node.classList && node.classList.contains("form-actions-bar")) return;
      groups[stepFor(node)].appendChild(node);
    });
    groups.forEach(function (group) { form.appendChild(group); });
    profile.appendChild(form);
    substeps = groups;
    styleProfile();
    setNav();
    return true;
  }

  function loadCompany(siren, button) {
    if (!siren) return;
    if (button) button.disabled = true;
    setStatus("Chargement de la fiche officielle…");
    setSubmitStatus("", false);
    var currentSignupUrl = root.getAttribute("data-sf-signup-url") || signupUrl;
    var url = new URL(currentSignupUrl, window.location.origin);
    url.searchParams.set("siren", siren);
    fetch(url.toString(), {
      credentials: "same-origin",
      redirect: "follow",
      headers: { "X-Requested-With": "XMLHttpRequest" }
    })
      .then(function (response) {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.text().then(function (html) {
          if (!buildProfile(html)) {
            window.location.href = response.url || profileUrl;
            return;
          }
          show(4);
          setStatus("Fiche officielle chargée.");
        });
      })
      .catch(function () {
        setStatus("Impossible de charger cette fiche. Réessayez ou ouvrez la recherche.", true);
      })
      .then(function () {
        if (button) button.disabled = false;
      });
  }

  function stepIsValid(step) {
    var fields = step.querySelectorAll("input, select, textarea");
    for (var index = 0; index < fields.length; index += 1) {
      var field = fields[index];
      if (field.disabled || field.type === "hidden") continue;
      if (!field.checkValidity()) {
        field.reportValidity();
        return false;
      }
    }
    return true;
  }

  if (search) {
    search.addEventListener("submit", function (event) {
      event.preventDefault();
      var input = search.querySelector('input[name="q"]');
      runSearch(input ? input.value.trim() : "");
    });
  }

  if (results) {
    results.addEventListener("click", function (event) {
      var link = event.target.closest && event.target.closest("[data-sf-siren]");
      if (!link) return;
      event.preventDefault();
      loadCompany(link.getAttribute("data-sf-siren"), link);
    });
  }

  if (back) {
    back.addEventListener("click", function () {
      if (current === 1) return;
      show(current - 1);
    });
  }

  if (next) {
    next.addEventListener("click", function () {
      if (current === 3) return;
      if (current === 1 || current === 2) {
        if (!panelValid(panels[current - 1])) return;
        if (current === 1) {
          var password1 = root.querySelector("#sf-password1");
          var password2 = root.querySelector("#sf-password2");
          if (password1 && password2 && password1.value !== password2.value) {
            password2.setCustomValidity("Les mots de passe ne correspondent pas.");
            password2.reportValidity();
            password2.addEventListener("input", function () {
              password2.setCustomValidity("");
            }, { once: true });
            return;
          }
        }
        show(current + 1);
      }
    });
  }

  root.querySelectorAll("[data-sf-inline-next]").forEach(function (button) {
    button.addEventListener("click", function () {
      if (next) next.click();
    });
  });

  if (profile) {
    profile.addEventListener("submit", function (event) {
      var form = event.target;
      if (!form || form.tagName !== "FORM") return;
      event.preventDefault();
      var originalSubmit = form.querySelector('button[type="submit"]');
      var submitLabel = submit ? submit.textContent.trim() : "";
      [originalSubmit, submit].forEach(function (button) {
        if (!button) return;
        button.disabled = true;
        button.setAttribute("aria-busy", "true");
      });
      if (submit) submit.textContent = "Création en cours…";
      var progress = profile.querySelector("[data-sf-create-progress]");
      if (progress) progress.hidden = false;
      setSubmitStatus("Ouverture de votre cockpit…", false);
      syncFormFields(form);
      fetch(form.getAttribute("action") || profileUrl, {
        method: "POST",
        body: new FormData(form),
        credentials: "same-origin",
        redirect: "follow",
        headers: { "X-Requested-With": "XMLHttpRequest" }
      })
        .then(function (response) {
          if (response.redirected) {
            window.location.href = response.url;
            return null;
          }
          return response.text().then(function (html) {
            if (!buildProfile(html)) {
              setSubmitStatus(
                "La création n'a pas abouti. Vérifiez les champs et réessayez.",
                true
              );
              return;
            }
            setStatus("Vérifiez les champs signalés en rouge.", true);
            var firstError = profile.querySelector(".error, .form-errors");
            if (firstError) {
              var step = firstError.closest("[data-sf-substep]");
              if (step) profileIndex = Number(step.getAttribute("data-sf-substep")) || 0;
              paintProfile();
              firstError.scrollIntoView({ block: "center", behavior: "smooth" });
            } else {
              show(2);
            }
          });
        })
        .catch(function () {
          var progress = profile.querySelector("[data-sf-create-progress]");
          if (progress) progress.hidden = true;
          setSubmitStatus(
            "L'enregistrement a échoué. Vérifiez votre connexion et réessayez.",
            true
          );
        })
        .then(function () {
          [originalSubmit, submit].forEach(function (button) {
            if (!button) return;
            button.disabled = false;
            button.removeAttribute("aria-busy");
          });
          if (submit) submit.textContent = submitLabel || "Créer mon cockpit";
        });
    });
  }

  show(1);
})();
