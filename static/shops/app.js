// Every form also works with JavaScript disabled.
const waitMessage = document.querySelector("[data-retry-seconds]");
if (waitMessage) {
    const button = waitMessage.closest("form").querySelector("button.primary");
    const deadline = Date.now() + Number(waitMessage.dataset.retrySeconds) * 1000;
    const tick = () => {
        const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
        button.disabled = remaining > 0;
        if (!remaining) {
            waitMessage.hidden = true;
            if (waitMessage.parentElement.childElementCount === 1) waitMessage.parentElement.hidden = true;
            return;
        }
        const seconds = String(remaining % 60).padStart(2, "0");
        waitMessage.textContent = `${waitMessage.dataset.retryLabel} ${Math.floor(remaining / 60)}:${seconds}`;
        setTimeout(tick, 1000);
    };
    tick();
}

for (const button of document.querySelectorAll("[data-password]")) {
    const input = document.getElementById(button.getAttribute("aria-controls"));
    button.hidden = false;
    button.addEventListener("click", () => {
        const show = input.type === "password";
        input.type = show ? "text" : "password";
        button.setAttribute("aria-label", show ? button.dataset.hide : button.dataset.show);
        button.classList.toggle("showing", show);
    });
}

const fittingPicker = document.querySelector("[data-order-measurements]");
if (fittingPicker) {
    const {garment, measurement} = fittingPicker.closest("form").elements;
    const groups = JSON.parse(document.getElementById("order-measurements").textContent);
    const help = fittingPicker.querySelector("[data-measurement-help]");
    const copyHint = help.textContent;
    const empty = measurement.options[0];

    function showMeasurements() {
        const selected = measurement.value;
        const choices = groups[garment.value] || [];
        measurement.replaceChildren(empty);
        for (const [id, label] of choices) {
            measurement.add(new Option(label, id, false, id === selected));
        }
        measurement.disabled = !choices.length;
        help.textContent = !garment.value ? help.dataset.choose : choices.length ? copyHint : help.dataset.empty;
    }

    garment.addEventListener("change", showMeasurements);
    window.addEventListener("pageshow", showMeasurements);
    showMeasurements();
}

const preview = document.querySelector("[data-order-preview]");
if (preview) {
    const form = preview.closest("form");
    const price = form.elements.unit_price;
    const quantity = form.elements.quantity;
    const deposit = form.elements.deposit;
    const balance = form.querySelector("[data-balance-preview]");
    const showTotal = () => {
        preview.hidden = !price.value || !quantity.value || !price.validity.valid || !quantity.validity.valid;
        if (balance) balance.hidden = true;
        if (preview.hidden) return;
        const total = Math.round(price.valueAsNumber * 100) * quantity.valueAsNumber;
        preview.querySelector("output").value = (total / 100).toFixed(2);
        if (!balance || !deposit.validity.valid) return;
        const paid = deposit.value ? Math.round(deposit.valueAsNumber * 100) : 0;
        if (paid > total) return;
        const due = balance.hasAttribute("data-paid-in-full") ? 0 : total - paid;
        balance.querySelector("output").value = (due / 100).toFixed(2);
        balance.hidden = false;
    };
    form.addEventListener("input", showTotal);
    window.addEventListener("pageshow", showTotal);
    showTotal();
}

const copyCode = document.querySelector("[data-copy-code]");
if (copyCode && navigator.clipboard) {
    copyCode.hidden = false;
    const label = copyCode.textContent;
    copyCode.addEventListener("click", async () => {
        if (copyCode.hasAttribute("aria-busy")) return;
        copyCode.setAttribute("aria-busy", "true");
        try {
            await navigator.clipboard.writeText(document.getElementById("device-id").textContent);
            copyCode.textContent = copyCode.dataset.done;
            setTimeout(() => { copyCode.textContent = label; }, 2200);
        } catch {
            // Manual selection remains available if clipboard access is denied.
            copyCode.hidden = true;
        } finally {
            copyCode.removeAttribute("aria-busy");
        }
    });
}
