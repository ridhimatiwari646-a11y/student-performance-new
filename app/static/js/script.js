(function () {
    "use strict";

    // Forms with data-confirm ask before submitting (no inline JS: strict CSP).
    document.addEventListener("submit", function (event) {
        var message = event.target.getAttribute("data-confirm");
        if (message && !window.confirm(message)) {
            event.preventDefault();
        }
    });

    // Selects with data-autosubmit submit their form on change (filters).
    document.addEventListener("change", function (event) {
        var target = event.target;
        if (target.matches && target.matches("[data-autosubmit]") && target.form) {
            target.form.submit();
        }
    });

    document.addEventListener("click", function (event) {
        var target = event.target.closest ? event.target.closest("[data-set-all], [data-theme-toggle], [data-print], [data-toggle-sidebar]") : null;
        if (!target) return;

        // Attendance: set every radio in the form to one status.
        if (target.hasAttribute("data-set-all")) {
            event.preventDefault();
            var status = target.getAttribute("data-set-all");
            var form = target.closest("form");
            form.querySelectorAll('input[type="radio"][value="' + status + '"]').forEach(function (r) {
                r.checked = true;
            });
        }

        // Theme toggle: light <-> dark, remembered in localStorage.
        if (target.hasAttribute("data-theme-toggle")) {
            var root = document.documentElement;
            var current = root.getAttribute("data-theme") ||
                (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
            var next = current === "dark" ? "light" : "dark";
            root.setAttribute("data-theme", next);
            try { localStorage.setItem("spa-theme", next); } catch (e) { /* ignore */ }
        }

        if (target.hasAttribute("data-toggle-sidebar")) {
            document.body.classList.toggle("sidebar-open");
        }

        if (target.hasAttribute("data-print")) {
            event.preventDefault();
            window.print();
        }
    });

    // Marks grid: disable the number box when "absent" is ticked.
    document.addEventListener("change", function (event) {
        var box = event.target;
        if (box.matches && box.matches("input[data-absent-for]")) {
            var input = document.getElementById(box.getAttribute("data-absent-for"));
            if (input) {
                input.disabled = box.checked;
                if (box.checked) input.value = "";
            }
        }
    });
    document.addEventListener("keydown", function (event) {
        if (event.key === "Escape") document.body.classList.remove("sidebar-open");
    });
    document.addEventListener("DOMContentLoaded", function () {
        document.querySelectorAll("input[data-absent-for]:checked").forEach(function (box) {
            var input = document.getElementById(box.getAttribute("data-absent-for"));
            if (input) input.disabled = true;
        });
    });
})();
