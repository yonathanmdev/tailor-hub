// The input stays usable as DD/MM/YYYY when a browser has no dialog support.
(() => {
    function monthLength(year, month) {
        return month === 13 ? (year % 4 === 3 ? 6 : 5) : 30;
    }

    function readDate(value) {
        const parts = value?.trim().match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
        if (!parts) return null;
        const [, day, month, year] = parts.map(Number);
        if (!year || !month || month > 13 || !day || day > monthLength(year, month)) return null;
        return {year, month, day};
    }

    // Count completed days. Each fourth year starts just after a six-day Pagume.
    function ordinal({year, month, day}) {
        return (year - 1) * 365 + Math.floor(year / 4) + (month - 1) * 30 + day - 1;
    }

    function element(tag, className, text) {
        const node = document.createElement(tag);
        node.className = className;
        if (text) node.textContent = text;
        return node;
    }

    function button(className, text, label) {
        const node = element("button", className, text);
        node.type = "button";
        if (label) node.setAttribute("aria-label", label);
        return node;
    }

    function openCalendar(field, input) {
        const data = field.dataset;
        const months = data.months.split("|");
        const weekdays = data.weekdays.split("|");
        const today = readDate(data.today);
        const selected = readDate(input.value);
        const min = readDate(data.min) || {year: 1, month: 1, day: 1};
        const max = readDate(data.max) || {year: 9992, month: 13, day: 5};
        const inRange = date => ordinal(date) >= ordinal(min) && ordinal(date) <= ordinal(max);
        const clamp = date => ordinal(date) < ordinal(min) ? min : ordinal(date) > ordinal(max) ? max : date;
        let cursor = clamp(selected || today);

        const dialog = element("dialog", "ec-dialog");
        dialog.setAttribute("aria-label", data.title);
        const header = element("div", "ec-header");
        const close = button("ec-close", "×", data.close);
        header.append(element("strong", "ec-title", data.title), close);
        const controls = element("div", "ec-controls");
        const prev = button("ec-prev", "‹", data.previous);
        const next = button("ec-next", "›", data.next);
        const month = element("select", "ec-month");
        month.setAttribute("aria-label", data.month);
        months.forEach((name, i) => month.add(new Option(name, i + 1)));
        const year = element("input", "ec-year");
        year.type = "number";
        year.inputMode = "numeric";
        year.min = min.year;
        year.max = max.year;
        year.setAttribute("aria-label", data.year);
        controls.append(prev, month, year, next);
        const grid = element("div", "ec-grid");
        const footer = element("div", "ec-footer");
        const now = button("ec-today", data.now);
        now.disabled = !inRange(today);
        footer.append(now);
        if (!input.required) {
            const clear = button("ec-clear", data.clear);
            clear.addEventListener("click", () => choose(""));
            footer.append(clear);
        }
        dialog.append(header, controls, grid, footer);
        document.body.append(dialog);

        function choose(value) {
            dialog.close();
            input.value = value;
            input.dispatchEvent(new Event("input", {bubbles: true}));
            input.dispatchEvent(new Event("change", {bubbles: true}));
        }

        function draw(focusDay = false) {
            month.value = cursor.month;
            year.value = cursor.year;
            for (const option of month.options) {
                option.disabled = (cursor.year === min.year && Number(option.value) < min.month)
                    || (cursor.year === max.year && Number(option.value) > max.month);
            }
            prev.disabled = cursor.year === min.year && cursor.month === min.month;
            next.disabled = cursor.year === max.year && cursor.month === max.month;
            grid.replaceChildren();
            for (const name of weekdays) grid.append(element("span", "ec-weekday", name));

            // Anchor to the server's local day, even for devices in a different time zone.
            const offset = Number(data.weekday) + ordinal({...cursor, day: 1}) - ordinal(today);
            const start = ((offset % 7) + 7) % 7;
            for (let i = 0; i < start; i++) grid.append(document.createElement("span"));
            for (let day = 1; day <= monthLength(cursor.year, cursor.month); day++) {
                const date = {...cursor, day};
                const label = [weekdays[(start + day - 1) % 7], day, months[date.month - 1], date.year].join(" ");
                const cell = button("ec-day", day, label);
                cell.dataset.day = day;
                cell.tabIndex = day === cursor.day ? 0 : -1;
                cell.disabled = !inRange(date);
                if (ordinal(date) === ordinal(today)) cell.setAttribute("aria-current", "date");
                if (selected && ordinal(date) === ordinal(selected)) cell.setAttribute("aria-pressed", "true");
                cell.addEventListener("click", () => {
                    choose([day, date.month, date.year].map((n, i) => String(n).padStart(i === 2 ? 4 : 2, "0")).join("/"));
                });
                grid.append(cell);
            }
            if (focusDay) grid.querySelector('[tabindex="0"]').focus();
        }

        function moveMonth(delta, focusDay = false) {
            const index = cursor.month - 1 + delta;
            const y = cursor.year + Math.floor(index / 13);
            const m = (index % 13 + 13) % 13 + 1;
            cursor = clamp({year: y, month: m, day: Math.min(cursor.day, monthLength(y, m))});
            draw(focusDay);
        }

        function moveDays(delta) {
            // Moving a full week can cross both ends of Pagume.
            let {year, month, day} = cursor;
            day += delta;
            while (day < 1) {
                if (--month === 0) {
                    year--;
                    month = 13;
                }
                day += monthLength(year, month);
            }
            while (day > monthLength(year, month)) {
                day -= monthLength(year, month);
                if (++month === 14) {
                    year++;
                    month = 1;
                }
            }
            cursor = clamp({year, month, day});
            draw(true);
        }

        grid.addEventListener("keydown", event => {
            const delta = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7}[event.key];
            if (event.key === "PageUp" || event.key === "PageDown") {
                event.preventDefault();
                moveMonth((event.key === "PageUp" ? -1 : 1) * (event.shiftKey ? 13 : 1), true);
            } else if (delta) {
                event.preventDefault();
                moveDays(delta);
            }
        });
        prev.addEventListener("click", () => moveMonth(-1));
        next.addEventListener("click", () => moveMonth(1));
        month.addEventListener("change", () => moveMonth(Number(month.value) - cursor.month));

        function commitYear() {
            if (!year.value || !year.validity.valid) year.value = cursor.year;
            if (year.valueAsNumber !== cursor.year) moveMonth(13 * (year.valueAsNumber - cursor.year));
        }
        year.addEventListener("input", () => {
            // Update the choices before a pointer lands on a day, not on blur.
            if (year.value.length === 4 && year.validity.valid) commitYear();
        });
        year.addEventListener("change", commitYear);
        year.addEventListener("keydown", event => {
            if (event.key === "Enter") {
                event.preventDefault();
                commitYear();
                grid.querySelector('[tabindex="0"]').focus();
            }
        });
        now.addEventListener("click", () => choose(data.today));
        close.addEventListener("click", () => dialog.close());
        dialog.addEventListener("close", () => dialog.remove());
        draw();
        grid.querySelector('[tabindex="0"]').autofocus = true;
        dialog.showModal();
    }

    function setup() {
        if (!window.HTMLDialogElement?.prototype.showModal) return;
        for (const field of document.querySelectorAll(".ec-field")) {
            const input = field.querySelector("input");
            const open = field.querySelector(".ec-open");
            if (!open.hidden || input.disabled || input.readOnly) continue;
            open.hidden = false;
            open.setAttribute("aria-haspopup", "dialog");
            open.addEventListener("click", () => openCalendar(field, input));
        }
    }

    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setup);
    else setup();
})();
