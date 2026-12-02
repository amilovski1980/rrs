(function () {
  "use strict";

  var root = document.querySelector("[data-signup-flow]");
  if (!root) return;

  var panels = Array.prototype.slice.call(root.querySelectorAll("[data-sf-panel]"));
  var label = root.querySelector("[data-sf-step-label]");
  var bar = root.querySelector("[data-sf-bar]");
  var back = root.querySelector("[data-sf-back]");
  var search = root.querySelector("[data-sf-search]");
  var results = root.querySelector("[data-sf-results]");
  var status = root.querySelector("[data-sf-search-status]");
  var headerStatus = root.querySelector("[data-sf-status]");
  var profile = root.querySelector("[data-sf-profile]");
  var profileUrl = root.getAttribute("data-sf-profile-url") || "/inscription/";
  var signupUrl = root.getAttribute("data-sf-signup-url") || "/inscription/choisir/";
  var total = panels.length;
  var current = 1;

  function show(step) {
    current = Math.max(1, Math.min(total, step));
    panels.forEach(function (panel) {
      panel.hidden = Number(panel.getAttribute("data-sf-panel")) !== current;
    });
    label.textContent = String(current);
    bar.style.width = Math.round((current / total) * 100) + "%";
    back.hidden = current === 1;
    if (headerStatus) headerStatus.textContent = current === 1 ? "Annuaire officiel" : "Fiche officielle";
    var left = root.querySelector(".qw-left");
    if (left) left.scrollTop = 0;
  }

  function setStatus(text, isError) {
    if (!status) return;
    status.textContent = text;
    status.classList.toggle("is-error", !!isError);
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
    profile.querySelectorAll("input, select, textarea").forEach(function (field) {
      field.addEventListener("input", function () {
        if (status) status.textContent = "Fiche officielle prête.";
      });
    });
  }

  function profileFromHtml(html) {
    var doc = new DOMParser().parseFromString(html, "text/html");
    var grid = doc.querySelector(".search-page .grid.g2, .page .wizard-grid");
    if (!grid) return false;
    var official = grid.children[0] ? grid.children[0].innerHTML : "";
    var formCard = grid.children[1] ? grid.children[1].innerHTML : "";
    profile.innerHTML = official + formCard;
    styleProfile();
    return true;
  }

  function loadCompany(siren, button) {
    if (!siren) return;
    if (button) button.disabled = true;
    setStatus("Chargement de la fiche officielle…");
    var url = new URL(signupUrl, window.location.origin);
    url.searchParams.set("siren", siren);
    fetch(url.toString(), {
      credentials: "same-origin",
      redirect: "follow",
      headers: { "X-Requested-With": "XMLHttpRequest" }
    })
      .then(function (response) {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.text().then(function (html) {
          if (!profileFromHtml(html)) {
            window.location.href = response.url || profileUrl;
            return;
          }
          show(2);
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

  if (search) {
    search.addEventListener("submit", function (event) {
      event.preventDefault();
      var input = search.querySelector('input[name="q"]');
      var query = input ? input.value.trim() : "";
      runSearch(query);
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

  if (back) back.addEventListener("click", function () { show(1); });

  if (profile) {
    profile.addEventListener("submit", function (event) {
      var form = event.target;
      if (!form || form.tagName !== "FORM") return;
      event.preventDefault();
      var submit = form.querySelector('button[type="submit"], .qw-primary');
      if (submit) {
        submit.disabled = true;
        submit.setAttribute("aria-busy", "true");
      }
      setStatus("Ouverture de votre cockpit…");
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
            if (profileFromHtml(html)) {
              setStatus("Vérifiez les champs signalés en rouge.", true);
              var firstError = profile.querySelector(".error, .form-errors");
              if (firstError) firstError.scrollIntoView({ block: "center", behavior: "smooth" });
            } else {
              window.location.href = response.url || profileUrl;
            }
          });
        })
        .catch(function () {
          setStatus("L'enregistrement a échoué. Vérifiez votre connexion et réessayez.", true);
        })
        .then(function () {
          if (submit) {
            submit.disabled = false;
            submit.removeAttribute("aria-busy");
          }
        });
    });
  }

  show(1);
})();
