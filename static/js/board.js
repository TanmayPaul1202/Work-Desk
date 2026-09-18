/* Kanban drag-and-drop powered by SortableJS. Persists moves via AJAX. */
(function () {
    "use strict";
    const board = document.querySelector("#kanban");
    if (!board || typeof Sortable === "undefined") return;

    const moveUrlTemplate = board.dataset.moveUrl; // e.g. /app/tasks/0/move/
    // NOTE: select only the column elements. Task cards also carry a
    // data-status attribute, so a "[data-status]" selector would wrongly match
    // them and break initialization of the later columns.
    const columns = board.querySelectorAll(".kanban-col");

    function recount() {
        columns.forEach(function (col) {
            const n = col.querySelectorAll(".task-card").length;
            const badge = document.querySelector('[data-count="' + col.dataset.status + '"]');
            if (badge) badge.textContent = n;
            const empty = col.querySelector(".col-empty");
            if (empty) empty.style.display = n ? "none" : "block";
        });
    }

    columns.forEach(function (col) {
        new Sortable(col.querySelector(".col-body"), {
            group: "tasks",
            animation: 170,
            ghostClass: "sortable-ghost",
            chosenClass: "sortable-chosen",
            dragClass: "sortable-drag",
            // Use SortableJS's own pointer-based dragging instead of the native
            // HTML5 drag-and-drop API. This is far more reliable across browsers
            // and avoids links/images hijacking the drag.
            forceFallback: true,
            fallbackTolerance: 3,
            fallbackOnBody: true,
            onStart: function (evt) { evt.from.closest("[data-status]").classList.add("dragging"); document.body.classList.add("kanban-dragging"); },
            onAdd: function (evt) {
                const card = evt.item;
                const newStatus = evt.to.closest("[data-status]").dataset.status;
                const taskId = card.dataset.id;
                const url = moveUrlTemplate.replace("/0/", "/" + taskId + "/");
                const body = new URLSearchParams();
                body.append("status", newStatus);
                fetch(url, {
                    method: "POST",
                    headers: { "X-CSRFToken": getCookie("csrftoken"), "Content-Type": "application/x-www-form-urlencoded" },
                    body: body.toString(),
                })
                    .then((r) => r.json())
                    .then((d) => {
                        if (d.ok) {
                            card.dataset.status = d.status;
                            const done = d.status === "DONE";
                            const check = card.querySelector(".done-check");
                            if (check) check.style.display = done ? "inline-flex" : "none";
                        }
                    })
                    .catch(() => {});
                recount();
            },
            onEnd: function () {
                document.body.classList.remove("kanban-dragging");
                columns.forEach(function (c) { c.classList.remove("dragging"); });
                recount();
            },
        });
    });

    recount();
})();
