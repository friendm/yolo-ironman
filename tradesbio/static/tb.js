// TradesBio: copy-link buttons, confirm-before-submit forms and the setup's link ideas. No inline scripts (strict CSP).
(() => {
  document.querySelectorAll("[data-copy]").forEach((button) => {
    if (!navigator.clipboard) return;
    button.hidden = false;
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(button.dataset.copy);
        const label = button.textContent;
        button.textContent = "Copied";
        setTimeout(() => (button.textContent = label), 1500);
      } catch (_) {
        /* the page link is still shown for copying by hand */
      }
    });
  });
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });
  // Setup, links step: an idea button fills in the link's name and a sample address, then focuses the address.
  const label = document.querySelector("#id_link-label");
  const url = document.querySelector("#id_link-url");
  document.querySelectorAll("[data-fill-label]").forEach((button) => {
    button.addEventListener("click", () => {
      if (!label || !url) return;
      label.value = button.dataset.fillLabel;
      if (button.dataset.fillPlaceholder) url.placeholder = button.dataset.fillPlaceholder;
      document.querySelectorAll("[data-fill-label]").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      url.focus();
    });
  });
  // Setup, colours step: show the picked theme in the preview straight away.
  const preview = document.querySelector(".setup-side .phone");
  document.querySelectorAll('input[name="page-theme"]').forEach((radio) => {
    radio.addEventListener("change", () => {
      if (!preview) return;
      preview.className = preview.className.replace(/\btheme-[a-z]+/, `theme-${radio.value}`);
    });
  });
})();
