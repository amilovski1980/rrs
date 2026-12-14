/* Road Runner Solutions — interactions de la vitrine 2026. */
(function () {
  "use strict";

  /* ---------- Menu mobile ---------- */
  var burger = document.querySelector(".burger");
  var menu = document.getElementById("menu");
  if (burger && menu) {
    burger.addEventListener("click", function () {
      var open = menu.classList.toggle("open");
      burger.setAttribute("aria-expanded", open ? "true" : "false");
    });
    menu.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", function () {
        menu.classList.remove("open");
        burger.setAttribute("aria-expanded", "false");
      });
    });
  }

  /* ---------- Apparition au scroll ---------- */
  var reveals = document.querySelectorAll(".reveal");
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("in");
          io.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12 });
    reveals.forEach(function (el) { io.observe(el); });
  } else {
    reveals.forEach(function (el) { el.classList.add("in"); });
  }

  /* ---------- Sélecteur de société du cockpit ---------- */
  var COS = [
    {
      name: "Atelier Nord",
      meta: "SAS · TVA au réel normal",
      k: ["48 250 €", "7 320 €", "2 145 €"],
      docs: [
        ["F-2026-118", "Mairie de Villeurbanne", "Payée", "paid"],
        ["F-2026-119", "Groupe Lumen", "En attente", "wait"],
        ["D-2026-041", "Studio Okapi", "Devis", "new"]
      ]
    },
    {
      name: "Kora Conseil",
      meta: "SARL · TVA au réel simplifié",
      k: ["61 900 €", "12 400 €", "3 980 €"],
      docs: [
        ["F-2026-052", "Banque Sahel Invest", "Payée", "paid"],
        ["F-2026-053", "Coopérative Néré", "En attente", "wait"],
        ["D-2026-019", "Mme Diallo", "Devis", "new"]
      ]
    },
    {
      name: "Baya Food",
      meta: "SAS · Franchise en base de TVA",
      k: ["21 730 €", "1 860 €", "0 €"],
      docs: [
        ["F-2026-207", "Traiteur Teranga", "Payée", "paid"],
        ["F-2026-208", "Salon Afrique Expo", "En attente", "wait"],
        ["D-2026-077", "Mariage K. & A.", "Devis", "new"]
      ]
    }
  ];

  var buttons = document.querySelectorAll(".switch button");
  var docs = document.getElementById("docs");
  var auto = null;

  function showCompany(index) {
    var company = COS[index];
    if (!company || !docs) return;
    buttons.forEach(function (button, i) {
      button.setAttribute("aria-pressed", i === index ? "true" : "false");
    });
    var fields = ["co-name", "co-meta", "k1", "k2", "k3"].map(function (id) {
      return document.getElementById(id);
    }).filter(Boolean);
    fields.forEach(function (field) { field.classList.add("fade"); });
    docs.classList.add("fade");
    window.setTimeout(function () {
      if (fields[0]) fields[0].textContent = company.name;
      if (fields[1]) fields[1].textContent = company.meta;
      company.k.forEach(function (value, i) {
        if (fields[i + 2]) fields[i + 2].textContent = value;
      });
      docs.innerHTML = company.docs.map(function (doc) {
        return '<div class="doc"><span class="n">' + doc[0] + '</span>' +
          '<span class="c">' + doc[1] + '</span>' +
          '<span class="s s-' + doc[3] + '">' + doc[2] + '</span></div>';
      }).join("");
      fields.forEach(function (field) { field.classList.remove("fade"); });
      docs.classList.remove("fade");
    }, 180);
  }

  if (buttons.length && docs) {
    var current = 0;
    showCompany(0);
    auto = window.setInterval(function () {
      current = (current + 1) % COS.length;
      showCompany(current);
    }, 4200);
    buttons.forEach(function (button, index) {
      button.addEventListener("click", function () {
        if (auto) {
          window.clearInterval(auto);
          auto = null;
        }
        showCompany(index);
      });
    });
  }

  /* ---------- Démonstration Aminia ---------- */
  var messages = document.getElementById("msgs");
  var replay = document.getElementById("replay");
  var timers = [];
  var SCRIPT = [
    ["me", "Fais un devis pour Mme Diallo : accompagnement stratégie, 3 jours à 950 € HT."],
    ["ai", "C'est une mission de conseil, je la prépare dans <b>Kora Conseil SARL</b>, où Mme Diallo est déjà cliente.<div class=\"quote-card\"><div class=\"row\"><span class=\"from\">● Kora Conseil SARL</span><span>D-2026-019</span></div><hr><div class=\"row\"><span>Stratégie · 3 j × 950 €</span><span>2 850,00 €</span></div><div class=\"row\"><span>TVA 20 %</span><span>570,00 €</span></div><div class=\"row\"><b>Total TTC</b><b>3 420,00 €</b></div></div>"],
    ["me", "Parfait. Et le traiteur pour samedi, c'est sur Baya Food."],
    ["ai", "Noté, je passe sur <b>Baya Food SAS</b> (franchise en base, sans TVA). Dites-moi le nombre de couverts et je prépare le second devis."],
    ["me", "Envoie le premier à Mme Diallo."],
    ["ai", "Envoyé depuis Kora Conseil ✓ Je vous préviens dès qu'elle signe."]
  ];

  function addMessage(who, html) {
    var message = document.createElement("div");
    message.className = "msg " + who;
    message.innerHTML = html;
    messages.appendChild(message);
    window.requestAnimationFrame(function () { message.classList.add("on"); });
  }

  function play() {
    if (!messages) return;
    timers.forEach(function (timer) { window.clearTimeout(timer); });
    timers = [];
    messages.innerHTML = "";
    var delay = 300;
    SCRIPT.forEach(function (step) {
      var who = step[0];
      var html = step[1];
      if (who === "ai") {
        timers.push(window.setTimeout(function () {
          var typing = document.createElement("div");
          typing.className = "msg ai on";
          typing.id = "typing";
          typing.innerHTML = '<span class="typing"><i></i><i></i><i></i></span>';
          messages.appendChild(typing);
        }, delay));
        delay += 1100;
        timers.push(window.setTimeout(function () {
          var typing = document.getElementById("typing");
          if (typing) typing.remove();
          addMessage(who, html);
        }, delay));
      } else {
        timers.push(window.setTimeout(function () { addMessage(who, html); }, delay));
      }
      delay += who === "ai" ? 1700 : 900;
    });
  }

  if (messages) {
    if (replay) replay.addEventListener("click", play);
    if ("IntersectionObserver" in window) {
      var chatObserver = new IntersectionObserver(function (entries) {
        if (entries[0].isIntersecting) {
          play();
          chatObserver.disconnect();
        }
      }, { threshold: 0.4 });
      var chat = document.querySelector(".chat");
      if (chat) chatObserver.observe(chat);
    } else {
      play();
    }
  }
})();
