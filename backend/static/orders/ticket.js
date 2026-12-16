const printButton = document.querySelector("[data-print-ticket]");

if (printButton) {
  printButton.hidden = false;
  printButton.addEventListener("click", () => {
    const returnLink = document.querySelector("[data-paid-account-return]");
    if (returnLink) window.addEventListener("afterprint", () => location.assign(returnLink.href), { once: true });
    window.print();
  });
}
