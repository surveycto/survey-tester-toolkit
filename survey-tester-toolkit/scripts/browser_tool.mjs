#!/usr/bin/env node
// Packaged generic browser tool for model-directed cases (v0.4.5).
//
// Routine browser operations only: open an isolated Chrome, read the page, click, type, choose,
// press a key, take a screenshot. It has NO knowledge of SurveyCTO field types: the model reads
// the snapshot and decides which element carries the prepared answer.
//
// Isolation: a fresh temporary Chrome profile (no sign-in, cookies or saved sessions), launched with
// Chrome's --use-mock-keychain flag (on macOS, tested launches completed without a keychain prompt), a DevTools port bound to 127.0.0.1, and navigation limited to the form URL published in the session's
// window-open.json (or brief.json before the window opens, for invented local pages only).
//
//   node browser_tool.mjs start      --session DIR [--headless]
//   node browser_tool.mjs goto       --session DIR            (opens the authorized form URL)
//   node browser_tool.mjs snapshot   --session DIR [--out snap-03.json]
//   node browser_tool.mjs click      --session DIR (--ref R | --text "exact visible text" | --role ROLE [--name "exact name"]) [--within GROUP_REF]
//   node browser_tool.mjs ax         --session DIR [--out ax-03.json]   (accessibility tree, all frames)
//   node browser_tool.mjs focus      --session DIR --ax x1:42             (then press Space/Enter/arrows)
//   node browser_tool.mjs fill       --session DIR --ref N --value TEXT
//   node browser_tool.mjs choose     --session DIR --ref N --value OPTION   (<select> elements)
//   node browser_tool.mjs press      --session DIR --key Enter
//   node browser_tool.mjs screenshot --session DIR --out shot-03.png
//   node browser_tool.mjs stop       --session DIR
//
//   Refs from a same-origin child frame look like f1.3. A target must match exactly one element in
//   the page, its same-origin frames and open shadow roots together, or nothing is clicked. A click
//   on a radio, checkbox, option or tab reports selection_confirmed, and fails with
//   selection_not_confirmed when the control does not show the selection afterwards.
//
// Needs playwright-core from the package runtime: set SFC_PLAYWRIGHT_DIR (or THREEWAY_PLAYWRIGHT_DIR)
// to <runtime>/node, as reported by setup.py.
// Chrome is found in its standard location, or set SFC_CHROME to another Chrome/Chromium executable.
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const CHROME = {
  darwin: ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'],
  linux: ['/opt/google/chrome/chrome', '/usr/bin/google-chrome', '/usr/bin/google-chrome-stable'],
  win32: [path.join(process.env.PROGRAMFILES || 'C:/Program Files', 'Google/Chrome/Application/chrome.exe')],
};

function fail(code, extra = {}) {
  process.stdout.write(JSON.stringify({ ok: false, error: code, ...extra }) + '\n');
  process.exit(2);
}

function args(argv) {
  const out = { _: [] };
  for (let i = 0; i < argv.length; i++) {
    if (argv[i].startsWith('--')) {
      const k = argv[i].slice(2);
      const v = argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[++i] : true;
      out[k] = v;
    } else out._.push(argv[i]);
  }
  return out;
}

function loadPlaywright() {
  const dir = process.env.SFC_PLAYWRIGHT_DIR || process.env.THREEWAY_PLAYWRIGHT_DIR;
  if (!dir) fail('playwright_dir_not_set', { hint: 'set SFC_PLAYWRIGHT_DIR to the runtime node folder from setup.py' });
  return createRequire(path.join(path.resolve(dir), 'resolve.js'))('playwright-core');
}

function inside(session, name) {
  const p = path.resolve(session, name);
  if (!p.startsWith(path.resolve(session) + path.sep)) fail('path_outside_session');
  if (!fs.existsSync(path.dirname(p))) fail('out_folder_missing', { hint: '--out is a file name relative to the session folder' });
  return p;
}

function stateFile(session) { return path.join(session, 'browser-tool.json'); }
function readState(session) {
  try { return JSON.parse(fs.readFileSync(stateFile(session), 'utf8').replace(/^\uFEFF/, '')); } catch { fail('browser_not_started'); }
}

