(() => {
  const integerFormat = new Intl.NumberFormat("es-MX");

  function cents(value) {
    if (typeof value !== "string") return null;
    const trimmed = value.trim();
    const normalized = trimmed.startsWith(".") ? "0" + trimmed : trimmed;
    if (!/^\d+(?:\.\d{1,2})?$/.test(normalized)) return null;
    const [whole, fraction = ""] = normalized.split(".");
    return BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"));
  }

  function pesos(value) {
    return `$${integerFormat.format(value / 100n)}.${String(value % 100n).padStart(2, "0")}`;
  }

  function updateCashChange(form, preview, targetCents, methodChanged) {
    const methodField = form.elements.method;
    const tenderedField = form.elements.tendered_amount;
    const changeRow = preview.querySelector("[data-cash-change-row]");
    const changeLabel = preview.querySelector("[data-cash-change-label]");
    const changeOutput = preview.querySelector("[data-cash-change-output]");
    if (!methodField || !tenderedField) return;

    const tenderedRow = tenderedField.closest("p");
    const isCash = methodField.value === "cash";
    if (!isCash && methodChanged) {
      tenderedField.value = "";
    }
    if (tenderedRow) {
      const hasServerError = Boolean(tenderedRow.previousElementSibling?.classList.contains("errorlist"));
      tenderedRow.hidden = !isCash && !hasServerError;
    }
    if (!changeRow || !changeLabel || !changeOutput) return;

    if (!isCash || targetCents === null || targetCents <= 0n || !tenderedField.value.trim()) {
      changeOutput.value = "";
      changeRow.hidden = true;
      changeRow.removeAttribute("data-insufficient");
      return;
    }

    const received = cents(tenderedField.value);
    if (received === null) {
      changeOutput.value = "";
      changeRow.hidden = true;
      changeRow.removeAttribute("data-insufficient");
      return;
    }

    if (received >= targetCents) {
      changeLabel.textContent = "Cambio a devolver";
      changeOutput.value = pesos(received - targetCents);
      changeRow.removeAttribute("data-insufficient");
    } else {
      changeLabel.textContent = "Faltan para cubrir";
      changeOutput.value = pesos(targetCents - received);
      changeRow.setAttribute("data-insufficient", "true");
    }
    changeRow.hidden = false;
  }

  function update(form, { methodChanged = false } = {}) {
    const preview = form?.querySelector("[data-pay-preview]");
    if (!preview) return;
    const output = preview.querySelector("[data-payment-total]");
    const { amount, parts } = form.elements;
    let label = "";
    let targetCents = preview.dataset.paymentAmount ? cents(preview.dataset.paymentAmount) : null;

    if (amount) {
      const value = cents(amount.value);
      targetCents = value;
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
    } else if (!preview.dataset.paymentAmount) {
      const fields = form.querySelectorAll("[data-unit-cents]");
      if ([...fields].every((field) => field.validity.valid && /^\d*$/.test(field.value))) {
        targetCents = [...fields].reduce(
          (total, field) => total + BigInt(field.value || 0) * BigInt(field.dataset.unitCents),
          0n,
        );
        label = pesos(targetCents);
      }
    }

    if (output) {
      output.value = label;
      output.closest("[data-payment-result]").hidden = !label;
    }
    updateCashChange(form, preview, targetCents, methodChanged);
  }

  function initialize(area) {
    for (const summary of area.querySelectorAll("[data-pay-preview]")) update(summary.closest("form"));
  }

  document.addEventListener("DOMContentLoaded", () => initialize(document));
  document.addEventListener("htmx:afterSwap", ({ detail }) => initialize(detail.elt));
  document.addEventListener("input", ({ target }) => {
    if (target.matches("[name=amount], [name=parts], [name=tendered_amount], [data-unit-cents]")) update(target.form);
  });
  document.addEventListener("change", ({ target }) => {
    if (target.matches("[name=method]")) update(target.form, { methodChanged: true });
  });
})();
