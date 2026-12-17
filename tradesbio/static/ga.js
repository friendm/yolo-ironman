// Google Analytics for TradesBio's own pages (never the tradespeople's public pages). Loaded only when the server
// sets an ID; skipped when the browser sends Global Privacy Control. No inline script (strict CSP).
(function () {
  var me = document.currentScript;
  var id = me && me.getAttribute("data-ga-id");
  if (!id || navigator.globalPrivacyControl) return;
  window.dataLayer = window.dataLayer || [];
  function gtag() { window.dataLayer.push(arguments); }
  window.gtag = gtag;
  var s = document.createElement("script");
  s.async = true;
  s.src = "https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(id);
  document.head.appendChild(s);
  gtag("js", new Date());
  gtag("config", id);
})();
