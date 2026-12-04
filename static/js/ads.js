// Google Ads tag, loaded only when the site has a Google Ads ID and the visitor hasn't opted out.
// No inline script (the CSP forbids it): the ID and any conversion come from data attributes and
// <meta name="ads-conversion"> tags the server renders.
(function () {
  var me = document.currentScript;
  var id = me && me.getAttribute("data-ads-id");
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
