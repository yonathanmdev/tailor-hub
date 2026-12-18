// Native navigation stays in charge of validation, redirects and form values.
(() => {
    const labels = document.currentScript.dataset;
    const status = document.createElement("div");
    status.className = "th-request";
    status.setAttribute("role", "status");
    document.body.append(status);
    let current;
    let timeout;

    function clear() {
        clearTimeout(timeout);
        current?.removeAttribute("aria-busy");
        current = null;
        status.textContent = "";
    }

    function start(control, message) {
        clear();
        current = control;
        // Disabling a submitter would drop its name and value (e.g. language).
        current.setAttribute("aria-busy", "true");
        const label = document.createElement("span");
        if (current.matches("button, a.button")) label.className = "th-inline";
        label.textContent = message;
        status.append(label);
        // A stopped request may leave the original document in place.
        timeout = setTimeout(clear, 45000);
    }

    window.addEventListener("submit", event => {
        const form = event.target;
        const button = event.submitter;
        const target = button?.formTarget || form.target;
        if (event.defaultPrevented || form.hasAttribute("data-download")
            || form.method === "dialog" || (target && target !== "_self")) return;
        if (current === form || current?.form === form) {
            event.preventDefault();
            return;
        }
        start(button || form, form.method === "post" ? labels.wait : labels.loading);
    });

    window.addEventListener("click", event => {
        if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey
            || event.shiftKey || event.altKey) return;
        const link = event.target.closest("a[href]");
        if (!link || link.hasAttribute("download") || (link.target && link.target !== "_self")
            || link.origin !== location.origin) return;
        if (link.href.includes("#") && link.pathname === location.pathname && link.search === location.search) return;
        if (link === current) {
            event.preventDefault();
            return;
        }
        start(link, labels.loading);
    });

    window.addEventListener("pageshow", clear);
    window.addEventListener("pagehide", clear);
    window.addEventListener("keydown", event => {
        if (event.key === "Escape") clear();
    });
    window.navigation?.addEventListener("navigateerror", clear);
})();