function allowedUrl(session) {
  const read = (n) => { try { return JSON.parse(fs.readFileSync(path.join(session, n), 'utf8').replace(/^\uFEFF/, '')); } catch { return null; } };
  const open = read('window-open.json');
  if (open && open.open && open.form_url) return open.form_url;
  const brief = read('brief.json');
  if (brief && brief.origin === 'invented' && /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?\//.test(brief.form_url)) return brief.form_url;
  fail('no_authorized_url', { hint: 'open the reserved form in the configured browser or use browser_host.mjs with its approved URL; a managed window can use browser_session.py wait-open' });
}

async function page(session) {
  const st = readState(session);
  const { chromium } = loadPlaywright();
  let browser;
  try { browser = await chromium.connectOverCDP(`http://127.0.0.1:${st.port}`); }
  catch { fail('browser_unreachable', { hint: 'run start again; earlier evidence is kept' }); }
  const ctx = browser.contexts()[0];
  const pages = ctx.pages();
  const p = pages[pages.length - 1] || await ctx.newPage();
  return { browser, p };
}

function framesOf(p) { return p.frames().filter((fr) => fr !== p.mainFrame()); }
function sameOrigin(url, allowed) {
  if (url === 'about:srcdoc' || url === 'about:blank') return true;
  try {
    const u = new URL(url);
    if (u.protocol === 'blob:') return new URL(u.pathname).origin === allowed.origin;
    return u.origin === allowed.origin;
  } catch { return false; }
}
function originOf(url) { try { return new URL(url).origin; } catch { return String(url).split(':')[0]; } }

// Page reading runs inside each readable document. It lists every visible heading, label, legend,
// alert or control, and any other element with its own visible text that is not inside one already
// listed, descending into open shadow roots. Each item carries its state (checked, aria-checked,
// aria-selected, focused) and, for controls inside a group (fieldset, radiogroup, group, listbox,
// tablist), the group's label and ref, so equal labels in different questions can be told apart.
// Embedded frames are listed as items too, and a custom element whose contents the page cannot
// read (for example a closed shadow root) is flagged, so the model knows to use `ax` or a screenshot.
const SNAPSHOT = ({ prefix, inspection = false, filter = '' }) => {
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const all = [];
  const walk = (root) => { for (const e of root.querySelectorAll('*')) { all.push(e); if (e.shadowRoot) walk(e.shadowRoot); } };
  walk(document);
  for (const e of all) if (e.hasAttribute('data-sfc-ref')) e.removeAttribute('data-sfc-ref');
  let focus = document.activeElement;
  while (focus && focus.shadowRoot && focus.shadowRoot.activeElement) focus = focus.shadowRoot.activeElement;
  const interactive = 'a,button,input,label,select,textarea,iframe,[role],[onclick],[tabindex],[data-value],[contenteditable="true"]';
  const listed = 'h1,h2,h3,h4,label,legend,fieldset,p,[role=alert],[role=note],[role=heading],.err,' + interactive;
  const groups = 'fieldset,[role=radiogroup],[role=group],[role=listbox],[role=tablist],[role=menu]';
  const ownText = (e) => [...e.childNodes].some((c) => c.nodeType === 3 && c.textContent.trim());
  const clean = (s) => (s || '').trim().replace(/\s+/g, ' ');
  const safeText = (s) => {
    const text = clean(s);
    if (!inspection) return text;
    return text
      .replace(/\b(?:https?:\/\/|\/)[^\s<>"']*\?[^\s<>"']*/gi, '[URL parameters withheld]')
      .replace(/\b[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+/g, '[address withheld]')
      .replace(/\b(?:bearer\s+|(?:password|passwd|token|secret|cookie|authorization|session(?:_?id)?|api[_-]?key)\s*[:=]\s*)[^\s<>"']+/gi, '[sensitive value withheld]')
      .replace(/\b[A-Za-z0-9_-]{24,}\b/g, '[opaque value withheld]');
  };
  const receiptText = text => {
    // Public receipt IDs explicitly labelled as such are evidence, not authentication IDs.
    const match = clean(text).match(/^(instance|submission|record)[ _-]+(?:id|number)\s*:?\s+((?:uuid:)?[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})$/i);
    return match ? clean(text) : safeText(text);
  };
  const inListed = (e) => { for (let x = e.parentElement; x; x = x.parentElement) if (x.hasAttribute('data-sfc-ref')) return true; return false; };
  // A document can become a challenge after the host's first check. Detect it
  // again within the synchronous inspection read, including open shadow roots.
  if (inspection && all.some(e => e.matches('input[type=password],input[autocomplete*=password],input[autocomplete=one-time-code],input[autocomplete=username]'))) {
    return { credential_controls: true, items: [] };
  }
  let n = 0; const items = [];
  for (const e of all) {
    if (['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'HTML', 'HEAD', 'BODY'].includes(e.tagName)) continue;
    const opaque = e.tagName.includes('-') && !e.shadowRoot && e.childElementCount === 0;
    if (!(e.matches(listed) || opaque || (ownText(e) && !inListed(e)))) continue;
    if (!vis(e)) continue;
    const editable = e.matches('input,textarea,[contenteditable],select');
    const fullText = inspection ? receiptText(editable ? '' : e.innerText) : safeText(e.innerText || e.value);
    const labels = Array.from(e.labels || [], label => safeText(label.innerText));
    if (filter && ![fullText, ...labels, safeText(e.getAttribute('aria-label'))].join(' ').toLowerCase().includes(filter.toLowerCase()))
      continue;
    if (inspection && n === 250) break;
    const ref = prefix + String(++n); e.setAttribute('data-sfc-ref', ref);
    const item = { ref, tag: e.tagName.toLowerCase(), text: fullText.slice(0, 200) };
    if (labels.length) item.labels = labels;
    if (inspection && !e.matches('html,body') &&
        (e.control?.type === 'file' || e.querySelector('input[type=file]'))) item.file_control = true;
    for (const k of ['role', 'type', 'name', 'id', 'aria-label', 'aria-checked', 'aria-selected', 'aria-pressed',
      'aria-expanded', 'aria-disabled', 'title', 'data-value', 'placeholder', 'for'])
      if (e.getAttribute(k) != null && (!inspection || ['role', 'type', 'aria-label', 'aria-expanded', 'aria-selected', 'aria-checked', 'aria-disabled', 'placeholder', 'title'].includes(k))) {
        item[k] = safeText(e.getAttribute(k));
      }
    if (!inspection && 'value' in e && !['BUTTON', 'LI', 'IFRAME'].includes(e.tagName)) item.value = e.value;
    if ('checked' in e && (e.type === 'radio' || e.type === 'checkbox')) item.checked = e.checked;
    if (e.disabled) item.disabled = true;
    if (e === focus) item.focused = true;
    if (e.tagName === 'SELECT') item.options = [...e.options].slice(0, 100).map(option => inspection
      ? { text: safeText(option.label), selected: option.selected }
      : { value: option.value, text: option.text });
    if (e.tagName === 'IFRAME') {
      try { item.frame_origin = new URL(e.src, location.href).origin; } catch { item.frame_origin = 'unknown'; }
      if (e.srcdoc) item.frame_origin = 'srcdoc';
      if (e === focus) item.note = 'keyboard focus is inside this frame';
    }
    if (opaque) item.note = 'custom element whose contents the page cannot read; use ax or a screenshot';
    const g = e.parentElement && e.parentElement.closest(groups);
    if (g) {
      const by = g.getAttribute('aria-labelledby');
      const legend = g.querySelector(':scope > legend');
      const label = g.getAttribute('aria-label') || (by && document.getElementById(by) && document.getElementById(by).innerText)
        || (legend && legend.innerText);
      if (label) item.group = safeText(label).slice(0, 120);
      if (g.getAttribute('data-sfc-ref')) item.group_ref = g.getAttribute('data-sfc-ref');
    }
    if (!inspection && e.className && typeof e.className === 'string') item.class = e.className;
    items.push(item);
  }
  return { ...(inspection ? {} : { url: location.href }), title: safeText(document.title), items };
};

// State of one element after an action: the control it belongs to (the control a surrounding
// label names, or the nearest element with a selectable role), so clicking an option's text is
// checked against the option itself.
export const CONTROL_STATE = (e) => {
  let c = e;
  const lab = e.closest('label');
  const roled = e.closest('[role=radio],[role=option],[role=tab],[role=checkbox],[role=switch],[role=menuitemradio],[role=menuitemcheckbox]');
  if (lab && lab.control) c = lab.control;
  else if (roled) c = roled;
  let focus = document.activeElement;
  while (focus && focus.shadowRoot && focus.shadowRoot.activeElement) focus = focus.shadowRoot.activeElement;
  return { tag: c.tagName.toLowerCase(), type: c.type || null, role: c.getAttribute('role'),
    checked: ('checked' in c && (c.type === 'radio' || c.type === 'checkbox')) ? c.checked : null,
    aria_checked: c.getAttribute('aria-checked'), aria_selected: c.getAttribute('aria-selected'),
    focused: c === focus, connected: c.isConnected };
};
const SELECT_ONE = new Set(['radio', 'menuitemradio', 'option', 'tab']);
function selectionKind(s) {
  if (s.type === 'radio' || SELECT_ONE.has(s.role)) return 'select';
  if (s.type === 'checkbox' || s.role === 'checkbox' || s.role === 'switch' || s.role === 'menuitemcheckbox') return 'toggle';
  return null;
}
function selected(s) { return s.checked === true || s.aria_checked === 'true' || s.aria_selected === 'true'; }

export function selectionConfirmed(before, after) {
  const kind = before && selectionKind(before);
  if (!kind || !after || !after.connected) return null;
  return kind === 'select' ? selected(after) : selected(after) !== selected(before);
}

// Keyboard focus, followed into same-origin frames; frames from other origins are named, not read.
async function focusOf(p, allowed) {
  const DESCRIBE = () => {
    let f = document.activeElement;
    while (f && f.shadowRoot && f.shadowRoot.activeElement) f = f.shadowRoot.activeElement;
    if (!f || f === document.body) return null;
    const c = (s) => (s || '').trim().replace(/\s+/g, ' ').slice(0, 120);
    return { tag: f.tagName.toLowerCase(), role: f.getAttribute('role'), type: f.type || null,
      text: c(f.innerText || f.value || f.getAttribute('aria-label') || (f.labels && f.labels[0] && f.labels[0].innerText)),
      checked: ('checked' in f && (f.type === 'radio' || f.type === 'checkbox')) ? f.checked : null,
      aria_checked: f.getAttribute('aria-checked'), ref: f.getAttribute('data-sfc-ref'),
      frame_src: f.tagName === 'IFRAME' ? (f.srcdoc ? 'srcdoc' : f.src) : null };
  };
  let here = await p.mainFrame().evaluate(DESCRIBE).catch(() => null);
  for (const fr of framesOf(p)) {
    if (!here || here.tag !== 'iframe') break;
    if (!sameOrigin(fr.url(), allowed)) return { ...here, frame_src: undefined, note: 'focus is in a frame from ' + originOf(fr.url()) + '; use ax to read it' };
    const inner = await fr.evaluate(DESCRIBE).catch(() => null);
    if (inner) return { ...inner, frame: fr.url() === 'about:srcdoc' ? 'srcdoc' : originOf(fr.url()) };
  }
  if (here) delete here.frame_src;
  return here;
}

// Accessibility tree (what assistive technology reads) for the page and every embedded frame,
// including frames from other origins and closed shadow roots. Read-only. Node ids look like
// "x0:123" (frame number : backend node id) and can be focused with `focus --ax`.
const AX_ROLES = new Set(['radio', 'checkbox', 'button', 'link', 'textbox', 'searchbox', 'combobox', 'listbox',
  'option', 'tab', 'menuitem', 'menuitemradio', 'menuitemcheckbox', 'switch', 'slider', 'spinbutton', 'heading',
  'radiogroup', 'group', 'dialog', 'alert', 'alertdialog', 'status', 'StaticText', 'LabelText', 'Iframe']);
async function axFrames(p) {
  // Frames rendered in the page's own process come from its frame tree; frames Chrome runs in a
  // separate process (typically another origin) are attached one by one.
  const main = await p.context().newCDPSession(p);
  const tree = (await main.send('Page.getFrameTree')).frameTree;
  const out = [];
  const visit = (node) => { out.push({ frame: node.frame, session: main, params: { frameId: node.frame.id } });
    for (const c of node.childFrames || []) visit(c); };
  visit(tree);
  const known = new Set(out.map((x) => x.frame.id));
  for (const fr of framesOf(p)) {
    let session;
    try { session = await p.context().newCDPSession(fr); } catch { continue; }  // same-process frame
    try {
      const sub = (await session.send('Page.getFrameTree')).frameTree.frame;
      if (known.has(sub.id)) continue;
      known.add(sub.id);
      out.push({ frame: sub, session, params: {} });
    } catch { out.push({ frame: { url: fr.url() || 'unknown' }, error: 'frame_not_reachable' }); }
  }
  return out.map((x, index) => ({ ...x, index }));
}
async function axRead(p) {
  const frames = [];
  for (const fr of await axFrames(p)) {
    const entry = { frame: 'x' + fr.index, origin: fr.frame.url.startsWith('about:') ? fr.frame.url : originOf(fr.frame.url) };
    if (fr.error) { frames.push({ ...entry, error: fr.error }); continue; }
    const { nodes } = await fr.session.send('Accessibility.getFullAXTree', fr.params);
    const items = [];
    for (const nd of nodes) {
      if (nd.ignored) continue;
      const role = nd.role && nd.role.value;
      const name = ((nd.name && nd.name.value) || '').trim().replace(/\s+/g, ' ').slice(0, 160);
      if (!AX_ROLES.has(role) || (role === 'StaticText' && !name)) continue;
      const item = { ax: `x${fr.index}:${nd.backendDOMNodeId}`, role, name };
      for (const prop of nd.properties || []) {
        if (['checked', 'selected', 'focused', 'disabled', 'expanded', 'required', 'invalid', 'focusable'].includes(prop.name))
          item[prop.name] = prop.value && prop.value.value;
      }
      if (nd.value && nd.value.value !== undefined && nd.value.value !== '') item.value = String(nd.value.value).slice(0, 160);
      if (nd.backendDOMNodeId === undefined) delete item.ax;
      items.push(item);
    }
    frames.push({ ...entry, items });
  }
  return frames;
}

export async function snapshotPage(p, allowed, { inspection = false, allFrames = false, filter = '' } = {}) {
  const snap = await p.evaluate(SNAPSHOT, { prefix: '', inspection, filter });
  if (snap.credential_controls) return snap;
  // Controls in a same-origin child frame (for example a field plug-in) are part of the form
  // page and are listed under `frames` with refs like "f1.3". Frames from another origin are not
  // read through the page; they are listed under `frames_not_read` (use `ax` to read them).
  const frames = [], notRead = [];
  for (const [i, fr] of framesOf(p).entries()) {
    if (!allFrames && !sameOrigin(fr.url(), allowed)) continue;
    try {
      const sub = await fr.evaluate(SNAPSHOT, { prefix: `f${i + 1}.`, inspection });
      if (sub.credential_controls) return sub;
      frames.push({ frame: `f${i + 1}`, url: fr.url() === 'about:srcdoc' ? 'about:srcdoc' : sub.url, items: sub.items });
    } catch { notRead.push({ frame: `f${i + 1}`, origin: originOf(fr.url()), read_with: 'ax' }); }
  }
  // Embedded frames from another origin, named by the iframe element that holds them.
  for (const it of [...snap.items, ...frames.flatMap((f) => f.items)]) {
    if (!allFrames && it.tag === 'iframe' && it.frame_origin !== 'srcdoc' && it.frame_origin !== allowed.origin)
      notRead.push({ iframe_ref: it.ref, origin: it.frame_origin, title: it.title || null, read_with: 'ax' });
  }
  if (frames.length) snap.frames = frames;
  if (notRead.length) snap.frames_not_read = notRead;
  if (!inspection) snap.focus = await focusOf(p, allowed);
  return snap;
}

async function main() {
  const a = args(process.argv.slice(2));
  const cmd = a._[0];
  const session = a.session && path.resolve(a.session);
  if (!session || !fs.existsSync(session)) fail('session_folder_required');

  if (cmd === 'start') {
    // SFC_CHROME may name another Chrome or Chromium executable (for example a non-standard install).
    const exe = process.env.SFC_CHROME || (CHROME[process.platform] || []).find((p) => fs.existsSync(p));
    if (!exe || !fs.existsSync(exe)) fail('chrome_not_found', process.env.SFC_CHROME ? { hint: 'SFC_CHROME does not name an existing file' } : {});
    const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'sfc-browser-'));
    const flags = [`--user-data-dir=${profile}`, '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0',
      '--no-first-run', '--no-default-browser-check', '--disable-sync', '--password-store=basic',
      // --use-mock-keychain asks Chrome to use a mock keychain for this temporary profile instead of the
      // user's "Chrome Safe Storage" item. Tested on macOS: launches completed without a keychain prompt,
      // and Chrome's exit and the profile's removal were verified. Other platforms are not tested.
      '--use-mock-keychain', 'about:blank'];
    if (a.headless) flags.unshift('--headless=new');
    const child = spawn(exe, flags, { detached: true, stdio: 'ignore' });
    child.unref();
    const portFile = path.join(profile, 'DevToolsActivePort');
    for (let i = 0; i < 100 && !fs.existsSync(portFile); i++) await new Promise((r) => setTimeout(r, 100));
    if (!fs.existsSync(portFile)) fail('chrome_did_not_start');
    const port = Number(fs.readFileSync(portFile, 'utf8').split('\n')[0]);
    fs.writeFileSync(stateFile(session), JSON.stringify({ pid: child.pid, port, profile, isolated: true,
      started: new Date().toISOString() }, null, 1), { mode: 0o600 });
    process.stdout.write(JSON.stringify({ ok: true, isolated_profile: true, headless: !!a.headless }) + '\n');
    return;
  }
  if (cmd === 'stop') {
    const st = readState(session);
    const alive = () => { try { process.kill(st.pid, 0); return true; } catch { return false; } };
    try { process.kill(st.pid); } catch { /* already gone */ }
    for (let i = 0; i < 50 && alive(); i++) await new Promise((r) => setTimeout(r, 100));
    if (alive()) { try { process.kill(st.pid, 'SIGKILL'); } catch { /* gone */ } await new Promise((r) => setTimeout(r, 300)); }
    const exited = !alive();
    // Only ever remove the tool's own temporary profile (a sfc-browser-* folder in the temp directory).
    let removed = false;
    if (st.profile && path.basename(st.profile).startsWith('sfc-browser-')
        && path.resolve(path.dirname(st.profile)) === path.resolve(os.tmpdir())) {
      fs.rmSync(st.profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
      removed = !fs.existsSync(st.profile);
    }
    fs.rmSync(stateFile(session), { force: true });
    process.stdout.write(JSON.stringify({ ok: exited && removed, stopped: exited, process_exited: exited,
      profile_removed: removed }) + '\n');
    return;
  }

  const { browser, p } = await page(session);
  try {
    if (cmd === 'goto') {
      const url = allowedUrl(session);
      const resp = await p.goto(url, { waitUntil: 'networkidle', timeout: 30000 });
      process.stdout.write(JSON.stringify({ ok: true, url: p.url(), status: resp && resp.status() }) + '\n');
    } else if (cmd === 'snapshot') {
      const allowed = new URL(allowedUrl(session));
      const here = new URL(p.url());
      if (here.origin !== allowed.origin) fail('page_outside_authorized_origin');
      const snap = await snapshotPage(p, allowed);
      if (a.out) fs.writeFileSync(inside(session, a.out), JSON.stringify(snap, null, 1));
      process.stdout.write(JSON.stringify({ ok: true, ...snap, saved: a.out || null }) + '\n');
    } else if (cmd === 'ax') {
      const allowed = new URL(allowedUrl(session));
      if (new URL(p.url()).origin !== allowed.origin) fail('page_outside_authorized_origin');
      const ax = { url: p.url(), frames: await axRead(p) };
      if (a.out) fs.writeFileSync(inside(session, a.out), JSON.stringify(ax, null, 1));
      process.stdout.write(JSON.stringify({ ok: true, ...ax, saved: a.out || null }) + '\n');
    } else if (cmd === 'focus') {
      // Move keyboard focus to one accessibility-tree node (from `ax`), for example a control drawn
      // where the page's own DOM cannot reach it. Then use `press` (Space, Enter, arrows) and read
      // the result with `ax` or a screenshot.
      const allowed = new URL(allowedUrl(session));
      if (new URL(p.url()).origin !== allowed.origin) fail('page_outside_authorized_origin');
      const m = /^x(\d+):(\d+)$/.exec(String(a.ax || ''));
      if (!m) fail('ax_id_required', { hint: 'use an ax id such as x1:42 from the ax command' });
      const fr = (await axFrames(p)).find((x) => x.index === Number(m[1]));
      if (!fr || fr.error) fail('element_not_found', { hint: 'run ax again; ids change when the page changes' });
      try { await fr.session.send('DOM.focus', { backendNodeId: Number(m[2]) }); }
      catch { fail('element_not_focusable', { hint: 'run ax again, or use the keyboard and a screenshot' }); }
      process.stdout.write(JSON.stringify({ ok: true, action: 'focus', focus: await focusOf(p, allowed) }) + '\n');
    } else if (cmd === 'click' || cmd === 'fill' || cmd === 'choose') {
      const allowed = new URL(allowedUrl(session));
      const scopes = [p.mainFrame(), ...framesOf(p).filter((fr) => sameOrigin(fr.url(), allowed))];
      const clean = (s) => String(s).replace(/[^0-9a-z.]/gi, '');
      const within = a.within ? clean(a.within) : null;
      const base = (fr) => (within ? fr.locator(`[data-sfc-ref="${within}"]`) : fr);
      let make;
      if (a.ref) make = (fr) => fr.locator(`[data-sfc-ref="${clean(a.ref)}"]`);
      else if (a.role && cmd === 'click') make = (fr) => base(fr).getByRole(String(a.role), a.name ? { name: String(a.name), exact: true } : {});
      else if (a.text && cmd === 'click') make = (fr) => base(fr).getByText(String(a.text), { exact: true });
      else fail('ref_or_text_required', { hint: 'click takes --ref, --text or --role [--name]; fill and choose take --ref' });
      // The target is looked for in the page and its same-origin frames (and open shadow roots); it
      // must match exactly one element across all of them. Nothing is clicked on a guess.
      let loc = null, count = 0;
      for (const fr of scopes) {
        const l = make(fr); const c = await l.count().catch(() => 0);
        if (c) { count += c; loc = l; }
      }
      if (count === 0) fail('element_not_found', { hint: 'take a new snapshot (refs change when the page changes); try ax or a screenshot' });
      if (count > 1) fail('element_ambiguous', { matches: count, hint: 'use a ref from the snapshot, or --within the question\'s group_ref' });
      const before = await loc.evaluate(CONTROL_STATE).catch(() => null);
      if (cmd === 'click') await loc.click({ timeout: 10000 });
      else if (cmd === 'fill') await loc.fill(String(a.value ?? ''), { timeout: 10000 });
      else await loc.selectOption(String(a.value), { timeout: 10000 });
      await p.waitForLoadState('networkidle').catch(() => {});
      const after = await loc.evaluate(CONTROL_STATE).catch(() => null);
      const out = { ok: true, action: cmd, state: after, focus: await focusOf(p, allowed) };
      const confirmed = cmd === 'click' ? selectionConfirmed(before, after) : null;
      if (confirmed !== null) {
        out.selection_confirmed = confirmed;
        if (!confirmed) fail('selection_not_confirmed', { state: after, hint: 'the control did not report the selection; inspect again before recording any answer' });
      }
      process.stdout.write(JSON.stringify(out) + '\n');
    } else if (cmd === 'press') {
      const allowed = new URL(allowedUrl(session));
      await p.keyboard.press(String(a.key));
      process.stdout.write(JSON.stringify({ ok: true, action: 'press', focus: await focusOf(p, allowed) }) + '\n');
    } else if (cmd === 'screenshot') {
      if (!a.out) fail('out_required');
      await p.screenshot({ path: inside(session, a.out), fullPage: true });
      process.stdout.write(JSON.stringify({ ok: true, saved: a.out }) + '\n');
    } else fail('unknown_command');
  } finally {
    await browser.close().catch(() => {});
  }
}

if (process.argv[1] && fs.existsSync(process.argv[1]) &&
    import.meta.url === pathToFileURL(fs.realpathSync(process.argv[1])).href) {
  main().catch((e) => fail('tool_error', { type: e && e.name, code: (e && e.code) || null }));
}
