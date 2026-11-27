/*
 * Minimal, dependency-free SVG charts.
 *
 * Usage (see templates/_charts.html):
 *   <div class="chart" data-spec="spec-id"></div>
 *   <script type="application/json" id="spec-id">{...}</script>
 *
 * Spec: { type: "bar"|"hbar"|"grouped"|"line"|"scatter",
 *         data: [...], series: [{key, name}], max, unit, ref: {value, label},
 *         xLabel, yLabel, height, decimals }
 *
 * Colours come from CSS classes (.f1/.l1 ...) bound to theme variables, so
 * light/dark switching needs no re-render. Every chart gets hover tooltips and
 * a "Show data table" disclosure (the accessible fallback).
 */
(function () {
    "use strict";

    var NS = "http://www.w3.org/2000/svg";

    function el(name, attrs, parent) {
        var node = document.createElementNS(NS, name);
        for (var key in attrs) {
            if (Object.prototype.hasOwnProperty.call(attrs, key) && attrs[key] !== undefined) {
                node.setAttribute(key, attrs[key]);
            }
        }
        if (parent) parent.appendChild(node);
        return node;
    }

    function fmt(value, spec) {
        if (value === null || value === undefined || isNaN(value)) return "—";
        var d = spec.decimals !== undefined ? spec.decimals : (Math.abs(value) < 20 && value % 1 ? 2 : 1);
        var text = Number(value).toFixed(d).replace(/\.0+$/, "").replace(/(\.\d*?)0+$/, "$1");
        return text + (spec.unit || "");
    }

    function niceMax(value) {
        if (!value || value <= 0) return 1;
        var exp = Math.pow(10, Math.floor(Math.log10(value)));
        var f = value / exp;
        var nice = f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10;
        return nice * exp;
    }

    function ticks(max, count) {
        var out = [];
        for (var i = 0; i <= count; i++) out.push(max * i / count);
        return out;
    }

    /* Column/bar path: 4px rounded data end, square at the baseline. */
    function columnPath(x, y, w, h) {
        var r = Math.min(4, w / 2, h);
        if (h <= 0) return "";
        return "M" + x + "," + (y + h) + "V" + (y + r) + "Q" + x + "," + y + " " + (x + r) + "," + y +
            "H" + (x + w - r) + "Q" + (x + w) + "," + y + " " + (x + w) + "," + (y + r) + "V" + (y + h) + "Z";
    }

    function barPath(x, y, w, h) {
        var r = Math.min(4, h / 2, w);
        if (w <= 0) return "";
        return "M" + x + "," + y + "H" + (x + w - r) + "Q" + (x + w) + "," + y + " " + (x + w) + "," + (y + r) +
            "V" + (y + h - r) + "Q" + (x + w) + "," + (y + h) + " " + (x + w - r) + "," + (y + h) + "H" + x + "Z";
    }

    /* ------------------------------------------------------------ tooltip */

    function tooltip(container) {
        var tip = document.createElement("div");
        tip.className = "chart-tooltip hidden";
        tip.setAttribute("role", "status");
        container.appendChild(tip);
        return {
            show: function (x, y, title, rows) {
                tip.textContent = "";
                var strong = document.createElement("strong");
                strong.textContent = title;
                tip.appendChild(strong);
                rows.forEach(function (row) {
                    var line = document.createElement("div");
                    if (row.cls) {
                        var sw = document.createElement("span");
                        sw.className = "swatch " + row.cls;
                        line.appendChild(sw);
                    }
                    line.appendChild(document.createTextNode(row.text));
                    tip.appendChild(line);
                });
                tip.classList.remove("hidden");
                var maxX = container.clientWidth - tip.offsetWidth / 2 - 4;
                tip.style.left = Math.max(tip.offsetWidth / 2 + 4, Math.min(x, maxX)) + "px";
                tip.style.top = Math.max(y, tip.offsetHeight + 12) + "px";
            },
            hide: function () { tip.classList.add("hidden"); }
        };
    }

    function attachHover(target, tip, getInfo) {
        function show() { var i = getInfo(); tip.show(i.x, i.y, i.title, i.rows); }
        target.addEventListener("mouseenter", show);
        target.addEventListener("focus", show);
        target.addEventListener("mouseleave", tip.hide);
        target.addEventListener("blur", tip.hide);
        target.setAttribute("tabindex", "0");
    }

    /* ------------------------------------------------------------ shared axes */

    function yAxis(svg, spec, m, plotW, plotH, max) {
        var count = 4;
        ticks(max, count).forEach(function (t) {
            var y = m.top + plotH - (t / max) * plotH;
            el("line", { x1: m.left, x2: m.left + plotW, y1: y, y2: y,
                         "class": t === 0 ? "baseline" : "gridline" }, svg);
            var label = el("text", { x: m.left - 8, y: y + 4, "text-anchor": "end", "class": "tick" }, svg);
            label.textContent = fmt(t, { unit: spec.unit, decimals: max <= 10 ? 1 : 0 });
        });
        if (spec.yLabel) {
            var yl = el("text", { x: 12, y: m.top + plotH / 2, "class": "label", "text-anchor": "middle",
                                  transform: "rotate(-90 12 " + (m.top + plotH / 2) + ")" }, svg);
            yl.textContent = spec.yLabel;
        }
    }

    function refLine(svg, spec, m, plotW, plotH, max) {
        if (!spec.ref || spec.ref.value === undefined) return;
        var y = m.top + plotH - (spec.ref.value / max) * plotH;
        el("line", { x1: m.left, x2: m.left + plotW, y1: y, y2: y, "class": "ref-line" }, svg);
        var t = el("text", { x: m.left + plotW, y: y - 5, "text-anchor": "end", "class": "label ref-label" }, svg);
        t.textContent = spec.ref.label || fmt(spec.ref.value, spec);
    }

    function xLabels(svg, labels, xs, m, plotH, width) {
        var maxChars = Math.max(4, Math.floor(width / Math.max(labels.length, 1) / 7));
        labels.forEach(function (label, i) {
            var text = String(label);
            if (text.length > maxChars) text = text.slice(0, maxChars - 1) + "…";
            var t = el("text", { x: xs[i], y: m.top + plotH + 16, "text-anchor": "middle", "class": "tick" }, svg);
            t.textContent = text;
            if (text !== String(label)) {
                var title = el("title", {}, t);
                title.textContent = label;
            }
        });
    }

    /* ------------------------------------------------------------ chart types */

    function columns(container, spec, width) {
        var data = spec.data;
        var height = spec.height || 240;
        var m = { top: 18, right: 12, bottom: 30, left: 44 };
        var plotW = width - m.left - m.right, plotH = height - m.top - m.bottom;
        var max = spec.max || niceMax(Math.max.apply(null, data.map(function (d) { return d.value || 0; })));
        var svg = el("svg", { viewBox: "0 0 " + width + " " + height, role: "img",
                              "aria-label": spec.title || "Bar chart" }, container);
        yAxis(svg, spec, m, plotW, plotH, max);
        var band = plotW / data.length;
        var w = Math.min(24, band * 0.6);
        var xs = [];
        var tip = tooltip(container);
        data.forEach(function (d, i) {
            var cx = m.left + band * i + band / 2;
            xs.push(cx);
            var h = Math.max(0, (d.value || 0) / max * plotH);
            var y = m.top + plotH - h;
            var cls = d.highlight ? "f2" : "f1";
            el("path", { d: columnPath(cx - w / 2, y, w, h), "class": "mark " + cls }, svg);
            if (spec.labels !== false && data.length <= 12) {
                var t = el("text", { x: cx, y: y - 5, "text-anchor": "middle", "class": "value-label" }, svg);
                t.textContent = fmt(d.value, spec);
            }
            var hit = el("rect", { x: m.left + band * i, y: m.top, width: band, height: plotH, "class": "hit" }, svg);
            attachHover(hit, tip, function () {
                return { x: cx, y: y, title: d.label,
                         rows: [{ text: (spec.seriesName ? spec.seriesName + ": " : "") + fmt(d.value, spec) +
                                  (d.note ? " · " + d.note : ""), cls: cls }] };
            });
        });
        refLine(svg, spec, m, plotW, plotH, max);
        xLabels(svg, data.map(function (d) { return d.label; }), xs, m, plotH, plotW);
    }

    function hbars(container, spec, width) {
        var data = spec.data;
        var rowH = 30;
        var longest = Math.max.apply(null, data.map(function (d) { return String(d.label).length; }));
        var labelW = Math.min(width * 0.45, Math.max(56, longest * 6.6 + 10));
        var m = { top: 6, right: 54, bottom: 6, left: labelW };
        var height = m.top + m.bottom + rowH * data.length;
        var plotW = width - m.left - m.right;
        var max = spec.max || niceMax(Math.max.apply(null, data.map(function (d) { return d.value || 0; })));
        var svg = el("svg", { viewBox: "0 0 " + width + " " + height, role: "img",
                              "aria-label": spec.title || "Bar chart" }, container);
        var tip = tooltip(container);
        el("line", { x1: m.left, x2: m.left, y1: m.top, y2: height - m.bottom, "class": "baseline" }, svg);
        data.forEach(function (d, i) {
            var y = m.top + i * rowH + (rowH - 16) / 2;
            var w = Math.max(0, (d.value || 0) / max * plotW);
            var label = el("text", { x: m.left - 8, y: y + 12, "text-anchor": "end", "class": "label" }, svg);
            var text = String(d.label);
            var maxChars = Math.floor((labelW - 10) / 6.6);
            label.textContent = text.length > maxChars ? text.slice(0, maxChars - 1) + "…" : text;
            el("path", { d: barPath(m.left, y, w, 16), "class": "mark " + (d.highlight ? "f2" : "f1") }, svg);
            var v = el("text", { x: m.left + w + 6, y: y + 12, "class": "value-label" }, svg);
            v.textContent = fmt(d.value, spec);
            var hit = el("rect", { x: 0, y: m.top + i * rowH, width: width, height: rowH, "class": "hit" }, svg);
            attachHover(hit, tip, function () {
                return { x: m.left + w / 2, y: y, title: d.label,
                         rows: [{ text: (spec.seriesName ? spec.seriesName + ": " : "") + fmt(d.value, spec) +
                                  (d.note ? " · " + d.note : "") }] };
            });
        });
        if (spec.ref && spec.ref.value !== undefined) {
            var x = m.left + spec.ref.value / max * plotW;
            el("line", { x1: x, x2: x, y1: m.top, y2: height - m.bottom, "class": "ref-line" }, svg);
        }
    }

    function grouped(container, spec, width) {
        var data = spec.data, series = spec.series;
        var height = spec.height || 260;
        var m = { top: 18, right: 12, bottom: 30, left: 44 };
        var plotW = width - m.left - m.right, plotH = height - m.top - m.bottom;
        var all = [];
        data.forEach(function (d) { series.forEach(function (s) { all.push(d[s.key] || 0); }); });
        var max = spec.max || niceMax(Math.max.apply(null, all));
        var svg = el("svg", { viewBox: "0 0 " + width + " " + height, role: "img",
                              "aria-label": spec.title || "Grouped bar chart" }, container);
        yAxis(svg, spec, m, plotW, plotH, max);
        var band = plotW / data.length;
        var w = Math.min(24, (band * 0.7 - 2 * (series.length - 1)) / series.length);
        var groupW = w * series.length + 2 * (series.length - 1);
        var tip = tooltip(container);
        var xs = [];
        data.forEach(function (d, i) {
            var start = m.left + band * i + (band - groupW) / 2;
            xs.push(m.left + band * i + band / 2);
            var topY = m.top + plotH;
            series.forEach(function (s, j) {
                var h = Math.max(0, (d[s.key] || 0) / max * plotH);
                var y = m.top + plotH - h;
                topY = Math.min(topY, y);
                el("path", { d: columnPath(start + j * (w + 2), y, w, h), "class": "mark f" + (j + 1) }, svg);
            });
            var hit = el("rect", { x: m.left + band * i, y: m.top, width: band, height: plotH, "class": "hit" }, svg);
            attachHover(hit, tip, function () {
                return { x: xs[i], y: topY, title: d.label, rows: series.map(function (s, j) {
                    return { text: s.name + ": " + fmt(d[s.key], spec), cls: "f" + (j + 1) + "-bg" };
                }) };
            });
        });
        refLine(svg, spec, m, plotW, plotH, max);
        xLabels(svg, data.map(function (d) { return d.label; }), xs, m, plotH, plotW);
    }

    function line(container, spec, width) {
        var data = spec.data;
        var series = spec.series || [{ key: "value", name: spec.seriesName || "" }];
        var height = spec.height || 240;
        var m = { top: 18, right: 20, bottom: 30, left: 44 };
        var plotW = width - m.left - m.right, plotH = height - m.top - m.bottom;
        var all = [];
        data.forEach(function (d) { series.forEach(function (s) { if (d[s.key] != null) all.push(d[s.key]); }); });
        var max = spec.max || niceMax(Math.max.apply(null, all.concat([0])));
        var svg = el("svg", { viewBox: "0 0 " + width + " " + height, role: "img",
                              "aria-label": spec.title || "Line chart" }, container);
        yAxis(svg, spec, m, plotW, plotH, max);
        refLine(svg, spec, m, plotW, plotH, max);
        var step = data.length > 1 ? plotW / (data.length - 1) : 0;
        var xs = data.map(function (_, i) { return data.length > 1 ? m.left + step * i : m.left + plotW / 2; });
        function yOf(v) { return m.top + plotH - (v / max) * plotH; }
        series.forEach(function (s, j) {
            var pts = [];
            data.forEach(function (d, i) { if (d[s.key] != null) pts.push([xs[i], yOf(d[s.key])]); });
            if (pts.length > 1) {
                el("path", { d: "M" + pts.map(function (p) { return p[0] + "," + p[1]; }).join("L"),
                             "class": "l" + (j + 1), pathLength: 1 }, svg);
            }
            pts.forEach(function (p, k) {
                var isEnd = k === pts.length - 1;
                if (isEnd || pts.length <= 12) {
                    el("circle", { cx: p[0], cy: p[1], r: 4, "class": "mark f" + (j + 1) + " ring" }, svg);
                }
            });
            if (pts.length && spec.endLabel !== false) {
                var last = pts[pts.length - 1];
                var lastVal = null;
                for (var i = data.length - 1; i >= 0; i--) { if (data[i][s.key] != null) { lastVal = data[i][s.key]; break; } }
                var t = el("text", { x: last[0], y: last[1] - 10, "text-anchor": "middle", "class": "value-label" }, svg);
                t.textContent = fmt(lastVal, spec);
            }
        });
        xLabels(svg, data.map(function (d) { return d.label; }), xs, m, plotH, plotW);
        var cross = el("line", { y1: m.top, y2: m.top + plotH, "class": "crosshair hidden" }, svg);
        var tip = tooltip(container);
        data.forEach(function (d, i) {
            var left = i === 0 ? m.left : (xs[i - 1] + xs[i]) / 2;
            var right = i === data.length - 1 ? m.left + plotW : (xs[i] + xs[i + 1]) / 2;
            var hit = el("rect", { x: left - (i === 0 ? 10 : 0), y: m.top, width: right - left + (i === 0 ? 10 : 0),
                                   height: plotH, "class": "hit" }, svg);
            attachHover(hit, tip, function () {
                cross.setAttribute("x1", xs[i]);
                cross.setAttribute("x2", xs[i]);
                cross.classList.remove("hidden");
                var ys = series.map(function (s) { return d[s.key] != null ? yOf(d[s.key]) : m.top + plotH; });
                return { x: xs[i], y: Math.min.apply(null, ys), title: d.label, rows: series.map(function (s, j) {
                    return { text: (s.name ? s.name + ": " : "") + fmt(d[s.key], spec), cls: "f" + (j + 1) + "-bg" };
                }) };
            });
            hit.addEventListener("mouseleave", function () { cross.classList.add("hidden"); });
        });
    }

    function scatter(container, spec, width) {
        var data = spec.data;
        var height = spec.height || 280;
        var m = { top: 14, right: 16, bottom: 40, left: 48 };
        var plotW = width - m.left - m.right, plotH = height - m.top - m.bottom;
        var xMax = spec.xMax || 100, yMax = spec.max || 100;
        var svg = el("svg", { viewBox: "0 0 " + width + " " + height, role: "img",
                              "aria-label": spec.title || "Scatter plot" }, container);
        yAxis(svg, spec, m, plotW, plotH, yMax);
        ticks(xMax, 5).forEach(function (t) {
            var x = m.left + t / xMax * plotW;
            var label = el("text", { x: x, y: m.top + plotH + 16, "text-anchor": "middle", "class": "tick" }, svg);
            label.textContent = fmt(t, { unit: spec.xUnit || "", decimals: 0 });
        });
        if (spec.xLabel) {
            var xl = el("text", { x: m.left + plotW / 2, y: height - 4, "text-anchor": "middle", "class": "label" }, svg);
            xl.textContent = spec.xLabel;
        }
        if (spec.xRef !== undefined) {
            var rx = m.left + spec.xRef / xMax * plotW;
            el("line", { x1: rx, x2: rx, y1: m.top, y2: m.top + plotH, "class": "ref-line" }, svg);
        }
        refLine(svg, spec, m, plotW, plotH, yMax);
        var tip = tooltip(container);
        data.forEach(function (d) {
            var x = m.left + Math.min(d.x, xMax) / xMax * plotW;
            var y = m.top + plotH - Math.min(d.y, yMax) / yMax * plotH;
            el("circle", { cx: x, cy: y, r: 4.5, "class": "mark f1 ring" }, svg);
            var hit = el("circle", { cx: x, cy: y, r: 9, "class": "hit" }, svg);
            attachHover(hit, tip, function () {
                return { x: x, y: y, title: d.label, rows: [
                    { text: (spec.xName || "x") + ": " + fmt(d.x, { unit: spec.xUnit || "" }) },
                    { text: (spec.yName || "y") + ": " + fmt(d.y, spec) }] };
            });
        });
    }

    var RENDERERS = { bar: columns, hbar: hbars, grouped: grouped, line: line, scatter: scatter };

    /* ------------------------------------------------------------ data table */

    function dataTable(spec) {
        var details = document.createElement("details");
        details.className = "disclosure";
        var summary = document.createElement("summary");
        summary.textContent = "Show data table";
        details.appendChild(summary);
        var wrap = document.createElement("div");
        wrap.className = "table-container";
        var table = document.createElement("table");
        var thead = table.createTHead().insertRow();
        var cols;
        if (spec.type === "scatter") {
            cols = [["label", spec.labelName || "Student"], ["x", spec.xName || "x"], ["y", spec.yName || "y"]];
        } else if (spec.series) {
            cols = [["label", spec.labelName || "Item"]].concat(spec.series.map(function (s) { return [s.key, s.name]; }));
        } else {
            cols = [["label", spec.labelName || "Item"], ["value", spec.seriesName || "Value"]];
        }
        cols.forEach(function (c, i) {
            var th = document.createElement("th");
            th.textContent = c[1];
            if (i) th.className = "num";
            thead.appendChild(th);
        });
        var body = table.createTBody();
        spec.data.forEach(function (d) {
            var row = body.insertRow();
            cols.forEach(function (c, i) {
                var cell = row.insertCell();
                cell.textContent = i ? fmt(d[c[0]], c[0] === "x" ? { unit: spec.xUnit || "" } : spec) : d[c[0]];
                if (i) cell.className = "num";
            });
        });
        wrap.appendChild(table);
        details.appendChild(wrap);
        return details;
    }

    function legend(spec) {
        if (!spec.series || spec.series.length < 2) return null;
        var box = document.createElement("div");
        box.className = "legend";
        spec.series.forEach(function (s, j) {
            var item = document.createElement("span");
            var swatch = document.createElement("i");
            swatch.className = "s" + (j + 1);
            item.appendChild(swatch);
            item.appendChild(document.createTextNode(s.name));
            box.appendChild(item);
        });
        return box;
    }

    /* ------------------------------------------------------------ boot */

    function render(container) {
        var source = document.getElementById(container.getAttribute("data-spec"));
        if (!source) return;
        var spec;
        try { spec = JSON.parse(source.textContent); } catch (e) { return; }
        container.textContent = "";
        if (!spec.data || !spec.data.length) {
            var empty = document.createElement("div");
            empty.className = "chart-empty";
            empty.textContent = spec.empty || "No data yet.";
            container.appendChild(empty);
            return;
        }
        var lg = legend(spec);
        if (lg) container.appendChild(lg);
        var plot = document.createElement("div");
        plot.className = "chart-plot chart-" + (RENDERERS[spec.type] ? spec.type : "bar");
        plot.style.position = "relative";
        container.appendChild(plot);
        var width = Math.max(260, plot.clientWidth || container.clientWidth || 600);
        (RENDERERS[spec.type] || columns)(plot, spec, width);
        plot.querySelectorAll(".mark").forEach(function (m, i) {
            m.style.animationDelay = Math.min(i * 45, 900) + "ms";
        });
        if (spec.table !== false) container.appendChild(dataTable(spec));
    }

    function renderAll() {
        document.querySelectorAll(".chart[data-spec]").forEach(render);
    }

    /* Heatmap cells: sequential blue ramp, light (low) -> dark (high). */
    var RAMP = ["#cde2fb", "#b7d3f6", "#9ec5f4", "#86b6ef", "#6da7ec", "#5598e7",
                "#3987e5", "#2a78d6", "#256abf", "#1c5cab", "#184f95", "#104281", "#0d366b"];

    function paintHeatmaps() {
        document.querySelectorAll("[data-heat]").forEach(function (cell) {
            var v = parseFloat(cell.getAttribute("data-heat"));
            if (isNaN(v)) return;
            var lo = parseFloat(cell.getAttribute("data-min") || "50");
            var hi = parseFloat(cell.getAttribute("data-max") || "100");
            var t = Math.max(0, Math.min(1, (v - lo) / (hi - lo)));
            var idx = Math.round(t * (RAMP.length - 1));
            cell.style.background = RAMP[idx];
            cell.style.color = idx >= 6 ? "#ffffff" : "#0b0b0b";
        });
    }

    var resizeTimer;
    window.addEventListener("resize", function () {
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(renderAll, 150);
    });

    document.addEventListener("DOMContentLoaded", function () {
        renderAll();
        paintHeatmaps();
    });
})();
