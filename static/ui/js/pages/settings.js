import { h, replace } from "../dom.js";
import { icon } from "../icons.js";
import { api } from "../api.js";
import { store } from "../store.js";
import { toast } from "../toast.js";
import { timeAgo } from "../format.js";
import { createDialog } from "../dialog.js";
import { setDisabled } from "../tip.js";
import { setLeaveGuard, replaceUrl } from "../router.js";
import { pageHeading, notice } from "./common.js";

export const title = "Settings";

// "Setup" is how the app is configured; "Library" is what you have decided about your titles.
const GROUPS = [["setup", "Setup"], ["library", "Library"]];
const SECTIONS = [
  { group: "setup", id: "connections", label: "Connections", icon: "link", blurb: "Connect any number of Radarr and Sonarr services." },
  { group: "setup", id: "naming", label: "Naming", icon: "folder", blurb: "Choose where trailers live and how downloaded files are named." },
  { group: "setup", id: "behavior", label: "Behavior", icon: "sliders", blurb: "How trailers are matched and what happens when TMDB has nothing suitable." },
  { group: "setup", id: "tmdb", label: "TMDB", icon: "key", blurb: "Credentials used to find trailers for each title." },
  { group: "setup", id: "ytdlp", label: "Downloads", icon: "terminal", blurb: "Video quality, file type, and the yt-dlp downloader." },
  { group: "setup", id: "automation", label: "Automation", icon: "arrows-rotate", blurb: "How often connected services sync, which titles are grabbed, and how long activity is kept." },
  { group: "setup", id: "notifications", label: "Notifications", icon: "bell", blurb: "Send download results to a Discord webhook." },
  { group: "setup", id: "security", label: "Security", icon: "key", blurb: "Require a password to open Trailer Park, and give scripts and plugins a token." },
  { group: "library", id: "ignored", label: "Ignored", icon: "ban", blurb: "Titles you don't want a trailer for. They are left out of Missing, Grab missing and automatic grabs." },
];
const SECRET_KEYS = ["tmdb_api_key", "discord_webhook_url", "auth_password"];
const INTERVALS = [[0, "Off"], [5, "5 minutes"], [10, "10 minutes"], [15, "15 minutes"], [30, "30 minutes"], [60, "1 hour"], [360, "6 hours"], [1440, "24 hours"]];
const RETENTION = [[60, "60 days"], [90, "90 days"], [180, "180 days"], [365, "1 year"], [0, "Forever"]];
const SEASON_FALLBACK = [["first", "First season (spoiler-free)"], ["latest", "Latest season"], ["off", "Off"]];
// The menu's starting list; the API takes any two-letter code.
const LANGUAGES = [["", "No preference"], ["original", "Original language"],
  ["zh", "Chinese"], ["cs", "Czech"], ["da", "Danish"], ["nl", "Dutch"], ["en", "English"], ["fi", "Finnish"],
  ["fr", "French"], ["de", "German"], ["hi", "Hindi"], ["hu", "Hungarian"], ["it", "Italian"], ["ja", "Japanese"],
  ["ko", "Korean"], ["no", "Norwegian"], ["pl", "Polish"], ["pt", "Portuguese"], ["ru", "Russian"],
  ["es", "Spanish"], ["sv", "Swedish"], ["tr", "Turkish"]];
const QUALITY = [[480, "480p"], [720, "720p"], [1080, "1080p"], [2160, "4K"]];
const REQUIRE_LOGIN = [["no", "No"], ["always", "Yes"], ["local", "Yes, except from the local network"]];

/* ── Small form pieces ─────────────────────────────────────────────── */
let uid = 0;
function field(label, hint, control, id, badge) {
  // The hint sits beside the label, not inside it, so the field's name is just its title; the hint is its description.
  const title = h("label", { class: "label", for: id }, label);
  const note = hint ? h("span", { class: "label__hint", id: `${id}-hint` }, hint) : null;
  if (note) control.setAttribute("aria-describedby", note.id);
  return h("div", { class: "field" }, note || badge ? h("div", { class: "field__head" }, title, note, badge) : title, control);
}
function textInput(value, onInput, extra = {}) {
  const id = `f${++uid}`;
  const el = h("input", { class: "input input--full", id, value: value ?? "", autocomplete: "off", spellcheck: "false", oninput: (e) => onInput(e.target.value), ...extra });
  return { el, id };
}
function selectInput(options, value, onChange) {
  const id = `f${++uid}`;
  const list = options.some(([v]) => String(v) === String(value)) ? options : [...options, [value, String(value)]];
  const el = h("select", { class: "select select--full", id, onchange: (e) => onChange(e.target.value) },
    list.map(([v, l]) => h("option", { value: v, selected: String(v) === String(value) }, l)));
  return { el, id };
}
function toggle(label, description, on, onChange) {
  let state = on;
  const knob = h("span", { class: "switch__knob" });
  const el = h("button", { type: "button", role: "switch", "aria-checked": String(state), class: "switch",
    onclick: () => { state = !state; el.setAttribute("aria-checked", String(state)); onChange(state); } },
    h("span", { class: "switch__text" }, h("span", { class: "switch__label" }, label), h("span", { class: "switch__desc" }, description)),
    h("span", { class: "switch__track" }, knob));
  return el;
}
const btn = (cls, label, onclick, ic, extra = {}) => h("button", { type: "button", class: `btn ${cls}`, onclick, ...extra }, ic ? icon(ic) : null, label);
const card = (...kids) => h("div", { class: "card" }, kids);

