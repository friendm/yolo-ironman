// Google Tag Manager for TradesBio's own pages (never the tradespeople's public pages), skipped when the browser
// sends Global Privacy Control. No inline script (the CSP forbids it), so Google's snippet
// lives here; the container ID is hardcoded.
(function () {
  if (navigator.globalPrivacyControl) return;
  window.dataLayer = window.dataLayer || [];
  function gtag() { window.dataLayer.push(arguments); }
  window.gtag = window.gtag || gtag;
  // Starts the container's page-view triggers ("All Pages").
  window.dataLayer.push({ "gtm.start": new Date().getTime(), event: "gtm.js" });
  gtag("js", new Date());

  var s = document.createElement("script");
  s.async = true;
  s.src = "https://www.googletagmanager.com/gtm.js?id=GTM-TFMHNJX8";
  document.head.appendChild(s);
})();
