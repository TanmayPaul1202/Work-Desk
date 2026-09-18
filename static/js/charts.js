/* Dashboard charts via Chart.js — blue / white / yellow theme.
   Reads JSON from #charts-data. */
(function () {
    "use strict";
    const holder = document.querySelector("#charts-data");
    if (!holder || typeof Chart === "undefined") return;

    let data;
    try { data = JSON.parse(holder.textContent); } catch (e) { return; }

    const BLUE = "#2f6bff";
    const BLUE_SOFT = "#dbe7ff";
    const YELLOW = "#d4e100";
    const INK = "#0f172a";

    Chart.defaults.font.family = "'Inter', sans-serif";
    Chart.defaults.color = "#64748b";
    Chart.defaults.plugins.legend.display = false;

    function make(id, config) {
        const el = document.getElementById(id);
        if (el) new Chart(el, config);
    }

    const tooltip = {
        backgroundColor: INK, padding: 10, cornerRadius: 10,
        titleColor: "#fff", bodyColor: "#e2e8f0", displayColors: false,
    };

    // ---- Revenue-style area chart (monthly completion trend) ----
    if (data.trend6) {
        const el = document.getElementById("areaChart");
        if (el) {
            const ctx = el.getContext("2d");
            const grad = ctx.createLinearGradient(0, 0, 0, 260);
            grad.addColorStop(0, "rgba(212,225,0,.35)");
            grad.addColorStop(1, "rgba(212,225,0,0)");
            new Chart(el, {
                type: "line",
                data: {
                    labels: data.trend6.labels,
                    datasets: [{
                        label: "Completed", data: data.trend6.data,
                        borderColor: BLUE, backgroundColor: grad, fill: true,
                        tension: .45, borderWidth: 3,
                        pointRadius: data.trend6.data.map((_, i) => (i === data.trend6.data.length - 1 ? 6 : 0)),
                        pointBackgroundColor: "#fff", pointBorderColor: BLUE, pointBorderWidth: 3,
                    }],
                },
                options: {
                    responsive: true, maintainAspectRatio: false,
                    plugins: { tooltip: { ...tooltip, callbacks: { label: (c) => c.parsed.y + " tasks completed" } } },
                    scales: {
                        y: { beginAtZero: true, border: { display: false }, grid: { color: "#eef2f7" }, ticks: { padding: 8 } },
                        x: { border: { display: false }, grid: { display: false } },
                    },
                },
            });
        }
    }

    // ---- Occupancy-style grouped bars (weekly activity) ----
    if (data.week) make("weekChart", {
        type: "bar",
        data: {
            labels: data.week.labels,
            datasets: [
                { label: "Created", data: data.week.created, backgroundColor: BLUE_SOFT, borderRadius: 6, maxBarThickness: 16 },
                { label: "Completed", data: data.week.completed, backgroundColor: BLUE, borderRadius: 6, maxBarThickness: 16 },
            ],
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: { tooltip: { ...tooltip, displayColors: true } },
            scales: {
                y: { beginAtZero: true, border: { display: false }, grid: { color: "#eef2f7" }, ticks: { padding: 8 } },
                x: { border: { display: false }, grid: { display: false } },
            },
        },
    });

    // ---- Booking-source-style donut (tasks by category) ----
    if (data.category && data.category.data.length) make("categoryChart", {
        type: "doughnut",
        data: { labels: data.category.labels, datasets: [{ data: data.category.data, backgroundColor: data.category.colors, borderWidth: 0, hoverOffset: 6 }] },
        options: { responsive: true, maintainAspectRatio: false, cutout: "74%", plugins: { tooltip } },
    });

    // ---- Overall-rating-style gauge (completion rate) ----
    if (data.gauge) {
        const v = Math.max(0, Math.min(100, data.gauge.value || 0));
        make("gaugeChart", {
            type: "doughnut",
            data: { datasets: [{ data: [v, 100 - v], backgroundColor: [BLUE, "#eef2f7"], borderWidth: 0, borderRadius: [8, 0] }] },
            options: {
                responsive: true, maintainAspectRatio: false,
                rotation: -90, circumference: 180, cutout: "78%",
                plugins: { tooltip: { enabled: false } },
            },
        });
    }
})();
