/** Minimal client-side router on the History API. Routes are the four page addresses; the server serves the same shell for each. */
const routes = [];
let current = null;
let outlet = null;
let onChange = () => {};
let guard = null;                        // {dirty, confirm} of a page with unsaved work
let index = history.state?.idx ?? 0;     // position in history, so a blocked Back/Forward can be undone
let undone = null;                       // resolves when that undo lands
let asking = false;

/** A page with unsaved work registers `dirty()` and `confirm()` (resolves true to leave). Returns the remover. */
export function setLeaveGuard(next) {
  guard = next;
  return () => { if (guard === next) guard = null; };
}

// Pages change the URL through these, never `history` directly, so `index` stays right.
export function pushUrl(url) { history.pushState({ idx: ++index }, "", url); }
export function replaceUrl(url) { history.replaceState({ idx: index }, "", url); }

export function defineRoutes(table, mountPoint, changed) {
  routes.splice(0, routes.length, ...table);
  outlet = mountPoint;
  onChange = changed || onChange;
}

function match(pathname) {
  const clean = pathname.replace(/\/+$/, "") || "/";
  return routes.find((r) => r.paths.includes(clean)) || routes.find((r) => r.fallback);
}

async function show(pathname, search, { focus }) {
  const route = match(pathname);
  if (current?.cleanup) { try { current.cleanup(); } catch { /* page teardown must not block navigation */ } }
  const page = await route.load();
  outlet.replaceChildren();
  const query = new URLSearchParams(search);
  const cleanup = page.mount(outlet, { query, navigate });
  current = { route, cleanup };
  document.title = `${page.title} · Trailer Park`;
  onChange(route.name);
  if (focus) outlet.querySelector("h1")?.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

export function navigate(href, { replace = false } = {}) {
  const url = new URL(href, location.origin);
  if (url.pathname + url.search === location.pathname + location.search) return Promise.resolve();
  const go = () => {
    (replace ? replaceUrl : pushUrl)(url.pathname + url.search);
    return show(url.pathname, url.search, { focus: true });
  };
  if (!guard?.dirty()) return go();
  return guard.confirm().then((leave) => (leave ? go() : undefined));
}

async function onPopState(event) {
  if (undone) { const done = undone; undone = null; done(); return; }
  const to = event.state?.idx ?? 0;
  const delta = to - index;
  if (delta && guard?.dirty()) {
    // The browser has already moved: step back first, so the address matches the page while we ask.
    await new Promise((resolve) => { undone = resolve; history.go(-delta); });
    if (asking) return;
    asking = true;
    const leave = await guard.confirm();
    asking = false;
    if (leave) { guard = null; history.go(delta); }
    return;
  }
  index = to;
  show(location.pathname, location.search, { focus: false });
}

export function startRouter() {
  replaceUrl(location.href);
  window.addEventListener("popstate", onPopState);
  document.addEventListener("click", (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest("a[href]");
    if (!link || link.target || link.hasAttribute("download")) return;
    const url = new URL(link.href, location.origin);
    if (url.origin !== location.origin || !routes.some((r) => r.paths.includes(url.pathname.replace(/\/+$/, "") || "/"))) return;
    event.preventDefault();
    navigate(url.pathname + url.search);
  });
  return show(location.pathname, location.search, { focus: false });
}
