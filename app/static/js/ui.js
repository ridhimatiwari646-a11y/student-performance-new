/*
 * UI effects layer — everything here is progressive enhancement:
 * the site works without it, and motion is skipped for users who prefer
 * reduced motion.
 *
 *  - Command palette (Ctrl/⌘ + K) to jump anywhere
 *  - Toast notifications (flash messages slide in, auto-dismiss)
 *  - Animated number counters on stat cards and rings
 *  - Staggered entrance animations
 *  - Cursor spotlight + gentle 3D tilt on cards
 *  - Top loading bar on navigation, ripple on buttons
 *  - Confetti for great results
 */
(function () {
    "use strict";

    var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var isMac = /Mac|iPhone|iPad/.test(navigator.platform || "");

    /* ------------------------------------------------------------ helpers */

    function $(sel, root) { return (root || document).querySelector(sel); }
    function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

    /* ------------------------------------------------------------ greeting */

    function greet() {
        var el = $("[data-greeting]");
        if (!el) return;
        var h = new Date().getHours();
        el.textContent = h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
    }

    /* ------------------------------------------------------------ entrance animation */

    function stagger() {
        var items = $all(".content .stat, .content .card, .content .hero, .content .course-card, .content .page-header, .content .filters");
        items.forEach(function (el, i) {
            el.style.setProperty("--i", Math.min(i, 9));
            el.classList.add("reveal");
        });
    }

    /* ------------------------------------------------------------ counters */

    function animateNumber(el) {
        var raw = el.textContent.trim();
        var match = raw.match(/^(-?[\d,]*\.?\d+)(.*)$/);
        if (!match) return;
        var target = parseFloat(match[1].replace(/,/g, ""));
        if (isNaN(target)) return;
        var suffix = match[2];
        var decimals = (match[1].split(".")[1] || "").length;
        var start = null;
        var duration = 1100;
        function frame(ts) {
            if (start === null) start = ts;
            var t = Math.min(1, (ts - start) / duration);
            var eased = 1 - Math.pow(1 - t, 4);
            el.textContent = (target * eased).toFixed(decimals) + suffix;
            if (t < 1) requestAnimationFrame(frame);
            else el.textContent = raw;
        }
        el.textContent = (0).toFixed(decimals) + suffix;
        requestAnimationFrame(frame);
    }

    function counters() {
        if (reduceMotion) return;
        var targets = $all(".stat-value, .ring-value, [data-count]");
        if (!("IntersectionObserver" in window)) { targets.forEach(animateNumber); return; }
        var io = new IntersectionObserver(function (entries) {
            entries.forEach(function (entry) {
                if (entry.isIntersecting) { animateNumber(entry.target); io.unobserve(entry.target); }
            });
        }, { threshold: 0.4 });
        targets.forEach(function (t) { io.observe(t); });
    }

    /* ------------------------------------------------------------ rings */

    function rings() {
        $all(".ring-fill").forEach(function (c) {
            var dash = c.getAttribute("stroke-dasharray");
            if (!dash || reduceMotion) return;
            var total = parseFloat(dash.split(" ")[1]);
            c.style.strokeDashoffset = total;
            c.getBoundingClientRect();
            c.style.transition = "stroke-dashoffset 1.4s cubic-bezier(.2,.8,.2,1) .2s";
            requestAnimationFrame(function () { c.style.strokeDashoffset = 0; });
        });
    }

    /* ------------------------------------------------------------ spotlight + tilt */

    function spotlight() {
        if (reduceMotion || window.matchMedia("(hover: none)").matches) return;
        document.addEventListener("pointermove", function (e) {
            var card = e.target.closest && e.target.closest(".card, .stat, .course-card, .hero");
            if (!card) return;
            var r = card.getBoundingClientRect();
            card.style.setProperty("--mx", (e.clientX - r.left) + "px");
            card.style.setProperty("--my", (e.clientY - r.top) + "px");
            if (card.matches(".course-card, .hero, .tilt")) {
                var rx = ((e.clientY - r.top) / r.height - 0.5) * -4;
                var ry = ((e.clientX - r.left) / r.width - 0.5) * 5;
                card.style.setProperty("--rx", rx.toFixed(2) + "deg");
                card.style.setProperty("--ry", ry.toFixed(2) + "deg");
            }
        }, { passive: true });
        document.addEventListener("pointerout", function (e) {
            var card = e.target.closest && e.target.closest(".course-card, .hero, .tilt");
            if (card && !card.contains(e.relatedTarget)) {
                card.style.setProperty("--rx", "0deg");
                card.style.setProperty("--ry", "0deg");
            }
        });
    }

    /* ------------------------------------------------------------ toasts */

    function toasts() {
        var flashes = $all(".content > .flash, .auth-container .flash");
        if (!flashes.length) return;
        var stack = $("#toast-stack");
        if (!stack) return;
        flashes.forEach(function (f, i) {
            var toast = document.createElement("div");
            toast.className = "toast " + Array.prototype.filter.call(f.classList, function (c) { return c.indexOf("flash-") === 0; }).join(" ");
            toast.setAttribute("role", "status");
            toast.innerHTML = f.innerHTML;
            var close = document.createElement("button");
            close.type = "button";
            close.className = "toast-close";
            close.setAttribute("aria-label", "Dismiss");
            close.textContent = "×";
            toast.appendChild(close);
            var bar = document.createElement("span");
            bar.className = "toast-timer";
            toast.appendChild(bar);
            stack.appendChild(toast);
            f.classList.add("flash-moved");
            setTimeout(function () { toast.classList.add("show"); }, 80 + i * 120);
            var timer = setTimeout(dismiss, 6000 + i * 600);
            function dismiss() {
                toast.classList.remove("show");
                toast.classList.add("hide");
                setTimeout(function () { toast.remove(); }, 400);
            }
            close.addEventListener("click", function () { clearTimeout(timer); dismiss(); });
        });
    }

    /* ------------------------------------------------------------ progress bar */

    function progressBar() {
        var bar = $("#page-progress");
        if (!bar) return;
        function start() { bar.classList.remove("done"); bar.classList.add("loading"); }
        document.addEventListener("click", function (e) {
            var a = e.target.closest && e.target.closest("a[href]");
            if (!a || e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || a.target === "_blank") return;
            var href = a.getAttribute("href");
            if (!href || href.charAt(0) === "#" || a.hasAttribute("download") || /\.(pdf|xlsx|csv)(\?|$)/.test(href)) return;
            start();
        });
        document.addEventListener("submit", function (e) {
            if (!e.defaultPrevented) start();
        });
        window.addEventListener("pageshow", function () { bar.classList.remove("loading"); bar.classList.add("done"); });
    }

    /* ------------------------------------------------------------ ripple */

    function ripple() {
        if (reduceMotion) return;
        document.addEventListener("pointerdown", function (e) {
            var btn = e.target.closest && e.target.closest("button, .btn");
            if (!btn || btn.disabled) return;
            var r = btn.getBoundingClientRect();
            var dot = document.createElement("span");
            dot.className = "ripple";
            var size = Math.max(r.width, r.height) * 2;
            dot.style.width = dot.style.height = size + "px";
            dot.style.left = (e.clientX - r.left - size / 2) + "px";
            dot.style.top = (e.clientY - r.top - size / 2) + "px";
            btn.appendChild(dot);
            setTimeout(function () { dot.remove(); }, 650);
        });
    }

    /* ------------------------------------------------------------ command palette */

    function palette() {
        var root = $("#palette");
        var source = $("#palette-data");
        if (!root || !source) return;
        var items;
        try { items = JSON.parse(source.textContent); } catch (e) { return; }
        var input = $("input", root);
        var list = $(".palette-list", root);
        var active = 0, shown = [];

        function score(item, q) {
            if (!q) return 1;
            var text = (item.label + " " + (item.group || "")).toLowerCase();
            if (text.indexOf(q) !== -1) return 3 - text.indexOf(q) / 100;
            var i = 0;
            for (var c = 0; c < text.length && i < q.length; c++) { if (text[c] === q[i]) i++; }
            return i === q.length ? 1 : 0;
        }

        function render() {
            var q = input.value.trim().toLowerCase();
            shown = items.map(function (it) { return { it: it, s: score(it, q) }; })
                .filter(function (x) { return x.s > 0; })
                .sort(function (a, b) { return b.s - a.s; })
                .map(function (x) { return x.it; });
            active = Math.min(active, Math.max(0, shown.length - 1));
            list.textContent = "";
            if (!shown.length) {
                var empty = document.createElement("li");
                empty.className = "palette-empty";
                empty.textContent = "No matches";
                list.appendChild(empty);
                return;
            }
            shown.forEach(function (it, i) {
                var li = document.createElement("li");
                li.className = "palette-item" + (i === active ? " active" : "");
                li.setAttribute("role", "option");
                li.setAttribute("aria-selected", i === active ? "true" : "false");
                var NS = "http://www.w3.org/2000/svg";
                var svg = document.createElementNS(NS, "svg");
                svg.setAttribute("class", "icon");
                svg.setAttribute("aria-hidden", "true");
                var use = document.createElementNS(NS, "use");
                use.setAttribute("href", "#i-" + (it.icon || "arrow"));
                svg.appendChild(use);
                li.appendChild(svg);
                var label = document.createElement("span");
                label.className = "palette-label";
                label.textContent = it.label;
                li.appendChild(label);
                if (it.group) {
                    var g = document.createElement("span");
                    g.className = "palette-group";
                    g.textContent = it.group;
                    li.appendChild(g);
                }
                li.addEventListener("mouseenter", function () { active = i; highlight(); });
                li.addEventListener("click", function () { go(it); });
                list.appendChild(li);
            });
        }

        function highlight() {
            $all(".palette-item", list).forEach(function (li, i) {
                li.classList.toggle("active", i === active);
                li.setAttribute("aria-selected", i === active ? "true" : "false");
                if (i === active) li.scrollIntoView({ block: "nearest" });
            });
        }

        function go(it) {
            if (it.action === "theme") {
                close();
                var t = $("[data-theme-toggle]");
                if (t) t.click();
                return;
            }
            window.location.href = it.url;
        }

        function open() {
            root.classList.add("open");
            root.setAttribute("aria-hidden", "false");
            input.value = "";
            active = 0;
            render();
            void root.offsetHeight;  // apply visibility before focusing
            input.focus();
            setTimeout(function () { if (document.activeElement !== input) input.focus(); }, 60);
        }

        function close() {
            root.classList.remove("open");
            root.setAttribute("aria-hidden", "true");
        }

        document.addEventListener("keydown", function (e) {
            if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
                e.preventDefault();
                root.classList.contains("open") ? close() : open();
            } else if (root.classList.contains("open")) {
                if (e.key === "Escape") close();
                else if (e.key === "ArrowDown") { e.preventDefault(); active = Math.min(active + 1, shown.length - 1); highlight(); }
                else if (e.key === "ArrowUp") { e.preventDefault(); active = Math.max(active - 1, 0); highlight(); }
                else if (e.key === "Enter" && shown[active]) { e.preventDefault(); go(shown[active]); }
            }
        });
        input.addEventListener("input", function () { active = 0; render(); });
        root.addEventListener("click", function (e) { if (e.target === root) close(); });
        $all("[data-open-palette]").forEach(function (b) { b.addEventListener("click", open); });
        $all("[data-shortcut]").forEach(function (k) { k.textContent = isMac ? "⌘K" : "Ctrl K"; });
    }

    /* ------------------------------------------------------------ confetti */

    function confetti() {
        var trigger = $("[data-confetti]");
        if (!trigger || reduceMotion) return;
        var key = "spa-confetti-" + trigger.getAttribute("data-confetti");
        try { if (sessionStorage.getItem(key)) return; sessionStorage.setItem(key, "1"); } catch (e) { /* ignore */ }

        var canvas = document.createElement("canvas");
        canvas.className = "confetti-canvas";
        document.body.appendChild(canvas);
        var ctx = canvas.getContext("2d");
        var dpr = window.devicePixelRatio || 1;
        function size() {
            canvas.width = innerWidth * dpr; canvas.height = innerHeight * dpr;
        }
        size();
        var colors = ["#3d8bf2", "#6a5cf0", "#1baf7a", "#eda100", "#e87ba4", "#8fc0ff"];
        var parts = [];
        for (var i = 0; i < 160; i++) {
            parts.push({
                x: innerWidth * (0.3 + Math.random() * 0.4) * dpr,
                y: innerHeight * 0.35 * dpr,
                vx: (Math.random() - 0.5) * 16 * dpr,
                vy: (-Math.random() * 15 - 5) * dpr,
                w: (6 + Math.random() * 6) * dpr, h: (3 + Math.random() * 4) * dpr,
                a: Math.random() * Math.PI, va: (Math.random() - 0.5) * 0.3,
                c: colors[i % colors.length]
            });
        }
        var frames = 0;
        function tick() {
            frames++;
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            parts.forEach(function (p) {
                p.vy += 0.38 * dpr; p.vx *= 0.99; p.x += p.vx; p.y += p.vy; p.a += p.va;
                ctx.save();
                ctx.translate(p.x, p.y);
                ctx.rotate(p.a);
                ctx.globalAlpha = Math.max(0, 1 - frames / 170);
                ctx.fillStyle = p.c;
                ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h);
                ctx.restore();
            });
            if (frames < 170) requestAnimationFrame(tick);
            else canvas.remove();
        }
        setTimeout(function () { requestAnimationFrame(tick); }, 500);
    }

    /* ------------------------------------------------------------ boot */

    document.documentElement.classList.add("js");
    if (reduceMotion) document.documentElement.classList.add("reduce-motion");

    document.addEventListener("DOMContentLoaded", function () {
        greet();
        if (!reduceMotion) stagger();
        toasts();
        counters();
        rings();
        spotlight();
        progressBar();
        ripple();
        palette();
        confetti();
    });
})();
