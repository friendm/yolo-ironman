// Coverage map: covered states light up one after another when the map scrolls into view, and show their
// name and number of areas on hover or keyboard focus. Without JavaScript the states are simply lit.
(() => {
  const map = document.querySelector("[data-coverage-map]");
  if (!map) return;
  const states = [...map.querySelectorAll(".st.on")];
  const tip = map.querySelector(".map-tip");
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (!still && "IntersectionObserver" in window) {
    // West to east, so the lights sweep across the country.
    const order = states
      .map((el) => ({ el, x: el.getBBox().x }))
      .sort((a, b) => a.x - b.x);
    order.forEach(({ el }, i) => el.style.setProperty("--i", i));
    map.classList.add("will-reveal");
    const seen = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          map.classList.add("revealed");
          seen.disconnect();
        }
      },
      { threshold: 0.35 },
    );
    seen.observe(map);
  }

  const show = (el) => {
    const n = Number(el.dataset.areas);
    tip.textContent = `${el.dataset.name} · ${n} ${n === 1 ? "area" : "areas"}`;
    const box = el.getBoundingClientRect();
    const frame = map.getBoundingClientRect();
    tip.style.left = `${box.left + box.width / 2 - frame.left}px`;
    tip.style.top = `${box.top - frame.top}px`;
    tip.hidden = false;
  };
  const hide = () => {
    tip.hidden = true;
  };
  states.forEach((el) => {
    el.addEventListener("mouseenter", () => show(el));
    el.addEventListener("focus", () => show(el));
    el.addEventListener("mouseleave", hide);
    el.addEventListener("blur", hide);
  });
})();
