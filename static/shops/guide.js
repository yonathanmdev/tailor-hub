for (const guide of document.querySelectorAll(".measurement-guide")) {
    const form = guide.closest("form[data-sizing]");
    const picker = guide.querySelector("[data-guide-label]");
    const hint = guide.querySelector("[data-guide-hint]");
    const paths = new Map();
    for (const path of guide.querySelectorAll("[data-guide-for]")) {
        const name = path.dataset.guideFor;
        path.id = "guide-" + name;
        paths.set(name, path);
    }
    const length = paths.get("length");
    const shortLength = length.getAttribute("d");

    function showGuide(name) {
        const path = paths.get(name);
        picker.value = name;
        guide.classList.toggle("from-back", name === "back_length" || name === "shoulder");
        let text = path.dataset.hint;
        if (path === length) {
            const garment = form.elements.garment.value;
            const fromWaist = garment === "skirt" || garment === "trousers";
            const long = garment === "dress" || garment === "traditional";
            length.setAttribute("d", fromWaist ? length.dataset[garment] : long ? length.dataset.long : shortLength);
            if (fromWaist) text = path.dataset.waistHint;
        }
        for (const tape of guide.querySelectorAll("[data-tape]")) tape.setAttribute("href", "#" + path.id);
        hint.textContent = text;
    }

    function refreshGuide() {
        picker.replaceChildren();
        for (const input of form.querySelectorAll("[data-size-field] input")) {
            if (input.disabled || input.closest("[hidden]") || !paths.has(input.name)) continue;
            picker.add(new Option(input.labels[0].textContent, input.name));
        }
        guide.hidden = !picker.length;
        if (!guide.hidden) showGuide(picker.value);
    }

    form.addEventListener("focusin", event => {
        if (paths.has(event.target.name)) showGuide(event.target.name);
    });
    picker.addEventListener("change", () => showGuide(picker.value));
    form.addEventListener("garmentchange", refreshGuide);
    refreshGuide();
}
