(function () {
  "use strict";

  var root = document.querySelector("[data-signup-wizard]");
  if (!root) return;
  var form = root.querySelector("[data-signup-wizard-form]");
  var steps = Array.prototype.slice.call(root.querySelectorAll("[data-sf-substep]"));
  var back = root.querySelector("[data-sw-back]");
  var next = root.querySelector("[data-sw-next]");
  var submit = root.querySelector("[data-sw-submit]");
  var label = root.querySelector("[data-sw-step]");
  var bar = root.querySelector("[data-sw-bar]");
  if (!form || !steps.length) return;

  var index = 0;
  var total = 4;

  function paint() {
    steps.forEach(function (step, position) {
      step.hidden = position !== index;
    });
    var display = 2 + index;
    if (label) label.textContent = String(display);
    if (bar) bar.style.width = Math.round((display / total) * 100) + "%";
    if (back) back.hidden = false;
    if (next) next.hidden = index >= steps.length - 1;
    if (submit) submit.hidden = index < steps.length - 1;
    var left = root.querySelector(".qw-left");
    if (left) left.scrollTop = 0;
  }

  function validStep(step) {
    var fields = step.querySelectorAll("input, select, textarea");
    for (var position = 0; position < fields.length; position += 1) {
      var field = fields[position];
      if (field.disabled || field.type === "hidden") continue;
      if (!field.checkValidity()) {
        field.reportValidity();
        return false;
      }
    }
    return true;
  }

  var firstError = root.querySelector("[data-sf-substep] .error");
  if (firstError) {
    var errorStep = firstError.closest("[data-sf-substep]");
    if (errorStep) index = Number(errorStep.getAttribute("data-sf-substep")) || 0;
  } else {
    var globalErrors = root.querySelector(".form-errors");
    if (globalErrors && /mot de passe/i.test(globalErrors.textContent || "")) {
      index = Math.min(steps.length - 1, 2);
    }
  }
  paint();

  function advance() {
    if (!validStep(steps[index]) || index >= steps.length - 1) return;
    index += 1;
    paint();
  }

  if (next) next.addEventListener("click", advance);
  root.querySelectorAll("[data-sw-inline-next]").forEach(function (button) {
    button.addEventListener("click", advance);
  });

  if (back) {
    back.addEventListener("click", function () {
      if (index > 0) {
        index -= 1;
        paint();
        return;
      }
      window.location.href = root.getAttribute("data-sw-landing") || "/#recherche";
    });
  }

  form.addEventListener("submit", function () {
    var progress = root.querySelector("[data-sf-create-progress]");
    if (progress) progress.hidden = false;
    if (submit) {
      submit.disabled = true;
      submit.setAttribute("aria-busy", "true");
      submit.textContent = "Création en cours…";
    }
  });
})();
