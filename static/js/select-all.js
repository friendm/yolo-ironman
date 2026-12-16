// "Select all" / "Clear all" for a checkbox list (the lead types). The button stays hidden without JavaScript.
document.querySelectorAll("[data-select-all]").forEach((button) => {
  const boxes = [...button.closest("fieldset").querySelectorAll('input[type="checkbox"]')];
  const refresh = () => {
    button.textContent = boxes.every((b) => b.checked) ? "Clear all" : "Select all";
  };
  button.addEventListener("click", () => {
    const check = !boxes.every((b) => b.checked);
    boxes.forEach((b) => {
      b.checked = check;
    });
    refresh();
  });
  boxes.forEach((b) => b.addEventListener("change", refresh));
  button.hidden = false;
  refresh();
});
