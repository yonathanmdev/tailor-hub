// Shared by the customer fitting and the shop's size chart editor.
for (const form of document.querySelectorAll("form[data-sizing]")) {
    const garment = form.elements.garment;
    const fields = [...form.querySelectorAll("[data-size-field]")];
    const suggestions = JSON.parse(document.getElementById("garment-fields").textContent);
    const toggle = form.querySelector("[data-show-all]");
    const unit = form.elements.unit;
    const error = form.querySelector("[data-conversion-error]");
    const size = form.elements.standard_size;
    const charts = size ? JSON.parse(document.getElementById("shop-sizes").textContent) : {};
    const chartHelp = form.querySelector("[data-chart-help]");
    const originals = new WeakMap();
    let currentUnit = unit.value;
    let currentSize = size?.value;
    let expanded = false;

    function showFields() {
        const suggested = suggestions[garment.value];
        toggle.hidden = !suggested || suggested.length === fields.length;
        toggle.textContent = expanded ? toggle.dataset.fewer : toggle.dataset.all;
        toggle.setAttribute("aria-expanded", String(expanded));
        for (const field of fields) {
            const input = field.querySelector("input");
            // Keep older fittings, overrides and errors visible, even after a garment change.
            field.hidden = !expanded && suggested && !suggested.includes(input.name)
                && !input.value && input.validity.valid && !field.querySelector(".errorlist");
        }
        for (const group of form.querySelectorAll(".size-groups fieldset")) {
            group.hidden = !group.querySelector("[data-size-field]:not([hidden])");
        }
        form.dispatchEvent(new Event("garmentchange"));
    }

    function showSizes() {
        if (!size) return;
        const available = charts[garment.value];
        for (const option of size.options) {
            // A saved fitting can still refer to a size the owner removed.
            option.disabled = !!option.value && option.value !== size.value && !available?.[option.value];
            option.hidden = option.disabled;
        }
        chartHelp.hidden = !garment.value;
        chartHelp.textContent = available ? chartHelp.dataset.available : chartHelp.dataset.empty;
    }

    function showUnits() {
        for (const label of form.querySelectorAll("[data-size-unit]")) label.textContent = currentUnit;
    }

    // Work in hundredths. Keep the original per input so toggling units doesn't accumulate rounding.
    function converted(original, target) {
        if (original.unit === target) return original.value;
        const hundredths = Math.round(Number(original.value) * 100);
        const result = target === "cm" ? Math.round(hundredths * 254 / 100) : Math.round(hundredths * 100 / 254);
        return result >= 1 && result <= 99999 ? String(result / 100) : null;
    }

    unit.addEventListener("change", () => {
        error.hidden = true;
        const changes = [];
        for (const input of form.querySelectorAll("input[type=number]")) {
            if (!input.value && !input.validity.badInput) continue;
            const original = originals.get(input) || {unit: currentUnit, value: input.value};
            const value = converted(original, unit.value);
            if (!input.validity.valid || value === null) {
                unit.value = currentUnit;
                error.hidden = false;
                return;
            }
            changes.push({input, original, value});
        }
        for (const {input, original, value} of changes) {
            originals.set(input, original);
            input.value = value;
        }
        currentUnit = unit.value;
        showUnits();
    });

    form.addEventListener("input", event => {
        originals.delete(event.target);
        if (event.target.type === "number") error.hidden = true;
    });

    size?.addEventListener("change", () => {
        error.hidden = true;
        const chart = charts[garment.value]?.[size.value];
        if (chart) {
            const updates = Object.entries(chart.sizes).map(([name, raw]) => {
                const input = form.elements.namedItem(name);
                const original = {value: raw, unit: chart.unit};
                return {input, original, value: converted(original, currentUnit)};
            });
            if (updates.some(update => update.value === null)) {
                error.hidden = false;
                size.value = currentSize;
                return;
            }
            const overwrite = updates.some(({input, value}) =>
                input.validity.badInput || (input.value && input.valueAsNumber !== Number(value)));
            if (overwrite && !window.confirm(chartHelp.dataset.confirm)) {
                size.value = currentSize;
                return;
            }
            for (const {input, original, value} of updates) {
                input.value = value;
                originals.set(input, original);
            }
        }
        currentSize = size.value;
        showSizes();
        showFields();
    });

    garment.addEventListener("change", () => {
        expanded = false;
        if (size) size.value = currentSize = "";
        showSizes();
        showFields();
    });
    toggle.addEventListener("click", () => {
        expanded = !expanded;
        showFields();
    });

    const add = form.querySelector("[data-add-custom]");
    if (add) {
        const rows = form.querySelector("[data-custom-rows]");
        const template = form.querySelector("[data-custom-template]");
        add.hidden = false;
        for (const button of rows.querySelectorAll("[data-remove-custom]")) button.hidden = false;
        add.addEventListener("click", () => {
            const row = template.content.firstElementChild.cloneNode(true);
            row.querySelector("[data-remove-custom]").hidden = false;
            rows.append(row);
            showUnits();
            row.querySelector("input").focus();
        });
        rows.addEventListener("click", event => {
            if (!event.target.closest("[data-remove-custom]")) return;
            event.target.closest(".custom-row").remove();
            add.focus();
        });
    }

    form.querySelector("[data-conversion-help]").hidden = false;
    window.addEventListener("pageshow", () => {
        currentUnit = unit.value;
        currentSize = size?.value;
        showUnits();
        showSizes();
        showFields();
    });
    showUnits();
    showSizes();
    showFields();
}
