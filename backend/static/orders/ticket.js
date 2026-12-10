const printButton = document.querySelector("[data-print-ticket]");

if (printButton) {
  printButton.hidden = false;
  printButton.addEventListener("click", () => window.print());
}
