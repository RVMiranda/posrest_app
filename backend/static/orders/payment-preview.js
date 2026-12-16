(() => {
  const integerFormat = new Intl.NumberFormat("es-MX");

  function cents(value) {
    if (value.startsWith(".")) value = "0" + value;
    if (!/^\d+(?:\.\d{1,2})?$/.test(value)) return null;
    const [whole, fraction = ""] = value.split(".");
    return BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"));
  }

  function pesos(value) {
    return `$${integerFormat.format(value / 100n)}.${String(value % 100n).padStart(2, "0")}`;
  }

  function update(form) {
    const preview = form?.querySelector("[data-pay-preview]");
    const output = preview?.querySelector("[data-payment-total]");
    if (!output) return;
    const { amount, parts } = form.elements;
    let label = "";
    if (amount) {
      const value = cents(amount.value);
      if (value !== null) label = pesos(value);
    } else if (parts) {
      const available = cents(preview.dataset.available);
      if (available !== null && /^\d+$/.test(parts.value) && parts.validity.valid) {
        const count = BigInt(parts.value);
        const perPart = available / count;
        const remainder = available % count;
        if (!perPart) label = "Saldo insuficiente para estas partes";
        else if (remainder) label = `${remainder} × ${pesos(perPart + 1n)} y ${count - remainder} × ${pesos(perPart)}`;
        else label = `${count} × ${pesos(perPart)}`;
      }
    } else {
      const fields = form.querySelectorAll("[data-unit-cents]");
      if ([...fields].every((field) => field.validity.valid && /^\d*$/.test(field.value))) {
        label = pesos([...fields].reduce((total, field) => total + BigInt(field.value || 0) * BigInt(field.dataset.unitCents), 0n));
      }
    }
    output.value = label;
    output.closest("[data-payment-result]").hidden = !label;
  }

  function initialize(area) {
    for (const summary of area.querySelectorAll("[data-pay-preview]")) update(summary.closest("form"));
  }

  document.addEventListener("DOMContentLoaded", () => initialize(document));
  document.addEventListener("htmx:afterSwap", ({ detail }) => initialize(detail.elt));
  document.addEventListener("input", ({ target }) => {
    if (target.matches("[name=amount], [name=parts], [data-unit-cents]")) update(target.form);
  });
})();
