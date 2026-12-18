// Reddit Ads pixel, loaded only when the site has a pixel ID and the visitor hasn't opted out (our opt-out cookie
// and Global Privacy Control are checked on the server; GPC again here). No inline script (the CSP forbids it):
// the ID comes from a data attribute and conversions from <meta name="reddit-event"> tags the server renders.
(function () {
  var me = document.currentScript;
  var pixelId = me && me.getAttribute("data-pixel-id");
  if (!pixelId || navigator.globalPrivacyControl) return;

  // Reddit's base code: a queue that pixel.js replays once it has loaded.
  var rdt = (window.rdt = function () {
    rdt.sendEvent ? rdt.sendEvent.apply(rdt, arguments) : rdt.callQueue.push(arguments);
  });
  rdt.callQueue = [];
  var s = document.createElement("script");
  s.async = true;
  s.src = "https://www.redditstatic.com/ads/pixel.js";
  document.head.appendChild(s);

  rdt("init", pixelId);
  rdt("track", "PageVisit");

  var tags = document.querySelectorAll('meta[name="reddit-event"]');
  for (var i = 0; i < tags.length; i++) {
    var t = tags[i];
    var data = {};
    var value = t.getAttribute("data-value");
    if (value) { data.value = parseFloat(value); data.currency = t.getAttribute("data-currency") || "USD"; }
    var id = t.getAttribute("data-conversion-id");
    if (id) data.conversionId = id;  // Reddit drops repeats with the same ID (a reloaded thanks page)
    rdt("track", t.getAttribute("content"), data);
  }
})();
