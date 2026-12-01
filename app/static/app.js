// Usage board: fills each card once on page load (and on "Fetch now"). No timers, no polling.
(function () {
  const root = document.querySelector("[data-tz]");
  const tz = (root && root.dataset.tz) || undefined;
  const fmt = new Intl.DateTimeFormat("en-AU", { timeZone: tz, weekday: "short", day: "numeric", month: "short",
                                                  hour: "2-digit", minute: "2-digit", hour12: false });
  const when = (t) => fmt.format(new Date(t * 1000));
  const span = (s) => {
    s = Math.abs(s);
    if (s < 90) return Math.round(s) + " s";
    if (s < 5400) return Math.round(s / 60) + " min";
    if (s < 172800) return Math.round(s / 3600) + " h";
    return Math.round(s / 86400) + " days";
  };
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

  document.querySelectorAll(".ts[data-t]").forEach((e) => { e.textContent = when(+e.dataset.t); });

  function render(card, d) {
    const body = card.querySelector(".body");
    body.replaceChildren();
    card.querySelector(".plan").textContent = d.plan ? d.plan : "";
    (d.warnings || []).forEach((w) => {
      const p = el("p", "warn " + w.level, w.text + " ");
      if (w.login) { const a = el("a", null, "Settings"); a.href = "/settings#" + d.id; p.append(a); }
      body.append(p);
    });
    (d.bars || []).forEach((b) => {
      const row = el("div", "bar-row" + (d.stale ? " stale" : ""));
      const head = el("div", "bar-head");
      head.append(el("span", "name", b.name), el("span", "pct", Math.round(b.pct) + "%" + (b.marker != null ? " of " + Math.round(b.marker) + "% time" : "")));
      const bar = el("div", "bar");
      const fill = el("div", "fill " + b.colour);
      fill.style.width = Math.min(100, Math.max(0, b.pct)) + "%";
      bar.append(fill);
      if (b.marker != null) { const m = el("div", "marker"); m.style.left = b.marker + "%"; bar.append(m); }
      const sub = el("div", "bar-sub");
      const bits = [];
      if (b.detail) bits.push(b.detail);
      if (b.resets_at) bits.push("resets " + when(b.resets_at) + " (in " + span(b.resets_at - d.now) + ")");
      sub.textContent = bits.join(" · ");
      row.append(head, bar, sub);
      body.append(row);
    });
    if (d.note) body.append(el("p", "note", d.note));
    if (d.error) body.append(el("p", "error", (d.stale ? "Showing last good figures. " : "") + d.error));
    const f = card.querySelector(".fetched");
    f.textContent = d.as_of ? "Fetched " + when(d.as_of) + " (" + span(d.now - d.as_of) + " ago)" : "";
  }

  // Compact view: one narrow panel (one line per bar, a thin bar, "resets in 2d 3h", "5m ago").
  const until = (t, now) => {
    let m = Math.max(0, Math.round((t - now) / 60));
    const d = Math.floor(m / 1440), h = Math.floor((m % 1440) / 60); m %= 60;
    return "resets in " + (d ? d + "d " + h + "h" : h ? h + "h " + m + "m" : m + "m");
  };
  const ago = (s) => { const m = Math.round(s / 60); return m < 1 ? "just now" : m < 60 ? m + "m ago" : Math.round(m / 60) + "h ago"; };

  function renderCompact(card, d) {
    const body = card.querySelector(".body");
    body.replaceChildren();
    card.querySelector(".pago").textContent = d.as_of ? ago(d.now - d.as_of) : "";
    (d.warnings || []).forEach((w) => {
      const p = el("div", "pwarn " + w.level, w.text + " ");
      if (w.login) { const a = el("a", null, "Settings"); a.href = "/settings#" + d.id; p.append(a); }
      body.append(p);
    });
    (d.bars || []).forEach((b) => {
      const row = el("div", "pbar" + (d.stale ? " stale" : ""));
      const line = el("div", "pline");
      line.append(el("span", "pname", b.name), el("span", "ppct " + b.colour, Math.round(b.pct) + "%"));
      if (b.marker != null) line.append(el("span", "dim", "· " + Math.round(b.marker) + "% of time"));
      if (b.detail) line.append(el("span", "dim", b.detail));
      line.append(el("span", "flex"));
      if (b.resets_at) line.append(el("span", "dim", until(b.resets_at, d.now)));
      const track = el("div", "ptrack");
      const fill = el("div", "pfill " + b.colour);
      fill.style.width = Math.min(100, Math.max(0, b.pct)) + "%";
      track.append(fill);
      if (b.marker != null) { const m = el("div", "pmark"); m.style.left = b.marker + "%"; track.append(m); }
      row.append(line, track);
      body.append(row);
    });
    if (!(d.bars || []).length && !d.error) body.append(el("div", "pnote", "No limits reported"));
    if (d.note) body.append(el("div", "pnote", d.note));
    if (d.error) body.append(el("div", "perr", (d.stale ? "Showing last good figures. " : "") + d.error));
  }

  const compact = root && root.dataset.view === "compact";

  function load(card, fresh) {
    const id = card.dataset.id;
    card.classList.add("loading");
    fetch("/api/usage/" + encodeURIComponent(id) + (fresh ? "?fresh=1" : ""), { cache: "no-store" })
      .then((r) => r.json())
      .then((d) => (compact ? renderCompact : render)(card, d))
      .catch((e) => (compact ? renderCompact : render)(card, { id: id, error: "Could not reach the board: " + e }))
      .finally(() => card.classList.remove("loading"));
  }

  document.querySelectorAll(".card[data-id], .pcard[data-id]").forEach((c) => load(c, false));
  const all = document.getElementById("refresh-all");
  if (all) all.addEventListener("click", (ev) => {
    ev.preventDefault();
    document.querySelectorAll(".pcard[data-id]").forEach((c) => load(c, true));
  });
  document.querySelectorAll(".fetch-now").forEach((a) => a.addEventListener("click", (ev) => {
    ev.preventDefault();
    load(document.getElementById("card-" + a.dataset.id), true);
  }));
})();
