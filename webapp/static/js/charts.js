/* ==========================================================================
   charts.js - a tiny, dependency-free SVG bar chart.
   Why not Chart.js? The dashboard must work offline (no CDN), and a bar chart
   is ~150 lines of SVG. Every chart has:
     - one series colour (CSS token --series-1), thin bars, 4px rounded data end
     - a recessive grid and baseline
     - a hover / keyboard-focus tooltip on every bar (hit area = whole band)
     - an aria-label on the container (a table view is offered next to it)
   ========================================================================== */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const tooltip = () => document.getElementById("tooltip");

  function el(name, attrs, text) {
    const node = document.createElementNS(NS, name);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
    if (text !== undefined) node.textContent = text;
    return node;
  }

  /** Round the maximum up to a "nice" number and return evenly spaced ticks. */
  function niceTicks(max, count) {
    if (max <= 0) return [0, 1];
    const raw = max / count;
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw);
    const ticks = [];
    for (let v = 0; v <= max + step * 0.001; v += step) ticks.push(v);
    if (ticks[ticks.length - 1] < max) ticks.push(ticks[ticks.length - 1] + step);
    return ticks;
  }

  /** Bar path with a 4px rounded data end and a square end on the baseline. */
  function barPath(x, y, w, h, horizontal) {
    const r = Math.min(4, (horizontal ? h : w) / 2, horizontal ? w : h);
    if (r <= 0) return "";
    if (!horizontal) {   // grows upward from baseline (y + h)
      return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
    }                    // grows rightward from baseline (x)
    return `M${x},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h - r}Q${x + w},${y + h} ${x + w - r},${y + h}H${x}Z`;
  }

  function showTooltip(datum, evt, anchor) {
    const tt = tooltip();
    if (!tt) return;
    tt.replaceChildren();
    const title = document.createElement("div");
    title.className = "tt-title";
    title.textContent = datum.label;
    tt.appendChild(title);
    for (const [k, v] of datum.tooltip || []) {
      const row = document.createElement("div");
      row.className = "tt-row";
      const key = document.createElement("span");
      key.textContent = k;
      const val = document.createElement("b");
      val.textContent = v;
      row.append(key, val);
      tt.appendChild(row);
    }
    tt.hidden = false;
    const box = anchor.getBoundingClientRect();
    const px = evt && evt.clientX ? evt.clientX : box.left + box.width / 2;
    const py = evt && evt.clientY ? evt.clientY : box.top;
    const w = tt.offsetWidth, h = tt.offsetHeight;
    let left = px + 14, top = py - h - 10;
    if (left + w > window.innerWidth - 8) left = px - w - 14;
    if (top < 8) top = py + 16;
    tt.style.left = `${Math.max(8, left)}px`;
    tt.style.top = `${top}px`;
  }

  function hideTooltip() {
    const tt = tooltip();
    if (tt) tt.hidden = true;
  }

  function wireHover(svg, hit, bar, datum) {
    const on = (evt) => {
      svg.querySelectorAll(".bar").forEach((b) => b.classList.toggle("dim", b !== bar));
      showTooltip(datum, evt, hit);
    };
    const off = () => {
      svg.querySelectorAll(".bar").forEach((b) => b.classList.remove("dim"));
      hideTooltip();
    };
    hit.addEventListener("mousemove", on);
    hit.addEventListener("mouseleave", off);
    hit.addEventListener("focus", on);
    hit.addEventListener("blur", off);
  }

  function renderVertical(container, data, opts) {
    const width = Math.max(300, container.clientWidth);
    const height = opts.height || 260;
    const m = { top: 24, right: 8, bottom: 28, left: 56 };
    const iw = width - m.left - m.right, ih = height - m.top - m.bottom;
    const max = Math.max(...data.map((d) => d.value), 0);
    const ticks = niceTicks(max, 4);
    const top = ticks[ticks.length - 1];
    const y = (v) => m.top + ih - (v / top) * ih;
    const band = iw / data.length;
    const bw = Math.max(4, Math.min(44, band * 0.62));
    const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, width, height });

    ticks.forEach((t) => {
      svg.appendChild(el("line", { class: "grid-line", x1: m.left, x2: width - m.right, y1: y(t), y2: y(t) }));
      svg.appendChild(el("text", { class: "axis-label", x: m.left - 8, y: y(t) + 4, "text-anchor": "end" }, opts.axisFormat(t)));
    });

    const maxIdx = data.findIndex((d) => d.value === max);
    const labelEvery = band < 34 ? 2 : 1;
    data.forEach((d, i) => {
      const cx = m.left + band * i + band / 2;
      const bh = Math.max(0, y(0) - y(d.value));
      const bar = el("path", { class: "bar", d: barPath(cx - bw / 2, y(d.value), bw, bh, false) });
      svg.appendChild(bar);
      if (i % labelEvery === 0) {
        svg.appendChild(el("text", { class: "axis-label", x: cx, y: height - 8, "text-anchor": "middle" }, d.short || d.label));
      }
      if (opts.labelMax && i === maxIdx) {   // selective direct label: the peak only
        svg.appendChild(el("text", { class: "value-label", x: cx, y: y(d.value) - 8, "text-anchor": "middle" }, opts.valueFormat(d.value)));
      }
      const hit = el("rect", { class: "hit", x: m.left + band * i, y: m.top, width: band, height: ih, tabindex: 0,
                               "aria-label": `${d.label}: ${opts.valueFormat(d.value)}` });
      svg.appendChild(hit);
      wireHover(svg, hit, bar, d);
    });
    svg.appendChild(el("line", { class: "baseline", x1: m.left, x2: width - m.right, y1: y(0), y2: y(0) }));
    return svg;
  }

  function renderHorizontal(container, data, opts) {
    const width = Math.max(280, container.clientWidth);
    const row = 32, barH = 14;
    const labelW = Math.min(170, Math.max(96, width * 0.32));
    const valueW = 92;
    const height = data.length * row + 8;
    const iw = width - labelW - valueW;
    const max = Math.max(...data.map((d) => d.value), 0) || 1;
    const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, width, height });

    data.forEach((d, i) => {
      const yTop = i * row + 4;
      const bw = Math.max(2, (d.value / max) * iw);
      let label = d.label;
      const maxChars = Math.floor(labelW / 7);
      if (label.length > maxChars) label = label.slice(0, maxChars - 1) + "…";
      svg.appendChild(el("text", { class: "cat-label", x: 0, y: yTop + row / 2 + 1 }, label));
      const bar = el("path", { class: "bar", d: barPath(labelW, yTop + (row - barH) / 2, bw, barH, true) });
      svg.appendChild(bar);
      svg.appendChild(el("text", { class: "value-label", x: labelW + bw + 8, y: yTop + row / 2 + 1 }, opts.valueFormat(d.value)));
      const hit = el("rect", { class: "hit", x: 0, y: yTop, width, height: row, tabindex: 0,
                               "aria-label": `${d.label}: ${opts.valueFormat(d.value)}` });
      svg.appendChild(hit);
      wireHover(svg, hit, bar, d);
    });
    svg.appendChild(el("line", { class: "baseline", x1: labelW, x2: labelW, y1: 0, y2: height }));
    return svg;
  }

  /**
   * barChart(container, data, options)
   *   data:    [{ label, short?, value, tooltip: [[key, text], ...] }]
   *   options: { orientation: "vertical" | "horizontal", valueFormat, axisFormat,
   *              labelMax (vertical: label the tallest bar), height }
   * Re-renders automatically when the container is resized.
   */
  function barChart(container, data, options) {
    const opts = Object.assign({ orientation: "vertical", valueFormat: String, axisFormat: String }, options);
    const draw = () => {
      if (!container.isConnected || container.clientWidth === 0) return;
      const svg = opts.orientation === "horizontal"
        ? renderHorizontal(container, data, opts)
        : renderVertical(container, data, opts);
      container.replaceChildren(svg);
    };
    if (container._observer) container._observer.disconnect();
    if (!data.length) {
      container.innerHTML = '<div class="empty">No data</div>';
      return;
    }
    let lastWidth = 0;
    container._observer = new ResizeObserver(() => {
      if (Math.abs(container.clientWidth - lastWidth) > 4) { lastWidth = container.clientWidth; draw(); }
    });
    container._observer.observe(container);
    draw();
  }

  window.Charts = { barChart, hideTooltip };
})();
