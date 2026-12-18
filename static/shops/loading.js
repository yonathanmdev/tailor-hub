// Share one lock across native navigation, form submissions and async controls.
const beginPageAction = (() => {
    const labels = document.currentScript.dataset;
    const dialog = document.createElement("dialog");
    dialog.className = "th-request";
    dialog.setAttribute("aria-modal", "true");
    dialog.addEventListener("cancel", event => event.preventDefault());
    document.body.append(dialog);
    const stop = document.createElement("button");
    stop.type = "button";
    stop.textContent = labels.stop;
    stop.addEventListener("click", () => {
        // Stop waiting for the document. A POST may already have reached the server.
        window.stop();
        clear();
    });
    let current;
    let timeout;

    function clear() {
        if (!current) return;
        clearTimeout(timeout);
        current.removeAttribute("aria-busy");
        current = null;
        document.documentElement.classList.remove("th-busy");
        if (dialog.close) dialog.close();
        else dialog.removeAttribute("open");
        dialog.textContent = "";
    }

    function start(control, message = labels.wait) {
        if (current) return;
        current = control;
        // Disabling a submitter would drop its name and value (e.g. language).
        control.setAttribute("aria-busy", "true");
        const label = document.createElement("span");
        label.setAttribute("role", "status");
        if (control.matches("button, a.button")) label.className = "th-inline";
        label.textContent = message;
        dialog.setAttribute("aria-label", message);
        dialog.append(label);
        document.documentElement.classList.add("th-busy");
        // A modal makes everything outside it inert, including keyboard focus.
        if (dialog.showModal) dialog.showModal();
        else dialog.setAttribute("open", "");
        return clear;
    }

    // Also catch programmatic clicks, requestSubmit() and older browsers.
    function blockWhileBusy(event) {
        if (!current || event.target === stop) return;
        event.preventDefault();
        event.stopImmediatePropagation();
    }
    for (const type of ["click", "auxclick", "submit"]) {
        window.addEventListener(type, blockWhileBusy, true);
    }
    window.addEventListener("keydown", event => {
        if (event.key === "Tab" && stop.isConnected) return;
        if (!event.ctrlKey && !event.metaKey && !event.altKey && event.key !== "Escape") {
            blockWhileBusy(event);
        }
    }, true);

    function navigate(control, message) {
        start(control, message);
        // Some interrupted navigations leave the document in place without an
        // error event. Offer a way out without silently re-enabling a slow form.
        timeout = setTimeout(() => {
            const label = dialog.firstElementChild;
            label.classList.remove("th-inline");
            label.append(stop);
        }, 30000);
    }

    window.addEventListener("submit", event => {
        const form = event.target;
        const button = event.submitter;
        const target = button?.formTarget || form.target;
        if (event.defaultPrevented || form.hasAttribute("data-download")
            || form.method === "dialog" || (target && target !== "_self")) return;
        navigate(button || form, form.method === "post" ? labels.wait : labels.loading);
    });

    window.addEventListener("click", event => {
        if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey
            || event.shiftKey || event.altKey) return;
        const link = event.target.closest("a[href]");
        if (!link || link.hasAttribute("download") || (link.target && link.target !== "_self")
            || link.origin !== location.origin) return;
        if (link.href.includes("#") && link.pathname === location.pathname && link.search === location.search) return;
        navigate(link, labels.loading);
    });

    window.addEventListener("pageshow", clear);
    window.addEventListener("pagehide", clear);
    window.navigation?.addEventListener("navigateerror", clear);
    return start;
})();
