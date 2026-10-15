/* Shared helpers: theme toggle, data loading, formatting, tiny SVG chart kit. */
(function () {
  const root = document.documentElement;
  try { const t = localStorage.getItem("ss-theme"); if (t) root.setAttribute("data-theme", t); } catch (e) {}
  window.SS = window.SS || {};
  const SS = window.SS;

  SS.isDark = () => {
    const t = root.getAttribute("data-theme");
    if (t) return t === "dark";
    return !window.matchMedia("(prefers-color-scheme: light)").matches;
  };
  SS.css = (name) => getComputedStyle(root).getPropertyValue(name).trim();
  SS.reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  SS.onTheme = [];
  document.addEventListener("DOMContentLoaded", () => {
    const b = document.getElementById("themeBtn");
    if (b) {
      const paint = () => { b.innerHTML = SS.isDark() ? "&#9790;" : "&#9728;"; b.setAttribute("aria-label", SS.isDark() ? "Switch to light theme" : "Switch to dark theme"); };
      paint();
      b.addEventListener("click", () => {
        const next = SS.isDark() ? "light" : "dark";
        root.setAttribute("data-theme", next);
        try { localStorage.setItem("ss-theme", next); } catch (e) {}
        paint(); SS.onTheme.forEach((f) => f());
      });
    }
    window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => SS.onTheme.forEach((f) => f()));
  });

  const cache = {};
  SS.load = (name) => cache[name] || (cache[name] = fetch("data/" + name + ".json").then((r) => {
    if (!r.ok) throw new Error("Could not load " + name);
    return r.json();
  }));

  SS.pct = (x, d = 0) => (x * 100).toFixed(d) + "%";
  SS.n = (x) => Number(x).toLocaleString("en-AU");
  SS.esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  SS.slug = (m) => m.replace(/ \+ /g, "~").replace(/ /g, "_").replace(/[^A-Za-z0-9._~-]/g, "");
  SS.unslug = (s) => decodeURIComponent(s).replace(/~/g, " + ").replace(/_/g, " ");
  SS.title = (m) => m.split(" + ").map((p) => p.charAt(0).toUpperCase() + p.slice(1)).join(" + ");
  SS.riskColor = (r) => (r >= 0.6 ? SS.css("--bad") : r >= 0.3 ? SS.css("--warn") : SS.css("--ok"));
  SS.riskClass = (r) => (r >= 0.6 ? "bad" : r >= 0.3 ? "warn" : "ok");
  SS.riskWord = (r) => (r >= 0.6 ? "High" : r >= 0.3 ? "Medium" : "Low");
  SS.bind = (obj) => {
    document.querySelectorAll("[data-k]").forEach((el) => {
      const path = el.getAttribute("data-k").split(".");
      let v = obj; for (const p of path) v = v == null ? v : v[p];
      if (v == null) return;
      const fmt = el.getAttribute("data-fmt");
      el.textContent = fmt === "pct" ? SS.pct(v) : fmt === "pct1" ? SS.pct(v, 1) : fmt === "x" ? v.toFixed(1) + "×" : fmt === "x2" ? v.toFixed(2) + "×" : fmt === "d2" ? v.toFixed(2) : fmt === "d3" ? v.toFixed(3) : typeof v === "number" ? SS.n(v) : v;
    });
  };

  // Seeded random numbers so simulations are repeatable
  SS.rng = (seed) => { let s = seed >>> 0 || 1; return () => { s ^= s << 13; s ^= s >>> 17; s ^= s << 5; return ((s >>> 0) % 1e9) / 1e9; }; };

  // ---- tiny SVG chart kit
  const NS = "http://www.w3.org/2000/svg";
  SS.svg = (w, h, cls = "chart") => { const s = document.createElementNS(NS, "svg"); s.setAttribute("viewBox", `0 0 ${w} ${h}`); s.setAttribute("class", cls); s.setAttribute("role", "img"); return s; };
  SS.el = (tag, attrs, parent) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (parent) parent.appendChild(e); return e; };
  SS.text = (parent, x, y, str, attrs = {}) => { const t = SS.el("text", Object.assign({ x, y }, attrs), parent); t.textContent = str; return t; };

  /* Line chart. series: [{name, color, pts:[[x,y]...], dash}] */
  SS.lineChart = (host, { series, x0, x1, y0, y1, xticks, yticks, xfmt, yfmt, w = 720, h = 300, label }) => {
    host.innerHTML = "";
    const m = { l: 52, r: 18, t: 14, b: 34 };
    const s = SS.svg(w, h); if (label) s.setAttribute("aria-label", label);
    const X = (x) => m.l + ((x - x0) / (x1 - x0)) * (w - m.l - m.r);
    const Y = (y) => h - m.b - ((y - y0) / (y1 - y0)) * (h - m.t - m.b);
    yticks.forEach((v) => { SS.el("line", { x1: m.l, x2: w - m.r, y1: Y(v), y2: Y(v), class: "gr" }, s); SS.text(s, m.l - 8, Y(v) + 4, yfmt ? yfmt(v) : v, { "text-anchor": "end" }); });
    xticks.forEach((v) => SS.text(s, X(v), h - m.b + 18, xfmt ? xfmt(v) : v, { "text-anchor": "middle" }));
    SS.el("line", { x1: m.l, x2: w - m.r, y1: h - m.b, y2: h - m.b, class: "ax" }, s);
    series.forEach((se) => {
      const d = se.pts.map((p, i) => (i ? "L" : "M") + X(p[0]).toFixed(1) + " " + Y(p[1]).toFixed(1)).join(" ");
      if (se.area) {
        const a = d + ` L${X(se.pts[se.pts.length - 1][0]).toFixed(1)} ${Y(y0)} L${X(se.pts[0][0]).toFixed(1)} ${Y(y0)} Z`;
        SS.el("path", { d: a, style: `fill:${se.color}`, opacity: 0.12 }, s);
      }
      SS.el("path", { d, fill: "none", style: `stroke:${se.color}`, "stroke-width": se.width || 2.4, "stroke-dasharray": se.dash || "none", "stroke-linejoin": "round", "stroke-linecap": "round" }, s);
      if (se.dots) se.pts.forEach((p) => SS.el("circle", { cx: X(p[0]), cy: Y(p[1]), r: 3.4, style: `fill:${se.color}` }, s));
      const last = se.pts[se.pts.length - 1];
      if (se.end) SS.el("circle", { cx: X(last[0]), cy: Y(last[1]), r: 4.5, style: `fill:${se.color};stroke:var(--panel)`, "stroke-width": 2 }, s);
    });
    host.appendChild(s);
    return { s, X, Y };
  };

  SS.nav = (page) => {
    const items = [["index.html", "Overview"], ["radar.html", "Risk Radar"], ["domino.html", "Domino Lab"], ["planner.html", "Response Planner"], ["evidence.html", "Evidence"], ["method.html", "Method"]];
    return items.map(([h, t]) => `<a href="${h}"${h === page ? ' aria-current="page"' : ""}>${t}</a>`).join("");
  };
})();
