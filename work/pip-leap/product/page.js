(() => {
  const control = document.getElementById("switch");
  const buttons = Array.from(control.querySelectorAll("button"));
  const cases = buttons.map(button => document.getElementById(button.getAttribute("aria-controls")));
  if (cases.length !== 3 || cases.some(item => !item)) return;
  function choose(index) {
    buttons.forEach((button, i) => {
      button.setAttribute("aria-pressed", String(i === index));
      cases[i].classList.toggle("inactive", i !== index);
    });
  }
  buttons.forEach((button, i) => button.addEventListener("click", () => choose(i)));
  choose(0);
  control.hidden = false;
})();
