(() => {
  const print = document.querySelector("[data-recipe-print]");
  if (print) {
    print.hidden = false;
    print.addEventListener("click", () => window.print());
  }

  const editor = document.querySelector("[data-recipe-editor]");
  if (!editor) return;
  const list = editor.querySelector("[data-ingredient-rows]");
  const template = editor.querySelector("[data-ingredient-template]");
  const total = editor.querySelector('[name="ingredients-TOTAL_FORMS"]');
  const maximum = Number(editor.querySelector('[name="ingredients-MAX_NUM_FORMS"]').value);
  const add = editor.querySelector("[data-add-ingredient]");
  const status = editor.querySelector("[data-ingredient-status]");
  const rows = () => [...list.querySelectorAll("[data-ingredient-row]")].filter(row => !row.hidden);
  const field = (row, key) => row.querySelector(`[name$="-${key}"]`);
  const button = (row, action) => row.querySelector(`[data-ingredient-action="${action}"]`);

  function layout({ assignOrder = false } = {}) {
    const visible = rows();
    visible.forEach((row, position) => {
      row.querySelector("[data-ingredient-legend]").textContent = `Ingrediente ${position + 1}`;
      if (assignOrder) {
        const hasContent = ["name", "quantity_text", "notes"].some(key => field(row, key).value.trim());
        field(row, "ORDER").value = hasContent ? String(position + 1) : "";
      }
      row.querySelector(".ingredient-buttons").hidden = false;
      for (const [action, label] of [["up", "Subir"], ["down", "Bajar"], ["remove", "Quitar"]]) {
        button(row, action).setAttribute("aria-label", `${label} ingrediente ${position + 1}`);
      }
      button(row, "up").disabled = position === 0;
      button(row, "down").disabled = position === visible.length - 1;
      button(row, "remove").disabled = visible.length <= 1;
    });
    add.disabled = visible.length >= maximum || Number(total.value) >= 200;
  }

  // The input indices identify submitted forms. Moving a row changes its ORDER, not its index.
  for (const row of list.querySelectorAll("[data-ingredient-row]")) {
    row.hidden = field(row, "DELETE").checked;
  }
  const positionOf = row => Number(field(row, "ORDER").value) || Number.MAX_SAFE_INTEGER;
  list.append(...rows().sort((left, right) => positionOf(left) - positionOf(right)));
  editor.dataset.enhanced = "true";
  layout();

  add.addEventListener("click", event => {
    event.preventDefault();
    const index = Number(total.value);
    const fragment = document.createElement("template");
    fragment.innerHTML = template.innerHTML.replaceAll("__prefix__", String(index));
    const row = fragment.content.firstElementChild;
    list.append(row);
    total.value = String(index + 1);
    layout();
    field(row, "name").focus();
    status.textContent = "Fila agregada.";
  });

  list.addEventListener("input", event => {
    const row = event.target.closest("[data-ingredient-row]");
    if (row && !field(row, "ORDER").value) layout({ assignOrder: true });
  });

  list.addEventListener("click", event => {
    const control = event.target.closest("[data-ingredient-action]");
    if (!control) return;
    const row = control.closest("[data-ingredient-row]");
    const visible = rows();
    const position = visible.indexOf(row);
    const action = control.dataset.ingredientAction;
    if (action === "remove") {
      field(row, "DELETE").checked = true;
      row.hidden = true;
      field(visible[position + 1] ?? visible[position - 1], "name").focus();
    } else if (action === "up") {
      list.insertBefore(row, visible[position - 1]);
    } else {
      visible[position + 1].after(row);
    }
    layout({ assignOrder: true });
    if (action !== "remove") (control.disabled ? field(row, "name") : control).focus();
    status.textContent = action === "remove" ? "Fila retirada." : "Orden actualizado.";
  });

  const kinds = editor.querySelectorAll('[name="kind"]');
  if (!kinds.length) return;
  function showIdentity() {
    const menu = editor.querySelector('[name="kind"]:checked')?.value === "menu";
    for (const [group, hidden] of [["internal-title", menu], ["menu-product", !menu]]) {
      const panel = editor.querySelector(`[data-${group}]`);
      panel.hidden = hidden;
      for (const control of panel.querySelectorAll("input, select, button")) control.disabled = hidden;
    }
  }
  for (const choice of kinds) choice.addEventListener("change", showIdentity);
  showIdentity();
})();
