(function () {
  "use strict";

  var strip = document.querySelector("[data-deadline-strip]");
  if (!strip) return;
  var key = strip.getAttribute("data-deadline-key") || "default";
  var close = strip.querySelector("[data-deadline-close]");
  var dialog = document.querySelector("[data-deadline-pref]");
  var choiceKey = "rrs-deadline-choice:" + key;
  var snoozeKey = "rrs-deadline-snooze:" + key;

  function get(name) {
    try { return window.localStorage.getItem(name) || ""; } catch (error) { return ""; }
  }

  function set(name, value) {
    try { window.localStorage.setItem(name, String(value)); } catch (error) { /* stockage indisponible */ }
  }

  function nextMidnight() {
    var date = new Date();
    date.setHours(24, 0, 0, 0);
    return date.getTime();
  }

  function hideStrip() {
    strip.hidden = true;
  }

  function closeDialog() {
    if (dialog) dialog.hidden = true;
  }

  function openDialog() {
    if (!dialog) return;
    dialog.hidden = false;
    var first = dialog.querySelector("[data-deadline-choice]");
    if (first) first.focus();
  }

  var choice = get(choiceKey);
  var snooze = Number(get(snoozeKey) || 0);
  var now = Date.now();

  if (choice === "never" || (choice === "daily" && snooze > now)) {
    hideStrip();
    return;
  }

  if (choice === "daily") {
    // Déjà choisi : l'échéance s'affiche une seule fois dans la journée.
    set(snoozeKey, nextMidnight());
  }

  if (close) {
    close.addEventListener("click", function () {
      hideStrip();
      if (choice === "daily") {
        set(snoozeKey, nextMidnight());
      } else if (!choice) {
        openDialog();
      } else {
        set(snoozeKey, nextMidnight());
      }
    });
  }

  if (dialog) {
    dialog.addEventListener("click", function (event) {
      if (event.target === dialog) {
        set(snoozeKey, nextMidnight());
        closeDialog();
      }
    });
    dialog.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        set(snoozeKey, nextMidnight());
        closeDialog();
      }
    });
    dialog.querySelectorAll("[data-deadline-choice]").forEach(function (button) {
      button.addEventListener("click", function () {
        var value = button.getAttribute("data-deadline-choice");
        set(choiceKey, value);
        set(snoozeKey, value === "daily" ? nextMidnight() : 0);
        closeDialog();
      });
    });
  }
})();
