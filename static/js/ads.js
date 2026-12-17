// Google's tag (gtag.js) for Google Ads and/or Google Analytics, loaded only when the site has an ID for one and
// the visitor hasn't opted out. No inline script (the CSP forbids it): the IDs come from data attributes and any
// conversion from <meta name="ads-conversion"> tags the server renders.
(function () {
  var me = document.currentScript;
  var adsId = me && me.getAttribute("data-ads-id");
  var gaId = me && me.getAttribute("data-ga-id");
  if ((!adsId && !gaId) || navigator.globalPrivacyControl) return;

  window.dataLayer = window.dataLayer || [];
  function gtag() { window.dataLayer.push(arguments); }
  window.gtag = gtag;

  var s = document.createElement("script");
  s.async = true;
  s.src = "https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(gaId || adsId);
  document.head.appendChild(s);

  gtag("js", new Date());
  if (gaId) gtag("config", gaId);
  if (!adsId) return;
  gtag("config", adsId);

  var tags = document.querySelectorAll('meta[name="ads-conversion"]');
  for (var i = 0; i < tags.length; i++) {
    var t = tags[i];
    var event = { send_to: t.getAttribute("content") };
    var value = t.getAttribute("data-value");
    if (value) { event.value = parseFloat(value); event.currency = t.getAttribute("data-currency") || "USD"; }
    var tx = t.getAttribute("data-transaction");
    if (tx) event.transaction_id = tx;  // Google drops repeats with the same ID (a reloaded thanks page)
    gtag("event", "conversion", event);
  }
})();
