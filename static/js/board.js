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
    const origins = new WeakMap();
    const feedback = document.querySelector("#board-feedback");

    function message(text, isError) {
        if (!feedback) return;
        feedback.textContent = text;
        feedback.classList.toggle("text-danger", !!isError);
        feedback.classList.toggle("text-success", !isError);
    }

    function recount() {
        columns.forEach(function (col) {
            const n = col.querySelectorAll(".task-card").length;
            const badge = document.querySelector('[data-count="' + col.dataset.status + '"]');
            if (badge) badge.textContent = n;
            const empty = col.querySelector(".col-empty");
            if (empty) empty.style.display = n ? "none" : "block";
        });
    }

    function persist(evt) {
        const card = evt.item;
        const targetColumn = evt.to.closest(".kanban-col");
        const newStatus = targetColumn.dataset.status;
        const position = Array.from(evt.to.querySelectorAll(".task-card")).indexOf(card);
        const taskId = card.dataset.id;
        const url = moveUrlTemplate.replace("/0/", "/" + taskId + "/");
        const body = new URLSearchParams({ status: newStatus, position: String(position) });
        card.classList.add("is-saving");
        message("Saving board order…", false);
        fetch(url, {
            method: "POST",
            headers: { "X-CSRFToken": getCookie("csrftoken"), "Content-Type": "application/x-www-form-urlencoded" },
            body: body.toString(),
        })
            .then(function (response) {
                return response.json().then(function (data) {
                    if (!response.ok || !data.ok) throw new Error(data.error || "Could not save this move.");
                    return data;
                });
            })
            .then(function (data) {
                card.dataset.status = data.status;
                const done = data.status === "DONE";
                const check = card.querySelector(".done-check");
                if (check) check.style.display = done ? "inline-flex" : "none";
                origins.delete(card);
                message("Board saved", false);
            })
            .catch(function (error) {
                const origin = origins.get(card);
                if (origin && origin.parent.isConnected) {
                    origin.parent.insertBefore(card, origin.next && origin.next.parentNode === origin.parent
                        ? origin.next : origin.parent.querySelector(".col-empty"));
                }
                origins.delete(card);
                message(error.message || "Could not save this move. Try again.", true);
            })
            .finally(function () {
                card.classList.remove("is-saving");
                recount();
            });
        recount();
    }

    columns.forEach(function (col) {
        new Sortable(col.querySelector(".col-body"), {
            group: "tasks",
            draggable: '.task-card[data-can-move="true"]',
            handle: ".drag-handle",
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
            onStart: function (evt) {
                origins.set(evt.item, { parent: evt.from, next: evt.item.nextElementSibling });
                evt.from.closest(".kanban-col").classList.add("dragging");
                document.body.classList.add("kanban-dragging");
            },
            onAdd: persist,
            onUpdate: persist,
            onEnd: function () {
                document.body.classList.remove("kanban-dragging");
                columns.forEach(function (c) { c.classList.remove("dragging"); });
                recount();
            },
        });
    });

    recount();
})();
