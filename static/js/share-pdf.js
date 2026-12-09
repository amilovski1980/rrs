(function () {
  "use strict";

  function fallbackDownload(blob, name, url) {
    try {
      var link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = name || "facture.pdf";
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(function () { URL.revokeObjectURL(link.href); }, 10000);
    } catch (error) {
      window.location.href = url;
    }
  }

  function isIOS() {
    return (
      /iphone|ipad|ipod/i.test(navigator.userAgent || "") ||
      (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1)
    );
  }

  async function savePdf(button) {
    var url = button.getAttribute("data-pdf-url");
    var name = button.getAttribute("data-pdf-name") || "facture.pdf";
    var original = button.textContent;
    if (!url) return;
    button.disabled = true;
    button.textContent = "Préparation…";
    try {
      if (isIOS() && navigator.share) {
        var response = await fetch(url, { credentials: "same-origin" });
        if (!response.ok) throw new Error("pdf-" + response.status);
        var blob = await response.blob();
        var file = new File([blob], name, { type: "application/pdf" });
        if (navigator.canShare && navigator.canShare({ files: [file] })) {
          // Feuille de partage iOS : « Enregistrer dans Fichiers » laisse
          // choisir le dossier, au lieu d'afficher le PDF en plein écran.
          await navigator.share({ files: [file], title: name });
          return;
        }
      }
      var link = document.createElement("a");
      link.href = url;
      link.download = name;
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch (error) {
      if (!error || error.name !== "AbortError") {
        // Repli : l'URL directe est servie en pièce jointe par le serveur.
        // Safari iOS affiche alors sa demande de téléchargement.
        try { window.location.href = url; } catch (e) { /* ignore */ }
        button.textContent = "Téléchargement…";
        window.setTimeout(function () { button.textContent = original; }, 1800);
      }
    } finally {
      button.disabled = false;
      if (button.textContent === "Préparation…") button.textContent = original;
    }
  }

  async function sharePdf(button) {
    var url = button.getAttribute("data-pdf-url");
    var name = button.getAttribute("data-pdf-name") || "facture.pdf";
    var original = button.textContent;
    if (!url) return;
    button.disabled = true;
    button.textContent = "Préparation…";
    try {
      var response = await fetch(url, { credentials: "same-origin" });
      if (!response.ok) throw new Error("pdf-" + response.status);
      var blob = await response.blob();
      var file = new File([blob], name, { type: "application/pdf" });
      if (navigator.canShare && navigator.canShare({ files: [file] })) {
        await navigator.share({
          files: [file],
          title: name,
          text: "Votre facture Road Runner Solutions.",
        });
      } else {
        fallbackDownload(blob, name, url);
      }
    } catch (error) {
      if (!error || error.name !== "AbortError") {
        button.textContent = "Partage indisponible";
        window.setTimeout(function () { button.textContent = original; }, 1800);
      }
    } finally {
      button.disabled = false;
      if (button.textContent === "Préparation…") button.textContent = original;
    }
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest && event.target.closest("[data-share-pdf]");
    if (!button) return;
    event.preventDefault();
    sharePdf(button);
  });

  document.addEventListener("click", function (event) {
    var button = event.target.closest && event.target.closest("[data-save-pdf]");
    if (!button) return;
    event.preventDefault();
    savePdf(button);
  });
})();