/* ── Page ──────────────────────────────────────────────────────────── */

export function mount(container, { query, navigate }) {
  const wanted = query.get("section") === "scoring" ? "behavior" : query.get("section"); // "scoring" was renamed
  let section = SECTIONS.some((s) => s.id === wanted) ? wanted : "connections";
  let server = null;                 // last settings from the API
  let draft = {};                    // editable copy of public settings
  let secrets = {};                  // {tmdb_api_key, discord_webhook_url, auth_password, clear_*}
  let confirmation = "";             // the new password, typed again
  let loginChoice = null;            // unsaved "Require login" answer
  let tokenDialog = null;            // the only place a new token is ever shown
  let ytdlp = null;
  let stopped = false;
  let nextTimer = null;

  const navEl = h("nav", { class: "settings-nav", "aria-label": "Settings sections" });
  const headEl = h("div", { class: "panel__head settings__head" });
  const bodyEl = h("div", { class: "settings__body" });
  const footEl = h("div", { class: "settings__foot" });
  const bannerEl = h("div", { class: "banners" });
  container.append(h("div", { class: "page" }, pageHeading("Settings"), bannerEl,
    h("div", { class: "settings" }, navEl,
      h("section", { class: "panel settings__panel", "aria-labelledby": "settings-title" }, headEl, bodyEl, footEl))));

  const dirtyKeys = () => Object.keys(draft).filter((k) => String(draft[k]) !== String(server.settings[k]));
  // "Require login" is one question to the visitor; the server knows it as "is there a password" plus the local exception.
  const savedLogin = () => !server.auth.password ? "no" : server.settings.auth_local_bypass === "on" ? "local" : "always";
  const loginMode = () => loginChoice ?? savedLogin();
  const dirty = () => dirtyKeys().length > 0 || loginMode() !== savedLogin() || SECRET_KEYS.some((k) => secrets[k] || secrets[`clear_${k}`]);
  function setDraft(key, value) { draft[key] = value; paintFoot(); }
  function setSecret(key, value) { secrets[key] = value; if (value) secrets[`clear_${key}`] = false; paintFoot(); }

  /* unsaved edits: another section, in-app links and Back/Forward ask with a dialog; reload and close with the browser's.
     Resolves true when it is fine to move on: the edits were saved or thrown away. */
  const unsaved = () => Boolean(server) && dirty();
  function confirmLeave() {
    return new Promise((resolve) => {
      let choice = "";
      const done = async () => {
        if (choice === "discard") discard();
        resolve(choice === "save" ? await save() : choice === "discard");
      };
      const d = createDialog({ title: "Save your changes?", size: "sm", role: "alertdialog", onClose: done });
      const pick = (value) => () => { choice = value; d.close(); };
      const keep = btn("btn--tertiary", "Keep editing", d.close);
      d.body.append(h("p", { class: "hint hint--lead" }, "You have changes to Settings that are not saved."));
      d.footer.append(h("span", {}), h("div", { class: "dialog__actions" }, keep,
        btn("btn--tertiary btn--danger", "Discard changes", pick("discard")),
        btn("btn--primary", "Save changes", pick("save"))));
      keep.focus();
    });
  }
  const unguard = setLeaveGuard({ dirty: unsaved, confirm: confirmLeave });
  const beforeUnload = (e) => { if (unsaved()) e.preventDefault(); };
  window.addEventListener("beforeunload", beforeUnload);

  /* nav + frame */
  function paintNav() {
    replace(navEl, GROUPS.map(([id, label]) => h("div", { class: "settings-nav__group", role: "group", "aria-labelledby": `settings-nav-${id}` },
      h("span", { class: "settings-nav__label", id: `settings-nav-${id}` }, label),
      SECTIONS.filter((s) => s.group === id).map((s) => h("a", { class: "settings-nav__item", href: `/settings?section=${s.id}`, "aria-current": s.id === section ? "page" : null,
        onclick: (e) => { e.preventDefault(); openSection(s.id); } },
        icon(s.icon), s.label)))));
    navEl.querySelector('[aria-current="page"]')?.scrollIntoView({ inline: "nearest", block: "nearest" });
  }
  async function openSection(id) {
    if (id !== section) {
      if (unsaved() && !await confirmLeave()) return;
      section = id; replaceUrl(`/settings?section=${id}`); paintSection();
    }
    container.querySelector(`[aria-current="page"]`)?.focus();
  }
  let saveMsg = "";
  function paintFoot() {
    if (section === "connections" || section === "ignored") { replace(footEl); footEl.hidden = true; return; }
    footEl.hidden = false;
    const d = dirty();
    replace(footEl,
      h("span", { class: "settings__saved", role: "status" }, saveMsg ? [icon("check"), saveMsg] : null),
      h("div", { class: "dialog__actions" },
        setDisabled(btn("btn--tertiary", "Discard", discard), !d && "No changes to discard"),
        setDisabled(btn("btn--primary", "Save changes", save), !d && "No changes to save")));
  }
  function discard() { draft = { ...server.settings }; secrets = {}; confirmation = ""; loginChoice = null; saveMsg = ""; paintSection(); }
  async function save() {
    const mode = loginMode();
    const refuse = (message) => { replace(bannerEl, notice("danger", message)); window.scrollTo(0, 0); return false; };
    if (mode !== "no" && !server.auth.password && !secrets.auth_password) return refuse("Enter a password to turn login on.");
    if (secrets.auth_password && secrets.auth_password !== confirmation) return refuse("The two passwords don't match.");
    const turningOff = mode === "no" && server.auth.password;
    if (turningOff && !await confirmAction("Turn off login?",
      "The password and API token are removed, and anyone who can reach Trailer Park can use it. Anything using the token, such as a plugin, needs a new one if you turn login on again.",
      "Turn off login")) return false;
    const payload = {};
    for (const k of dirtyKeys()) payload[k] = draft[k];
    for (const k of SECRET_KEYS) {
      if (secrets[k]) payload[k] = secrets[k];
      if (secrets[`clear_${k}`]) payload[`clear_${k}`] = true;
    }
    if (turningOff) payload.clear_auth_password = true;
    try {
      server = await api.put("/settings", payload);
      draft = { ...server.settings }; secrets = {}; confirmation = ""; loginChoice = null; replace(bannerEl);
      if (payload.auth_password) document.documentElement.dataset.auth = "on";   // shows Log out
      if (turningOff) document.documentElement.dataset.auth = "";
      saveMsg = "Changes saved";
      paintSection();
      setTimeout(() => { saveMsg = ""; if (!stopped) paintFoot(); }, 2500);
      return true;
    } catch (e) { return refuse(e.message); }
  }

  function paintSection() {
    const def = SECTIONS.find((s) => s.id === section);
    paintNav();
    replace(headEl, h("div", {}, h("h2", { id: "settings-title", class: "panel__title" }, def.label), h("p", { class: "settings__blurb" }, def.blurb)));
    clearInterval(nextTimer);
    bodyEl.classList.toggle("settings__body--flush", section === "ignored");
    replace(bodyEl, ({ connections, ignored, naming, behavior, tmdb, ytdlp: downloads, automation, notifications, security }[section])());
    paintFoot();
  }

  /* ── Connections ─────────────────────────────────────────────────── */
  function connections() {
    const online = new Map((store.get("overview")?.connections || []).map((c) => [c.id, c]));
    const list = h("div", { class: "stack" });
    const render = () => replace(list, server.connections.map((c) => connectionCard(c, online.get(c.id), render)),
      server.connections.length ? null : h("p", { class: "muted" }, "No connections yet."));
    render();
    const addHolder = h("div", {});
    const close = () => { replace(addHolder); add.hidden = false; };
    const add = btn("btn--primary", "Add connection", () => { add.hidden = true; addHolder.replaceChildren(connectionForm(null, () => { close(); render(); }, close)); addHolder.querySelector("input")?.focus(); }, "plus");
    return h("div", { class: "stack" },
      h("div", { class: "split" }, h("div", {}, h("div", { class: "card__title" }, "Connected services"), h("div", { class: "hint" }, "Connections are merged into the Movies or Shows view based on their type.")), add),
      addHolder, list);
  }
  function connectionCard(c, live, rerender) {
    const holder = h("div", {});
    const status = !live ? null : live.online ? h("span", { class: "status status--success" }, "Connected") : h("span", { class: "status status--danger", title: live.error }, "Unreachable");
    const el = card(
      h("div", { class: "split" },
        h("div", { class: "row-gap" }, h("div", { class: "file__icon" }, icon(c.type === "radarr" ? "film" : "tv")),
          h("div", {}, h("div", { class: "card__title" }, c.name), h("div", { class: "hint mono card__address" }, c.url),
            c.path_from ? h("div", { class: "hint mono card__address" }, `${c.path_from} → ${c.path_to}`) : null)),
        h("div", { class: "row-gap" }, status,
          btn("btn--tertiary btn--sm", "Edit", () => { holder.replaceChildren(connectionForm(c, () => { replace(holder); rerender(); }, () => replace(holder))); }, "pen"),
          btn("btn--tertiary btn--sm btn--danger", "Remove", () => removeConnection(c, rerender), "trash"))),
      live && !live.online && live.error ? h("p", { class: "hint tone-danger" }, live.error) : null, holder);
    return el;
  }
  function connectionForm(existing, done, cancel) {
    const f = { name: existing?.name || "", type: existing?.type || "radarr", url: existing?.url || "", api_key: "",
      path_from: existing?.path_from || "", path_to: existing?.path_to || "" };
    const err = h("div", {});
    const typeSel = selectInput([["radarr", "Radarr"], ["sonarr", "Sonarr"]], f.type, (v) => { f.type = v; });
    typeSel.el.disabled = !!existing;
    const name = textInput(f.name, (v) => { f.name = v; });
    const sameServer = (a, b) => { try { return new URL(a).origin === new URL(b).origin; } catch { return false; } };
    const keyHint = () => !existing ? "API key"
      : sameServer(f.url, existing.url) ? "Leave blank to keep the saved key" : "Enter the API key for this server";
    const url = textInput(f.url, (v) => { f.url = v; key.el.placeholder = keyHint(); }, { placeholder: "http://radarr:7878" });
    const key = textInput("", (v) => { f.api_key = v; }, { type: "password", placeholder: keyHint() });
    const from = textInput(f.path_from, (v) => { f.path_from = v; }, { placeholder: "/data/media" });
    const to = textInput(f.path_to, (v) => { f.path_to = v; }, { placeholder: "/media" });
    const go = btn("btn--primary", "Test and save", async () => {
      setDisabled(go, "Testing the connection…"); replace(err);
      try {
        const body = { ...f, ...(existing ? { id: existing.id } : {}) };
        const r = await api.post("/connections/test", body);
        toast(r.message, "success");
        server.connections = (await api.get("/settings")).connections;
        store.set("overview", await api.get("/overview"));
        done();
      } catch (e) { replace(err, notice("danger", e.message)); setDisabled(go, null); }
    });
    return h("form", { class: "subform", onsubmit: (e) => { e.preventDefault(); go.click(); } },
      h("div", { class: "grid2" }, field("Name", null, name.el, name.id), field("Type", existing ? "Can't be changed" : null, typeSel.el, typeSel.id),
        field("Base URL", null, url.el, url.id), field("API key", null, key.el, key.id)),
      group("Path mapping", "Optional. Fill in both only if Radarr or Sonarr sees your media at a different path than Trailer Park does.",
        h("div", { class: "grid2" }, field("Path in Radarr or Sonarr", null, from.el, from.id), field("Path in Trailer Park", null, to.el, to.id))),
      err, h("div", { class: "dialog__actions" }, btn("btn--tertiary", "Cancel", cancel), go));
  }
  function removeConnection(c, rerender) {
    const d = createDialog({ title: `Remove ${c.name}?`, size: "sm", role: "alertdialog", tone: "danger" });
    const err = h("div", {});
    d.body.append(h("p", { class: "hint hint--lead" }, "Trailer Park will stop watching this connection. Your trailer files and the Arr itself are not touched."), err);
    d.footer.append(h("span", {}), h("div", { class: "dialog__actions" }, btn("btn--tertiary", "Cancel", d.close),
      btn("btn--danger-solid", "Remove", async () => {
        try {
          const keep = server.connections.filter((x) => x.id !== c.id).map(({ id, name, type, url }) => ({ id, name, type, url }));
          server = await api.put("/settings", { connections: keep });
          draft = { ...server.settings, ...Object.fromEntries(dirtyKeysFrom(draft)) };
          store.set("overview", await api.get("/overview"));
          d.close(); rerender(); toast(`Removed ${c.name}.`, "info");
        } catch (e) { replace(err, notice("danger", e.message)); }
      })));
  }
  const dirtyKeysFrom = (d) => Object.entries(d).filter(([k, v]) => String(v) !== String(server.settings[k]));

  /* ── Ignored ─────────────────────────────────────────────────────── */
  function ignored() {
    const list = h("ul", { class: "ignored-list" }, h("li", { class: "ignored-empty" }, "Loading…"));
    const render = (items) => replace(list, items.length ? items.map((i) => ignoredRow(i, items, render))
      : h("li", { class: "ignored-empty" }, "Nothing is ignored. Use Ignore on a title in Missing to leave it out."));
    api.get("/ignored").then((r) => { if (!stopped && section === "ignored") render(r.items); })
      .catch((e) => replace(list, h("li", { class: "ignored-empty" }, notice("danger", e.message))));
    return h("div", {}, h("div", { class: "ignored-head", "aria-hidden": "true" }, h("span", {}, "Title"), h("span", {}, "Actions")), list);
  }
  function ignoredRow(item, items, render) {
    const label = [item.title, item.year].filter(Boolean).join(" ");
    const undo = btn("btn--tertiary btn--sm", "Un-ignore", async () => {
      setDisabled(undo, "Working…");
      try {
        await api.post(`/items/${item.connection_id}/${item.id}/ignore`, { ignored: false });
        toast(`${label} is no longer ignored.`, "info");
        render(items.filter((x) => x !== item));
        store.set("overview", await api.get("/overview"));
      } catch (e) { toast(e.message, "danger"); setDisabled(undo, null); }
    }, "xmark", { "aria-label": `Un-ignore ${label}` });
    return h("li", { class: "ignored-row" },
      h("div", {},
        h("div", { class: "trailer-row__name" }, icon(item.type === "series" ? "tv" : "film", "icon tone-neutral"), h("span", {}, item.title)),
        h("div", { class: "trailer-row__meta" }, [item.year, item.connection_name].filter(Boolean).join(" · "))),
      undo);
  }

  /* ── Naming ──────────────────────────────────────────────────────── */
  function naming() {
    const preview = h("div", { class: "mono preview" });
    const note = h("div", {});
    let t = null;
    async function refresh() {
      try {
        const r = await api.post("/settings/naming-preview", { template: draft.filename_template, folder: draft.trailer_folder, container: draft.container });
        replace(preview, `<movie folder>/${r.path}`);
        replace(note);
      } catch (e) { replace(preview, "—"); replace(note, notice("danger", e.message)); }
    }
    const queue = () => { clearTimeout(t); t = setTimeout(refresh, 250); };
    const root = textInput(draft.media_root, (v) => { setDraft("media_root", v); queue(); });
    const folder = textInput(draft.trailer_folder, (v) => { setDraft("trailer_folder", v); queue(); });
    const tpl = textInput(draft.filename_template, (v) => { setDraft("filename_template", v); queue(); });
    refresh();
    return h("div", { class: "stack" },
      field("Media folder", "Where your Radarr/Sonarr libraries live inside this container", root.el, root.id),
      h("div", { class: "grid2" }, field("Trailer folder", "Leave blank to save beside the media file", folder.el, folder.id), field("File name template", null, tpl.el, tpl.id)),
      card(h("div", { class: "card__title" }, icon("folder", "icon tone-accent"), "Output preview"), preview, note,
        h("p", { class: "hint" }, "Files that don't match this template get a ", h("span", { class: "tone-warning" }, "Name mismatch"), " tag. Titles with more than one trailer get a ", h("span", { class: "tone-info" }, "Multiple found"), " tag; having several is allowed and isn't an error.")),
      group("Available variables", null, h("div", { class: "chips" }, ["{title}", "{year}"].map((t2) => h("span", { class: "chip mono" }, t2)))));
  }

  /* ── Behavior ────────────────────────────────────────────────────── */
  function termEditor(key, label, tone, caption) {
    const wrap = h("div", { class: "terms" });
    const terms = () => String(draft[key] || "").split(",").map((s) => s.trim()).filter(Boolean);
    const set = (list) => { setDraft(key, list.join(",")); render(); };
    const input = h("input", { class: "terms__input", "aria-label": `Add ${label.toLowerCase()} keyword`, placeholder: "+ Add keyword", autocomplete: "off",
      onkeydown: (e) => {
        if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); }
        else if (e.key === "Backspace" && !input.value && terms().length) set(terms().slice(0, -1));
      }, onblur: () => add() });
    function add() { const v = input.value.trim().replace(/,/g, " "); if (v && !terms().some((x) => x.toLowerCase() === v.toLowerCase())) set([...terms(), v]); else input.value = ""; }
    function render() {
      replace(wrap, terms().map((w, i) => h("span", { class: `chip chip--${tone}` }, w,
        h("button", { type: "button", class: "chip__x", "aria-label": `Remove keyword ${w}`, onclick: () => set(terms().filter((_, j) => j !== i)) }, icon("xmark")))), input);
      if (document.activeElement === document.body) input.focus();
    }
    render();
    return h("div", {}, h("div", { class: "label" }, label), h("div", { class: `hint tone-${tone}` }, caption), wrap);
  }
  const group = (heading, blurb, ...kids) => h("section", { class: "group" },
    h("div", {}, h("h3", { class: "group__title" }, heading), blurb ? h("p", { class: "hint" }, blurb) : null), ...kids);
  function seasonFallback() {
    const sel = selectInput(SEASON_FALLBACK, draft.season_fallback, (v) => setDraft("season_fallback", v));
    // The one-line hint stays visible (and describes the select); the detail folds away.
    const more = h("details", { class: "disclosure hint narrow" },
      h("summary", {}, "How the fallback works"),
      h("div", { class: "disclosure__body" },
        h("p", {}, h("strong", {}, "First season"), " tries season 1, then season 2. ",
          h("strong", {}, "Latest season"), " tries the newest season, the one before it, then season 1. At most three lookups; specials are skipped."),
        h("p", {}, "Show-level trailers that mention a later season (“Season 8”, “Final Season”) are ranked last, but still used if nothing else exists."),
        h("p", {}, "The keywords ", h("span", { class: "mono" }, "season 1"), " and ", h("span", { class: "mono" }, "season 01"),
          " are positive keywords by default and add score. Existing installs keep their saved keywords.")));
    const el = field("TV season fallback", "Used only when a show has no show-level trailer on TMDB.", sel.el, sel.id);
    sel.el.classList.add("select--half");
    el.append(more);
    return el;
  }
  function youtubeSearch() {
    const sel = selectInput([["off", "Off"], ["on", "On"]], draft.youtube_search, (v) => setDraft("youtube_search", v));
    sel.el.classList.add("select--half");
    return field("YouTube search fallback", "Search YouTube directly. Results are scored with the same keywords.", sel.el, sel.id);
  }
  function language() {
    const other = selectInput([["on", "Use the best match"], ["off", "No fallback"]], draft.language_fallback, (v) => setDraft("language_fallback", v));
    const otherField = field("If it isn’t available", "", other.el, other.id);
    const preferred = selectInput(LANGUAGES, draft.preferred_language, (v) => { setDraft("preferred_language", v); otherField.hidden = !v; });
    // Only means something once there is a preferred language.
    otherField.hidden = !draft.preferred_language;
    // Subtitles need a language, so the list starts after "No preference" and "Original language".
    const subtitles = selectInput([["", "Off"], ...LANGUAGES.slice(2)], draft.subtitle_language, (v) => setDraft("subtitle_language", v));
    subtitles.el.classList.add("select--half");
    return h("div", { class: "stack" },
      h("div", { class: "grid2" }, field("Preferred language", "", preferred.el, preferred.id), otherField),
      field("Subtitles", "Added only when the video’s uploader provides them.", subtitles.el, subtitles.id));
  }
  function behavior() {
    return h("div", { class: "stack stack--loose" },
      group("Keywords", "Trailer titles are scored against these words to pick the best match.",
        h("div", { class: "grid2" }, termEditor("preferred_terms", "Positive keywords", "success", "Increase score"), termEditor("excluded_terms", "Negative keywords", "danger", "Reduce score"))),
      group("Language", "Which language the trailer and its subtitles should be in.", language()),
      group("Fallbacks", "What to try when TMDB has no suitable trailer for a title.",
        seasonFallback(), youtubeSearch()));
  }

  /* ── Secrets (TMDB, Discord) ─────────────────────────────────────── */
  function secretField(key, label, hint, service, testLabel) {
    const configured = server.configured[service];
    const input = textInput("", (v) => setSecret(key, v), { type: "password", placeholder: configured ? "Configured. Leave blank to keep it." : "Not set" });
    const result = h("div", {});
    const test = btn("btn--secondary", testLabel, async () => {
      setDisabled(test, "Testing…"); replace(result);
      try {
        const body = secrets[key] ? { [key]: secrets[key] } : {};
        const r = await api.post(`/settings/test/${service}`, body);
        replace(result, notice("info", r.message || "Works."));
      } catch (e) { replace(result, notice("danger", e.message)); }
      setDisabled(test, null);
    }, service === "discord" ? "play" : "check");
    return h("div", { class: "stack" },
      h("div", { class: "field" },
        field(label, hint, input.el, input.id, configured ? h("span", { class: "status status--success" }, "Configured") : h("span", { class: "status" }, "Not set")),
        h("div", { class: "row-gap" },
          test,
          configured ? btn("btn--tertiary btn--danger", "Remove", () => { secrets[`clear_${key}`] = true; secrets[key] = ""; paintFoot(); toast("Press Save changes to remove it.", "info"); }, "trash") : null)),
      result);
  }
  const tmdb = () => h("div", { class: "stack narrow" },
    secretField("tmdb_api_key", "TMDB API key", "Required to find trailers", "tmdb", "Test key"),
    h("p", { class: "hint" }, "A free key from themoviedb.org. It's used to look up each title and its official trailers before anything is downloaded."));

  /* ── Downloads / yt-dlp ──────────────────────────────────────────── */
  function downloads() {
    const statusEl = h("div", { class: "stack" });
    const paintYt = () => {
      if (!ytdlp) { replace(statusEl, h("p", { class: "muted" }, "Loading…")); return; }
      const stateChip = ytdlp.up_to_date ? h("span", { class: "status status--success" }, "Up to date") : ytdlp.latest ? h("span", { class: "status status--warning" }, `${ytdlp.latest} available`) : null;
      const busy = (b, fn) => async () => { setDisabled(b, "Working…"); try { ytdlp = await fn(); } catch (e) { toast(e.message, "danger", 8000); } paintYt(); };
      const check = btn("btn--secondary", "Check for updates", () => busy(check, () => api.post("/yt-dlp/check", {}))());
      const upd = btn("btn--primary", "Update", () => busy(upd, async () => { const r = await api.post("/yt-dlp/update", {}); toast("yt-dlp updated.", "success"); return r; })(), "download");
      replace(statusEl, card(h("div", { class: "split" },
        h("div", { class: "row-gap" }, h("div", { class: "file__icon" }, icon("terminal")),
          h("div", {}, h("div", { class: "row-gap" }, h("span", { class: "card__title" }, "yt-dlp"), stateChip),
            h("div", { class: "hint mono" }, `version ${ytdlp.active || "unknown"}${ytdlp.using_override ? " (updated copy)" : ""}`),
            ytdlp.last_checked ? h("div", { class: "hint" }, `Checked ${timeAgo(ytdlp.last_checked)} ago`) : null)),
        h("div", { class: "row-gap" }, check, upd)),
        ytdlp.last_error ? h("p", { class: "hint tone-warning" }, `Last check failed: ${ytdlp.last_error}`) : null),
        cookiesCard(ytdlp.cookies));
    };
    /* Read-only: the file is picked up by name, so there is nothing to set here. */
    const cookiesCard = (c) => {
      if (!c) return null;
      const chip = c.state === "ok" ? h("span", { class: "status status--success" }, "In use")
        : c.state === "unreadable" ? h("span", { class: "status status--danger" }, "Unreadable")
        : h("span", { class: "status" }, "Not found");
      const hint = c.state === "unreadable" ? "Something is at this path but it is not a file Trailer Park can read (wrong permissions, or a folder), so downloads fail until it is fixed or removed."
        : c.state === "ok" ? "Passed to yt-dlp for downloads and searches. The contents are never shown or logged."
        : "Optional. Put a Netscape-format cookies.txt at this path to download age-restricted or region-gated videos.";
      return card(h("div", { class: "row-gap" }, h("div", { class: "file__icon" }, icon("folder")),
        h("div", {}, h("div", { class: "row-gap" }, h("span", { class: "card__title" }, "Cookies file"), chip),
          h("div", { class: "hint mono" }, c.path), h("div", { class: "hint" }, hint))));
    };
    if (!ytdlp) api.get("/yt-dlp").then((r) => { ytdlp = r; if (!stopped && section === "ytdlp") paintYt(); }).catch(() => {});
    paintYt();
    const q = selectInput(QUALITY, draft.video_quality, (v) => setDraft("video_quality", v));
    const c = selectInput([["mkv", "mkv"], ["mp4", "mp4"]], draft.container, (v) => setDraft("container", v));
    const n = selectInput([1, 2, 3, 4].map((x) => [x, String(x)]), draft.max_concurrent_downloads, (v) => setDraft("max_concurrent_downloads", v));
    return h("div", { class: "stack" }, statusEl,
      h("div", { class: "grid3" }, field("Resolution", "Maximum", q.el, q.id), field("Output container", null, c.el, c.id), field("Concurrent downloads", null, n.el, n.id)),
      h("p", { class: "hint" }, "mp4 prefers H.264 video so files play on more devices. Changing these only affects new downloads."));
  }

  /* ── Automation ──────────────────────────────────────────────────── */
  function automation() {
    const iv = selectInput(INTERVALS, draft.watch_interval_minutes, (v) => setDraft("watch_interval_minutes", v));
    const rt = selectInput(RETENTION, draft.activity_retention_days, (v) => setDraft("activity_retention_days", v));
    const nextEl = h("span", { class: "mono field__value" });
    const syncBtn = btn("btn--secondary btn--sm", "Sync now", async () => {
      setDisabled(syncBtn, "Starting a sync…");
      try { await api.post("/watcher/run", {}); toast("Sync started.", "info"); store.set("overview", await api.get("/overview")); }
      catch (e) { toast(e.message, "danger"); }
      paintNext();
    }, "arrows-rotate");
    function paintNext() {
      const w = store.get("overview")?.watcher;
      replace(nextEl, !w ? "—" : !w.enabled ? "Off" : w.syncing ? "Syncing…" : nextIn(w.next_run_at));
      setDisabled(syncBtn, w?.syncing && "A sync is already running");
    }
    paintNext();
    nextTimer = setInterval(paintNext, 1000);
    return h("div", { class: "stack stack--loose" },
      group("Syncing", "A sync is a lightweight check for added or changed titles. Trailer searches and downloads only run when something relevant changed.",
        h("div", { class: "grid2" },
          field("Sync interval", "How often to check every connection", iv.el, iv.id),
          h("div", { class: "field" }, h("span", { class: "label", id: "next-sync-label" }, "Next sync"),
            h("div", { class: "field__row", role: "group", "aria-labelledby": "next-sync-label" }, nextEl, syncBtn)))),
      group("Monitored", null,
        toggle("Only grab monitored titles", "The sync and Grab missing skip titles that Radarr or Sonarr has unmonitored. They stay in Trailers, and you can still grab them one at a time.", draft.only_monitored === "on", (v) => setDraft("only_monitored", v ? "on" : "off"))),
      group("Retention", null,
        h("div", { class: "grid2" }, field("Activity retention", "Older entries are removed automatically", rt.el, rt.id))));
  }
  function nextIn(iso) {
    const s = Math.round((Date.parse(iso || "") - Date.now()) / 1000);
    if (Number.isNaN(s)) return "—";
    if (s <= 0) return "Due";
    const m = Math.floor(s / 60);
    return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : m ? `${m}m ${s % 60}s` : `${s}s`;
  }

  /* ── Notifications ───────────────────────────────────────────────── */
  const notifications = () => h("div", { class: "stack" },
    secretField("discord_webhook_url", "Discord webhook URL", "Optional. Must be a discord.com webhook.", "discord", "Send test"),
    group("Events to send", null,
      h("div", { class: "stack stack--tight" },
        toggle("Trailer downloaded", "Send the title, source and file name after a successful download.", draft.notify_success === "on", (v) => setDraft("notify_success", v ? "on" : "off")),
        toggle("Grab failed", "Notify when a grab fails, such as no suitable match or a yt-dlp error. The message includes the reason.", draft.notify_failure === "on", (v) => setDraft("notify_failure", v ? "on" : "off")))),
    h("p", { class: "hint" }, "Batches and Sync now send one summary instead of one message per title."));

  /* ── Security ────────────────────────────────────────────────────── */
  function confirmAction(heading, text, label) {
    return new Promise((resolve) => {
      let ok = false;
      const d = createDialog({ title: heading, size: "sm", role: "alertdialog", tone: "danger", onClose: () => resolve(ok) });
      const cancel = btn("btn--tertiary", "Cancel", d.close);
      d.body.append(h("p", { class: "hint hint--lead" }, text));
      d.footer.append(h("span", {}), h("div", { class: "dialog__actions" }, cancel, btn("btn--danger-solid", label, () => { ok = true; d.close(); })));
      cancel.focus();
    });
  }
  // Removals apply at once, after asking. Other unsaved edits on the page are kept.
  async function removeNow(payload) {
    const edits = dirtyKeys().map((k) => [k, draft[k]]);
    try {
      server = await api.put("/settings", payload);
      draft = { ...server.settings, ...Object.fromEntries(edits) };
      replace(bannerEl);
      paintSection();
    } catch (e) { toast(e.message, "danger"); }
  }
  function showToken(token) {
    const shown = textInput(token, () => {}, { readonly: true, onfocus: (e) => e.target.select() });
    const result = h("div", {});
    async function copy() {
      replace(result);
      // The clipboard needs HTTPS or localhost. Over plain HTTP, say so and select the token for copying by hand.
      try { await navigator.clipboard.writeText(token); return true; }
      catch {
        replace(result, notice("danger", "Copy failed. The token is selected: press Ctrl+C or Cmd+C to copy it, then close this dialog."));
        shown.el.focus(); shown.el.select();
        return false;
      }
    }
    const d = tokenDialog = createDialog({ title: "Your new API token", size: "sm", backdrop: false });
    d.body.append(h("div", { class: "stack" }, field("API token", "Copy it now. It can't be shown again.", shown.el, shown.id), result));
    d.footer.append(h("span", {}), h("div", { class: "dialog__actions" },
      btn("btn--tertiary", "Copy", async () => { if (await copy()) replace(result, notice("info", "Token copied.")); }, "copy"),
      btn("btn--primary", "Copy and close", async () => { if (await copy()) { d.close(); toast("Token copied.", "success"); } })));
    shown.el.focus();
  }
  function security() {
    const auth = server.auth;
    const status = (on, yes) => on ? h("span", { class: "status status--success" }, yes) : h("span", { class: "status" }, "Not set");
    const current = loginMode();

    // With AUTH_PASSWORD set there is a password whatever is chosen here, so "No" is not offered.
    const mode = selectInput(auth.password_from_env ? REQUIRE_LOGIN.filter(([v]) => v !== "no") : REQUIRE_LOGIN, current, (v) => {
      loginChoice = v;
      if (v === "no") { delete secrets.auth_password; confirmation = ""; }
      setDraft("auth_local_bypass", v === "local" ? "on" : "off");
      paintSection();
      bodyEl.querySelector("select")?.focus();
    });

    const passwordFields = () => {
      if (auth.password_from_env) return h("div", { class: "field" },
        h("div", { class: "field__head" }, h("span", { class: "label" }, "Password"), status(true, "Set")),
        h("p", { class: "hint" }, "Set by the AUTH_PASSWORD environment variable. Change it there, or remove it to turn login off."));
      const attrs = { type: "password", autocomplete: "new-password" };
      const first = textInput(secrets.auth_password || "", (v) => setSecret("auth_password", v), attrs);
      const second = textInput(confirmation, (v) => { confirmation = v; }, attrs);
      return h("div", { class: "stack" },
        field(auth.password ? "New password" : "Password",
          auth.password ? "Leave blank to keep the current one" : `At least ${auth.min_password_length} characters`,
          first.el, first.id, status(auth.password, "Set")),
        field("Confirm password", null, second.el, second.id));
    };

    const tokenBlock = () => {
      if (!auth.password) return h("p", { class: "muted" }, "Save your password first, then generate a token here.");
      const make = btn(auth.api_token ? "btn--tertiary" : "btn--secondary", auth.api_token ? "Replace token" : "Generate token", async () => {
        if (auth.api_token && !await confirmAction("Replace the API token?", "Anything using the current token stops working until you give it the new one.", "Replace token")) return;
        try {
          const { token } = await api.post("/settings/api-token", {});
          if (stopped) return;
          server.auth.api_token = true;
          paintSection();
          bodyEl.querySelector("[data-token]")?.focus(); // where focus returns when the dialog closes
          showToken(token);
        } catch (e) { toast(e.message, "danger"); }
      }, "key", { "data-token": "" });
      return h("div", { class: "stack" },
        h("div", { class: "row-gap" }, status(auth.api_token, "Token saved"),
          auth.api_token_from_env ? h("span", { class: "hint" }, "API_TOKEN from the environment also works.") : null),
        h("div", { class: "row-gap" }, make,
          auth.api_token ? btn("btn--tertiary btn--danger", "Remove", async () => {
            if (await confirmAction("Remove the API token?", "Anything using it stops working.", "Remove token")) removeNow({ clear_auth_api_token: true });
          }, "trash") : null));
    };

    return h("div", { class: "stack stack--loose narrow" },
      h("div", { class: "stack" },
        h("div", { class: "field" },
          field("Require login", null, mode.el, mode.id),
          current === "local" ? h("p", { class: "hint" }, "The local network means a direct visit from a private address. Visits through a reverse proxy that sends forwarding headers, such as X-Forwarded-For, still have to log in. This cannot detect a proxy that sends none, or a Docker setup that hides the visitor's real address, so don't use it if Trailer Park is reachable from the internet that way.") : null),
        current === "no" ? null : passwordFields()),
      current === "no" ? null : group("API token", "For scripts and plugins, sent as “Authorization: Bearer …”. It opens the API only.", tokenBlock()));
  }

  /* ── Boot ────────────────────────────────────────────────────────── */
  api.get("/settings").then((s) => { if (stopped) return; server = s; draft = { ...s.settings }; paintSection(); })
    .catch((e) => replace(bannerEl, notice("danger", e.message)));
  paintNav();
  return () => { stopped = true; tokenDialog?.close(); clearInterval(nextTimer); unguard(); window.removeEventListener("beforeunload", beforeUnload); };
}
