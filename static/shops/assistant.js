(() => {
    const form = document.getElementById("th-form");
    const log = document.getElementById("th-log");
    const status = document.getElementById("th-status");
    const branch = document.getElementById("th-branch");
    const question = form.elements.question;
    if (!window.fetch || !window.AbortController) return;

    branch?.addEventListener("change", () => {
        const url = new URL(form.action);
        if (form.elements.previous.value === "breakdown") url.searchParams.set("view", "breakdown");
        if (branch.value) url.searchParams.set("branch", branch.value);
        location.assign(url);
    });

    form.addEventListener("submit", async event => {
        event.preventDefault();
        if (form.hasAttribute("aria-busy")) return;
        const data = new FormData(form);
        if (event.submitter?.name === "suggestion") data.set("question", event.submitter.value);
        if (!data.get("question").trim()) return;
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 30000);
        form.setAttribute("aria-busy", "true");
        status.textContent = status.dataset.wait;
        const controls = Array.from(form.elements);
        controls.forEach(item => item.disabled = true);
        try {
            const response = await fetch(form.action, {
                method: "POST", body: data, headers: {"X-Assistant": "reply"},
                signal: controller.signal, mode: "same-origin", redirect: "error",
            });
            if (!response.ok || response.headers.get("X-Assistant") !== "reply") throw Error();
            const fragment = document.createElement("template");
            fragment.innerHTML = await response.text();
            const turn = fragment.content.querySelector(".th-turn");
            log.append(turn);
            if (log.childElementCount > 20) log.firstElementChild.remove();
            document.getElementById("th-left").textContent = turn.dataset.remaining;
            if (turn.dataset.topic) form.elements.previous.value = turn.dataset.topic;
            else if (!turn.querySelector("[role=alert]")) form.elements.previous.value = "";
            if (branch && turn.dataset.branch) branch.value = turn.dataset.branch;
            question.value = "";
            status.textContent = "";
            log.scrollTop = turn.offsetTop;
        } catch {
            status.textContent = status.dataset.failed;
        } finally {
            clearTimeout(timer);
            controls.forEach(item => item.disabled = false);
            form.removeAttribute("aria-busy");
            if (matchMedia("(pointer:fine)").matches) question.focus({preventScroll: true});
        }
    });
})();
