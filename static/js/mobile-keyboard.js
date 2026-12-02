(function () {
  "use strict";

  var viewport = window.visualViewport;
  if (!viewport) return;
  var root = document.documentElement;
  var mobile = window.matchMedia("(max-width: 900px)");
  var baseline = Math.max(window.innerHeight, viewport.height);
  var timer = null;

  function update() {
    if (!mobile.matches) {
      root.classList.remove("keyboard-open");
      return;
    }
    var current = Math.min(window.innerHeight, viewport.height);
    if (current > baseline) baseline = current;
    var gap = baseline - current;
    root.classList.toggle("keyboard-open", gap > 120);
  }

  function schedule() {
    window.clearTimeout(timer);
    timer = window.setTimeout(update, 60);
  }

  viewport.addEventListener("resize", schedule);
  viewport.addEventListener("scroll", schedule);
  window.addEventListener("resize", schedule);
  window.addEventListener("orientationchange", function () {
    baseline = Math.max(window.innerHeight, viewport.height);
    window.setTimeout(update, 260);
  });
  if (mobile.addEventListener) mobile.addEventListener("change", schedule);
  else if (mobile.addListener) mobile.addListener(schedule);
  update();
})();
