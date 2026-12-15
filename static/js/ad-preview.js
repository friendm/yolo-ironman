// Live preview on the Advertise page: copy what the advertiser types into the sample digest beside the
// form, and show how many characters are left. Works without it too (the Preview button renders it).
(function () {
  var fields = ["company", "headline", "body", "link_text"];
  fields.forEach(function (name) {
    var input = document.getElementById("id_" + name);
    var targets = document.querySelectorAll('[data-preview="' + name + '"]');
    if (!input || !targets.length) return;
    var max = parseInt(input.getAttribute("maxlength") || "0", 10);
    var counter = null;
    if (max) {
      counter = document.createElement("span");
      counter.className = "char-count";
      input.parentNode.appendChild(counter);
    }
    function update() {
      var text = input.value.trim();
      targets.forEach(function (t) { t.textContent = text || t.getAttribute("data-placeholder"); });
      if (counter) {
        var left = max - input.value.length;
        counter.textContent = left + " characters left";
        counter.classList.toggle("low", left < 15);
      }
    }
    input.addEventListener("input", update);
    update();
  });
})();

// The chosen image, shown in the preview straight from the file (nothing is uploaded until they pay).
(function () {
  var input = document.getElementById("id_image");
  var img = document.querySelector("[data-preview-image]");
  if (!input || !img) return;
  var current = null;
  input.addEventListener("change", function () {
    if (current) URL.revokeObjectURL(current);
    var file = input.files && input.files[0];
    if (!file || !/^image\/(jpeg|png|webp)$/.test(file.type)) {
      img.hidden = true;
      current = null;
      return;
    }
    current = URL.createObjectURL(file);
    img.src = current;
    img.hidden = false;
  });
})();
