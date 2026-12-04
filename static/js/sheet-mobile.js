/* Aperçu de facture sur mobile : même rendu A4 réduit que dans le wizard. */
(function () {
  "use strict";

  var stage = document.querySelector(".sheet-stage");
  if (!stage) return;
  var sheet = stage.querySelector(".sheet");
  if (!sheet) return;
  var mobile = window.matchMedia("(max-width: 767px)");
  var timer = null;

  function fit() {
    if (!mobile.matches) {
      stage.classList.remove("is-sheet-fit");
      stage.style.height = "";
      sheet.style.transform = "";
      sheet.style.transformOrigin = "";
      return;
    }
    stage.classList.add("is-sheet-fit");
    var width = stage.clientWidth;
    if (!width) return;
    var scale = width / 794;
    sheet.style.transformOrigin = "top left";
    sheet.style.transform = "scale(" + scale + ")";
    var height = Math.max(1123, sheet.scrollHeight || 0);
    stage.style.height = Math.round(height * scale) + "px";
  }

  function schedule() {
    window.clearTimeout(timer);
    timer = window.setTimeout(fit, 80);
  }

  window.addEventListener("resize", schedule);
  window.addEventListener("load", fit);
  if (mobile.addEventListener) mobile.addEventListener("change", schedule);
  else if (mobile.addListener) mobile.addListener(schedule);
  fit();
})();
