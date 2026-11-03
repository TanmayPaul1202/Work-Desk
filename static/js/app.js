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
        document.body.classList.remove("sidebar-open");
        if (toggle) toggle.setAttribute("aria-expanded", "false");
    }
    if (toggle && sidebar) {
        toggle.addEventListener("click", function () {
            const isOpen = sidebar.classList.toggle("open");
            if (backdrop) backdrop.classList.toggle("show", isOpen);
            document.body.classList.toggle("sidebar-open", isOpen);
            toggle.setAttribute("aria-expanded", String(isOpen));
        });
    }
    if (backdrop) backdrop.addEventListener("click", closeSidebar);
    document.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && sidebar && sidebar.classList.contains("open")) {
            closeSidebar();
            if (toggle) toggle.focus();
        }
    });
    if (sidebar) sidebar.querySelectorAll("a").forEach(function (link) {
        link.addEventListener("click", closeSidebar);
    });

    // ---- PWA install, connectivity, and service worker updates ----
    const installButtons = Array.from(document.querySelectorAll("[data-install-app]"));
    const primaryInstallButtons = installButtons.filter(button => !button.classList.contains("pwa-action"));
    const floatingInstallButtons = installButtons.filter(button => button.classList.contains("pwa-action"));
    const updateButton = document.querySelector("[data-update-app]");
    const networkStatus = document.querySelector("[data-network-status]");
    let installPrompt = null;
    const standalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone;
    if (standalone) installButtons.forEach(function (button) { button.hidden = true; });
    window.addEventListener("beforeinstallprompt", function (event) {
        event.preventDefault();
        installPrompt = event;
        if (!standalone) {
            const visibleButtons = primaryInstallButtons.length ? primaryInstallButtons : floatingInstallButtons;
            visibleButtons.forEach(function (button) { button.hidden = false; });
        }
    });
    installButtons.forEach(function (installButton) {
      installButton.addEventListener("click", async function () {
        if (!installPrompt) {
            window.alert("To install WorkDesk, use your browser menu and choose Install app or Add to Home Screen.");
            return;
        }
        installPrompt.prompt();
        await installPrompt.userChoice;
        installPrompt = null;
        installButtons.forEach(function (button) { button.hidden = true; });
      });
    });
    function showNetworkStatus() {
        if (networkStatus) networkStatus.hidden = navigator.onLine;
    }
    window.addEventListener("online", showNetworkStatus);
    window.addEventListener("offline", showNetworkStatus);
    showNetworkStatus();
    if ("serviceWorker" in navigator && window.location.protocol !== "file:") {
        navigator.serviceWorker.register("/service-worker.js", { scope: "/" }).then(function (registration) {
            if (registration.waiting && updateButton) updateButton.hidden = false;
            registration.addEventListener("updatefound", function () {
                const worker = registration.installing;
                if (!worker) return;
                worker.addEventListener("statechange", function () {
                    if (worker.state === "installed" && navigator.serviceWorker.controller && updateButton) updateButton.hidden = false;
                });
            });
            if (updateButton) updateButton.addEventListener("click", function () {
                const waiting = registration.waiting;
                if (waiting) waiting.postMessage({ type: "SKIP_WAITING" });
            }, { once: true });
            let refreshing = false;
            navigator.serviceWorker.addEventListener("controllerchange", function () {
                if (!refreshing) { refreshing = true; window.location.reload(); }
            });
        }).catch(function () { /* PWA support is optional for ordinary browsing. */ });
    }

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
