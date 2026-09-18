/* Global UI helpers: sidebar toggle, CSRF, and live AI analysis on task forms. */
(function () {
    "use strict";

    // ---- Sidebar (mobile) ----
    const toggle = document.querySelector("[data-sidebar-toggle]");
    const sidebar = document.querySelector(".sidebar");
    const backdrop = document.querySelector(".sidebar-backdrop");
    function closeSidebar() {
        if (sidebar) sidebar.classList.remove("open");
        if (backdrop) backdrop.classList.remove("show");
    }
    if (toggle && sidebar) {
        toggle.addEventListener("click", function () {
            sidebar.classList.toggle("open");
            if (backdrop) backdrop.classList.toggle("show");
        });
    }
    if (backdrop) backdrop.addEventListener("click", closeSidebar);

    // ---- CSRF helper ----
    window.getCookie = function (name) {
        const m = document.cookie.match("(^|;)\\s*" + name + "\\s*=\\s*([^;]+)");
        return m ? m.pop() : "";
    };

    // ---- Live AI analysis on the task create/edit form ----
    const titleEl = document.querySelector("#id_title");
    const descEl = document.querySelector("#id_description");
    const aiPanel = document.querySelector("#ai-suggest");
    if (titleEl && aiPanel) {
        const url = aiPanel.dataset.url;
        let timer = null;

        function applyChip(id, value) {
            const el = document.querySelector(id);
            if (el) el.textContent = value;
        }

        function runAnalysis() {
            const title = titleEl.value.trim();
            if (title.length < 3) { aiPanel.classList.add("d-none"); return; }
            const body = new URLSearchParams();
            body.append("title", title);
            body.append("description", descEl ? descEl.value : "");
            fetch(url, {
                method: "POST",
                headers: { "X-CSRFToken": getCookie("csrftoken"), "Content-Type": "application/x-www-form-urlencoded" },
                body: body.toString(),
            })
                .then((r) => r.json())
                .then((d) => {
                    aiPanel.classList.remove("d-none");
                    applyChip("#ai-priority-val", d.priority_label);
                    applyChip("#ai-category-val", d.category);
                    applyChip("#ai-hours-val", d.estimated_hours + "h");
                    // Store dynamic values so the apply buttons use fresh suggestions.
                    const pBtn = document.querySelector("#ai-priority");
                    const cBtn = document.querySelector("#ai-category");
                    const hBtn = document.querySelector("#ai-hours");
                    if (pBtn) pBtn.dataset.value = d.priority;
                    if (cBtn) cBtn.dataset.value = d.category;
                    if (hBtn) hBtn.dataset.value = d.estimated_hours;
                    const dueBtn = document.querySelector("#ai-due");
                    if (dueBtn) {
                        if (d.due_date) { dueBtn.textContent = "Set due " + d.due_date; dueBtn.classList.remove("d-none"); dueBtn.dataset.date = d.due_date; }
                        else dueBtn.classList.add("d-none");
                    }
                })
                .catch(() => {});
        }
        function schedule() { clearTimeout(timer); timer = setTimeout(runAnalysis, 450); }
        titleEl.addEventListener("input", schedule);
        if (descEl) descEl.addEventListener("input", schedule);
        runAnalysis();

        // Apply-suggestion buttons
        document.querySelectorAll("[data-apply]").forEach(function (btn) {
            btn.addEventListener("click", function () {
                const target = document.querySelector(btn.dataset.apply);
                let val = btn.dataset.value;
                if (btn.id === "ai-due") val = btn.dataset.date;
                if (target && val) { target.value = val; btn.classList.add("applied"); }
            });
        });
    }

    // ---- Copy-to-clipboard ----
    document.querySelectorAll("[data-copy]").forEach(function (btn) {
        btn.addEventListener("click", function () {
            const sel = btn.dataset.copy;
            const src = document.querySelector(sel);
            const text = src ? (src.value || src.textContent) : "";
            navigator.clipboard.writeText(text).then(function () {
                const old = btn.innerHTML;
                btn.innerHTML = '<i class="fa-solid fa-check"></i> Copied!';
                setTimeout(function () { btn.innerHTML = old; }, 1600);
            });
        });
    });

    // Auto-dismiss alerts
    setTimeout(function () {
        document.querySelectorAll(".alert-auto").forEach(function (a) {
            a.classList.remove("show");
        });
    }, 4500);
})();
