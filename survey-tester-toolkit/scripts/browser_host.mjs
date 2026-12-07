#!/usr/bin/env node
// Disposable desktop browser and signed loopback control. See references/browser-host.md.
import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import fs from 'node:fs';
import { spawnSync } from 'node:child_process';
import http from 'node:http';
import { createRequire } from 'node:module';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

import { snapshotPage } from './browser_tool.mjs';

const STATE = '.sfc-browser-host';
const FILE = 'sfc-browser-fixture.json';
const HTTPS_CONFIG = 'sfc-browser-site.json';
const PATH_ID = /^[a-zA-Z0-9_.-]{1,64}$/;
const FIELD = /^(?:f[1-9][0-9]{0,6}\.)?[1-9][0-9]{0,6}$/;
const ACTIONS = {
  status: [], stop: [], pause: [], resume: [], tabs: [], 'select-tab': ['value'],
  goto: [], navigate: ['value'], back: [], reload: [], snapshot: [], find: ['value'], observe: ['ref'],
  focus: ['ref'], press: ['ref', 'value'], click: ['ref'], follow: ['ref'],
  fill: ['ref', 'value'], choose: ['ref', 'value'],
  upload: ['ref', 'file'], download: ['ref', 'file'], 'save-download': ['file'], screenshot: ['file'],
};

class Refusal extends Error {
  constructor(code, detail = {}) { super(code); this.detail = detail; }
}
function check(ok, code) {
  if (!ok) throw new Refusal(code);
}
function diagnostic(error, fallback) {
  return { ok: false, error: error instanceof Refusal ? error.message : fallback, ...(error instanceof Refusal ? error.detail : {}) };
}
function browserUrl(value, fixture = false) {
  let url;
  try { url = new URL(value); } catch { throw new Refusal('browser_url_required'); }
  check(url.protocol === 'https:' || (url.protocol === 'http:' && url.hostname === '127.0.0.1' && url.port),
        'https_or_loopback_url_required');
  check(!url.username && !url.password, 'url_credentials_not_supported');
  check(!fixture || url.protocol === 'http:', 'fixture_loopback_url_required');
  return url;
}
function displayLocation(value) {
  const url = new URL(value);
  // Omit query strings and fragments. Paths used for auth callbacks, resets, and opaque
  // tokens are not useful navigation evidence and may contain single-use secrets.
  const path = url.pathname;
  const safePath = /^\/[A-Za-z0-9._~/-]*$/.test(path) &&
    !/(?:^|\/)(?:auth|oauth2?|saml|callback|reset|password|login|sign-in|session|token|ticket|sso|mfa|verify)(?:\/|$)/i.test(path) &&
    !/(?:^|\/)[A-Za-z0-9_-]{32,}(?:\/|$)/.test(path);
  const web = url.protocol === 'https:' || url.protocol === 'http:';
  return { origin: url.origin, ...(web && safePath ? { path } : {}) };
}
function existing(pathname) {
  try { return fs.lstatSync(pathname); } catch (error) {
    if (error.code !== 'ENOENT') throw error;
    return null;
  }
}
// Only the optional desktop host handles browser secrets on disk. A Windows private project may also
// grant access to SYSTEM and local administrators. windows_privacy_check.ps1 gives one of three results.
export function windowsPrivacy(paths, protectNewState = false) {
  let result;
  try {
    const script = fs.readFileSync(new URL('./windows_privacy_check.ps1', import.meta.url), 'utf8');
    const powershell = path.join(process.env.SystemRoot, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
    const env = { ...process.env, SFC_PRIVATE_PATHS: JSON.stringify(paths), SFC_PROTECT_NEW_STATE: protectNewState ? '1' : '0' };
    // A module path set by another PowerShell edition stops Windows PowerShell loading Get-Acl.
    for (const name of Object.keys(env)) if (name.toUpperCase() === 'PSMODULEPATH') delete env[name];
    result = spawnSync(powershell, ['-NoProfile', '-NonInteractive', '-Command', script],
      { env, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 20000 });
  } catch { return { result: 'unchecked', reason: 'check_could_not_run' }; }
  // Private is only ever the script's own last line after a normal end.
  const line = (result.stdout ?? '').trim().split(/\r?\n/).at(-1);
  const found = result.status === 0 && /^SFC-PRIVACY (private|unchecked|open) ?([a-z_]*)$/.exec(line.trim());
  return found ? { result: found[1], ...(found[2] ? { reason: found[2] } : {}) }
    : { result: 'unchecked', reason: 'check_could_not_run' };
}
const PRIVACY = 'sfc-browser-privacy.json';
// An answer given before the window opens waits this long for it. After that it belongs to that window only.
const WAITING_MS = 60 * 60 * 1000;
const WHAT_FOR = 'The check makes sure that nobody else who uses this computer can open the folder where the test ' +
  'browser keeps your sign-in while the test runs.';
const TELL_UNCHECKED = 'The project folder could not be checked, for example because of a policy on this computer. ' +
  WHAT_FOR + ' Testing continues, and the report will say that the folder was not checked.';
const TELL_OPEN = 'The project folder is open to other accounts on this computer, so someone using one of them could ' +
  'copy your sign-in or steer the test browser while it runs.';
const CHOICES = [
  { choice: 'continue', label: 'Continue in this folder',
    description: 'You accept that other accounts can open the folder. The assistant opens the test browser here and the report says so.' },
  { choice: 'move_project', label: 'Move the project to a private folder',
    description: 'You choose a folder that only your account can open. The assistant copies the project there and checks it again.' },
  { choice: 'other_route', label: 'Use another route',
    description: 'The assistant leaves this browser closed. You choose another way of entering the cases.' },
];
function privacyRecord(project) {
  try {
    const value = JSON.parse(fs.readFileSync(path.join(project, PRIVACY), 'utf8').replace(/^﻿/, ''));
    if (Array.isArray(value.checks)) return value;
  } catch { /* none yet, or unreadable: start a new record */ }
  return { format: 'sfc-browser-privacy/1', checks: [] };
}
function savePrivacy(project, record) {
  const target = path.join(project, PRIVACY);
  const temporary = target + '.tmp-' + process.pid;
  fs.writeFileSync(temporary, JSON.stringify(record, null, 1) + '\n', { mode: 0o600 });
  fs.renameSync(temporary, target);
}
function recent(stamp) {
  const age = Date.now() - Date.parse(stamp);
  return age >= 0 && age < WAITING_MS;
}
// A browser session is one opening of the packaged window, named by a one-way mark of its secret key.
function sessionId(token) {
  return createHash('sha256').update('session:' + token).digest('hex').slice(0, 16);
}
function openSession(project) {
  try {
    return sessionId(JSON.parse(fs.readFileSync(path.join(project, STATE, 'connection.json'), 'utf8').replace(/^\uFEFF/, '')).token);
  } catch { return undefined; }
}
// Before a window opens, only an entry marked as waiting counts. One without the mark, as earlier builds wrote, is history.
function holds(entry, session) {
  return Boolean(entry) && (session ? entry.session === session : entry.pending === true && recent(entry.at));
}
function owner(session) { return session ? { session } : { pending: true }; }
// Ask or tell once in a browser session. The record names no account and no path.
function checkFolder(project, stage, paths, { protectNewState = false } = {}) {
  const found = windowsPrivacy(paths, protectNewState);
  const record = privacyRecord(project);
  const session = openSession(project);
  const now = new Date().toISOString();
  // A record made again after damage still says which window is open.
  if (session && record.browser_session === undefined) Object.assign(record, { browser_open: true, browser_session: session });
  const last = record.checks.at(-1);
  if (!last || last.stage !== stage || last.result !== found.result || last.reason !== found.reason)
    record.checks.push({ at: now, stage, ...found });
  let notice;
  if (found.result === 'unchecked' && !holds(record.told, session)) {
    record.told = { at: now, ...owner(session) };
    notice = { result: 'could_not_be_checked', reason: found.reason, tell_tester: TELL_UNCHECKED };
  }
  savePrivacy(project, record);
  if (found.result !== 'open') return notice;
  // A link can be pointed elsewhere after the check, so it stays refused.
  if (found.reason === 'link')
    throw new Refusal('project_path_is_a_link', { tell_tester: 'The project folder is a link to another place, ' +
      'which can change after it is checked. Use the real folder, move the project, or use another route.' });
  const agreed = (record.choices ?? []).filter(item => holds(item, session)).at(-1);
  if (agreed?.choice === 'continue' && agreed.reason === found.reason) return undefined;
  throw new Refusal('folder_open_to_other_accounts', { folder_check: { result: 'open_to_other_accounts', reason: found.reason },
    tell_tester: TELL_OPEN, choices: CHOICES,
    next: 'Ask the tester. Record their answer with folder-choice PROJECT CHOICE, then repeat the command if they chose to continue.' });
}
function folderChoice(project, choice) {
  check(CHOICES.some(item => item.choice === choice), 'unknown_folder_choice');
  const record = privacyRecord(project);
  const last = record.checks.at(-1);
  check(last?.result === 'open' && last.reason !== 'link', 'no_folder_choice_pending');
  const session = openSession(project);
  (record.choices ??= []).push({ at: new Date().toISOString(), choice, reason: last.reason, ...owner(session) });
  savePrivacy(project, record);
  return { ok: true, choice };
}
function privacySession(project, active, token) {
  if (process.platform !== 'win32') return;
  const record = privacyRecord(project);
  record.browser_open = active;
  if (active) {
    // The answers waiting for this window now belong to it, and end with it.
    record.browser_session = sessionId(token);
    for (const entry of [...(record.choices ?? []), record.told])
      if (holds(entry)) {
        entry.session = record.browser_session;
        delete entry.pending;
      }
  }
  savePrivacy(project, record);
}
function configuredFile(project, filename, source) {
  check(typeof filename === 'string' && !path.isAbsolute(filename), 'project_relative_path_required');
  const absolute = path.resolve(project, filename);
  const parent = fs.realpathSync(path.dirname(absolute));
  const canonical = path.join(parent, path.basename(absolute));
  check(canonical.startsWith(project + path.sep) && !canonical.startsWith(path.join(project, STATE) + path.sep) &&
        ![FILE, HTTPS_CONFIG, PRIVACY].some(name => canonical === path.join(project, name)), 'path_outside_approved_project');
  const stat = existing(canonical);
  check(source ? stat?.isFile() : !stat, source ? 'approved_upload_not_regular' : 'file_destination_unavailable');
  return canonical;
}
function readConfig(project) {
  const site = existing(path.join(project, HTTPS_CONFIG));
  check(!site || !existing(path.join(project, FILE)), 'choose_one_browser_configuration');
  const filename = path.join(project, site ? HTTPS_CONFIG : FILE);
  check(existing(filename)?.isFile(), 'browser_configuration_required');
  const config = JSON.parse(fs.readFileSync(filename, 'utf8').replace(/^\uFEFF/, ''));
  const target = browserUrl(config.url, !site);
  check(!site || target.protocol === 'https:', 'https_url_required');
  check(['handoff', 'link'].includes(config.mode), 'invalid_browser_mode');
  const port = config.port ?? 0;
  const lifetime = config.lifetime_seconds ?? 3600;
  check(Number.isInteger(port) && (port === 0 || port >= 1024 && port <= 65535), 'invalid_bridge_port');
  check(Number.isInteger(lifetime) && lifetime >= 3 && lifetime <= 86400, 'invalid_bridge_lifetime');
  const fileMap = (entries, source) => new Map(Object.entries(entries ?? {}).map(([alias, filename]) => {
    check(PATH_ID.test(alias), 'invalid_file_alias');
    return [alias, configuredFile(project, filename, source)];
  }));
  const fixtureOrigins = site ? [] : (config.fixture_origins ?? [])
    .map(value => browserUrl(value, true).origin);
  return { target, port, lifetime, fixture: !site, fixtureOrigins, handoff: config.mode === 'handoff',
    uploads: fileMap(config.uploads, true), outputs: fileMap(config.outputs, false) };
}
function checkCommand(msg) {
  check(msg && typeof msg === 'object' && Object.hasOwn(ACTIONS, msg.command), 'unsupported_command');
  const fields = ACTIONS[msg.command];
  check(Object.keys(msg).length === fields.length + 1 && fields.every(field =>
    Object.hasOwn(msg, field) && typeof msg[field] === 'string' && msg[field].length <= 2000), 'invalid_arguments');
  check(!fields.includes('ref') || FIELD.test(msg.ref), 'invalid_control_reference');
}
async function readBody(request) {
  check(request.headers['content-type'] === 'application/json', 'invalid_content_type');
  const len = Number(request.headers['content-length']);
  check(Number.isInteger(len) && len > 0 && len <= 8192, 'invalid_message_size');
  const chunks = [];
  for await (const chunk of request) {
    chunks.push(chunk);
  }
  return Buffer.concat(chunks).toString('utf8');
}
function signature(secret, purpose, nonce, payload) {
  return createHmac('sha256', secret).update(purpose + ':' + nonce + ':' + payload).digest('hex');
}
function matches(actual, expected) {
  return typeof actual === 'string' && /^[a-f0-9]{64}$/.test(actual) &&
    timingSafeEqual(Buffer.from(actual), Buffer.from(expected));
}
function send(response, result, status = 200, secret = null, nonce = null) {
  const payload = JSON.stringify(result);
  const proof = secret ? { 'X-SFC-Proof': signature(secret, 'response', nonce, payload) } : {};
  response.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff', Connection: 'close', ...proof });
  response.end(payload);
}

export async function startHost(projectPath, { headless = false, automatedFixtureTest = false, offlineTLS = null } = {}) {
  const project = fs.realpathSync(projectPath);
  const config = readConfig(project);
  check(!offlineTLS || (automatedFixtureTest && config.target.hostname.endsWith('.test') &&
    /^[a-zA-Z0-9+/]{43}=$/.test(offlineTLS)), 'invalid_offline_certificate');
  check(!config.handoff || !headless || automatedFixtureTest, 'visible_host_required_for_handoff');
  // Before the folder check, so that an answer given now is never taken for an earlier window's.
  check(process.platform !== 'win32' || !existing(path.join(project, STATE)), 'active_or_stale_host_directory');
  let folderNotice = process.platform === 'win32' ? checkFolder(project, 'start', [project]) : undefined;
  const runtime = process.env.SFC_PLAYWRIGHT_DIR;
  check(runtime && path.isAbsolute(runtime), 'configured_playwright_runtime_required');
  check(!process.env.DEBUG && !process.env.PWDEBUG && !process.env.NODE_DEBUG,
    'disable_browser_debug_capture');
  const { chromium } = createRequire(path.join(runtime, 'resolve.js'))('playwright-core');
  const state = path.join(project, STATE);
  const profile = path.join(state, 'chrome');
  const downloads = path.join(state, 'downloads');
  const connection = path.join(state, 'connection.json');
  try { fs.mkdirSync(state, { mode: 0o700 }); } catch (error) {
    if (error.code === 'EEXIST') throw new Refusal('active_or_stale_host_directory');
    throw error;
  }

  let context, bridgePort, timer, inflight = false, closing, generation = 0;
  let phase = config.handoff ? 'awaiting_handoff' : 'link_open';
  let completed;
  const finished = new Promise(resolve => { completed = resolve; });
  const token = randomBytes(32).toString('hex');
  const usedNonces = new Set();
  const stopOnSignal = () => { void close(); };
  const server = http.createServer({ requestTimeout: 8000, headersTimeout: 5000, maxHeaderSize: 8192 },
    async (request, response) => {
      const nonce = request.headers['x-sfc-nonce'];
      const proof = request.headers['x-sfc-proof'];
      if (request.headers.host !== '127.0.0.1:' + bridgePort || request.headers.origin !== undefined ||
          request.headers['sec-fetch-site'] !== undefined || request.method !== 'POST' ||
          request.url !== '/act' || !/^[a-f0-9]{32}$/.test(nonce ?? '') || !/^[a-f0-9]{64}$/.test(proof ?? '')) {
        send(response, { ok: false, error: 'local_request_not_authorized' }, 403);
        return;
      }
      if (inflight || closing) {
        send(response, { ok: false, error: 'host_busy_or_closing' }, 409);
        return;
      }
      inflight = true;
      let authenticated = false;
      try {
        const payload = await readBody(request);
        if (usedNonces.has(nonce) || !matches(proof, signature(token, 'request', nonce, payload))) {
          send(response, { ok: false, error: 'local_request_not_authorized' }, 403);
          return;
        }
        authenticated = true;
        check(usedNonces.size < 8192, 'local_command_limit_reached');
        usedNonces.add(nonce);
        let msg;
        try { msg = JSON.parse(payload); } catch { throw new Refusal('invalid_json'); }
        checkCommand(msg);
        send(response, await action(msg), 200, token, nonce);
      } catch (error) {
        send(response, diagnostic(error, 'browser_operation_failed'), 400, authenticated ? token : null, nonce);
      } finally {
        inflight = false;
      }
    });

  async function close() {
    if (!closing) {
      closing = (async () => {
        clearTimeout(timer);
        process.off('SIGTERM', stopOnSignal);
        process.off('SIGINT', stopOnSignal);
        server.close();
        // Keep the private directory if closing Chrome cannot be confirmed.
        let browserClosed = !context;
        try {
          if (context) {
            await context.close();
            browserClosed = !context.browser()?.isConnected();
          }
        } catch {
          browserClosed = false;
        }
        if (browserClosed) {
          try { fs.rmSync(state, { recursive: true, maxRetries: 3, retryDelay: 100 }); } catch { /* report below */ }
        }
        const cleanup = { ok: browserClosed && !existing(state), browser_closed: browserClosed,
          private_state_removed: !existing(state) };
        try { privacySession(project, false); } catch { /* the record is advisory; closing is not */ }
        completed(cleanup);
        return cleanup;
      })();
    }
    return closing;
  }

  const credentialSelector = 'input[type=password],input[autocomplete*=password i],input[autocomplete=one-time-code i],input[autocomplete=username i]';
  const tabs = new Map();
  const pendingDownloads = new Set();
  let page, nextTab = 1;
  let handback = false, inspected = false, snapshotGeneration = -1;

  function watch(tab) {
    tabs.set(tab, String(nextTab++));
    page = tab;
    generation++;
    const changed = () => { if (tab === page) generation++; };
    for (const event of ['frameattached', 'framenavigated', 'framedetached']) tab.on(event, changed);
    tab.on('download', download => {
      if (phase === 'awaiting_handoff') void download.cancel().catch(() => {});
      else pendingDownloads.add(download);
    });
    tab.once('close', () => {
      tabs.delete(tab);
      if (page === tab) page = [...tabs.keys()].at(-1);
      generation++;
    });
  }

  function pause() {
    phase = 'awaiting_handoff';
    handback = false;
    inspected = false;
    for (const download of pendingDownloads) void download.delete().catch(() => {});
    pendingDownloads.clear();
    snapshotGeneration = -1;
  }

  async function checkPage() {
    const active = page;
    check(active && !active.isClosed(), 'browser_tab_closed');
    const revision = generation;
    for (const frame of active.frames()) {
      // Identify sign-in controls from markup. Never read their values.
      const credential = await frame.evaluate(selector => {
        const visible = element => element.getClientRects().length &&
          getComputedStyle(element).visibility !== 'hidden';
        const inspect = root => {
          if ([...root.querySelectorAll(selector)].some(visible)) return true;
          const login = /sign[ -]?in|log[ -]?in|authenticat|verify your identity/i.test(document.title);
          if (login && [...root.querySelectorAll('input[type=email],input[name=username],input[name=email]')].some(visible))
            return true;
          return [...root.querySelectorAll('*')].some(element => element.shadowRoot && inspect(element.shadowRoot));
        };
        return inspect(document);
      }, credentialSelector).catch(() => null);
      check(credential !== null && page === active && generation === revision, 'page_changed_inspect_again');
      if (credential) {
        pause();
        throw new Refusal('sign_in_required_user_control');
      }
    }
    return active;
  }

  function projectFile(aliases, name, source) {
    const alias = aliases.get(name);
    return configuredFile(project, alias ? path.relative(project, alias) : name, source);
  }

  async function saveDownload(download, destination) {
    check(download, 'no_download_to_save');
    const temporary = await download.path();
    check(temporary, 'download_outcome_unconfirmed_inspect_before_retry');
    const fd = fs.openSync(destination, 'wx', 0o600);
    const digest = createHash('sha256');
    try {
      for await (const chunk of fs.createReadStream(temporary)) {
        digest.update(chunk);
        fs.writeFileSync(fd, chunk);
      }
      fs.fsyncSync(fd);
    } catch (error) {
      fs.unlinkSync(destination);
      throw error;
    } finally {
      fs.closeSync(fd);
    }
    pendingDownloads.delete(download);
    return { ok: true, file: path.relative(project, destination).split(path.sep).join('/'), sha256: digest.digest('hex') };
  }

  async function interact(operation) {
    try { return await operation(); } catch {
      throw new Refusal('action_outcome_unconfirmed_inspect_before_retry');
    }
  }

  async function action({ command, ref, value, file }) {
    if (command === 'status') return { ok: true, phase, user_handback_received: handback, inspected };
    if (command === 'stop') return close();
    if (command === 'pause') {
      pause();
      return { ok: true, phase };
    }
    if (command === 'resume') {
      check(phase === 'awaiting_handoff', 'handoff_not_pending');
      await checkPage();
      handback = true;
      phase = 'post_handoff';
      return { ok: true, phase };
    }
    check(phase !== 'awaiting_handoff', 'no_handback_received');
    if (command === 'tabs') {
      return { ok: true, tabs: [...tabs].map(([tab, id]) => ({
        id, active: tab === page, origin: new URL(tab.url()).origin,
      })) };
    }
    if (command === 'select-tab') {
      const selected = [...tabs].find(([, id]) => id === value)?.[0];
      check(selected, 'browser_tab_not_found');
      page = selected;
      generation++;
      await page.bringToFront();
      await checkPage();
      return { ok: true };
    }
    const active = await checkPage();
    const timeout = 6500;
    if (['goto', 'navigate', 'back', 'reload'].includes(command)) {
      generation++;
      const options = { timeout, waitUntil: 'domcontentloaded' };
      if (command === 'back') await interact(() => active.goBack(options));
      else if (command === 'reload') await interact(() => active.reload(options));
      else {
        const target = command === 'navigate' ? browserUrl(value) : config.target;
        await interact(() => active.goto(target.href, options));
      }
      await checkPage();
      return { ok: true };
    }
    if (command === 'snapshot' || command === 'find') {
      const revision = generation;
      const snapshot = await snapshotPage(active, new URL(active.url()), {
        inspection: true, allFrames: true, filter: command === 'find' ? value : '',
      });
      if (snapshot.credential_controls) {
        pause();
        throw new Refusal('sign_in_required_user_control');
      }
      await checkPage();
      check(revision === generation, 'page_changed_during_capture');
      snapshotGeneration = revision;
      inspected = true;
      return { ok: true, location: displayLocation(active.url()), ...snapshot };
    }
    if (command === 'screenshot') {
      const destination = projectFile(config.outputs, file, false);
      const revision = generation;
      const mask = active.frames().map(frame => frame.locator(credentialSelector + ',input[type=email]'));
      const image = await active.screenshot({ timeout, mask });
      await checkPage();
      check(revision === generation, 'page_changed_during_capture');
      fs.writeFileSync(destination, image, { mode: 0o600, flag: 'wx' });
      return { ok: true, file: path.relative(project, destination) };
    }
    if (command === 'save-download') {
      check(pendingDownloads.size === 1, 'exactly_one_unsaved_download_required');
      return saveDownload([...pendingDownloads][0], projectFile(config.outputs, file, false));
    }

    check(snapshotGeneration === generation, 'refresh_control_snapshot');
    const candidates = await Promise.all(active.frames().map(async frame => {
      const locator = frame.locator('[data-sfc-ref="' + ref + '"]');
      return { locator, count: await locator.count() };
    }));
    check(candidates.reduce((total, candidate) => total + candidate.count, 0) === 1, 'refresh_control_snapshot');
    const { locator } = candidates.find(candidate => candidate.count);
    check(await locator.isVisible(), 'refresh_control_snapshot');
    await checkPage();
    check(active === page && snapshotGeneration === generation, 'refresh_control_snapshot');
    if (command === 'observe') {
      const state = await locator.evaluate(element => {
        const attributes = ['type', 'name', 'id', 'autocomplete', 'aria-label', 'placeholder'];
        const identification = attributes.map(key => element.getAttribute(key) || '').join(' ');
        if (/password|passcode|credential|session|secret|token|auth|csrf|username|email|one-time/i.test(identification))
          return null;
        if (element.matches('input[type=checkbox],input[type=radio]')) return { checked: element.checked };
        if (element.matches('select'))
          return { selected: [...element.selectedOptions].map(option => option.label) };
        if (element.matches('input:not([type]),input[type=text],input[type=number],input[type=range],input[type=date],input[type=time],textarea,[contenteditable=true]'))
          return { value: String(element.value ?? element.innerText).slice(0, 500) };
        return null;
      });
      await checkPage();
      check(active === page && snapshotGeneration === generation && state, 'answer_observation_unavailable');
      return { ok: true, ...state };
    }
    if (command === 'focus') await interact(() => locator.focus({ timeout }));
    if (command === 'fill') await interact(() => locator.fill(value, { timeout }));
    if (command === 'choose') await interact(() => locator.selectOption({ label: value }, { timeout }));
    if (command === 'press') await interact(() => locator.press(value, { timeout }));
    if (command === 'click' || command === 'follow') await interact(() => locator.click({ timeout }));
    if (command === 'upload') {
      const source = projectFile(config.uploads, file, true);
      // A visible labelled control or panel can own a hidden native input.
      const native = await locator.evaluateHandle(element => {
        if (element.matches('input[type=file]')) return element;
        if (element.control?.type === 'file') return element.control;
        const inputs = element.querySelectorAll('input[type=file]:not(:disabled)');
        if (inputs.length === 1) return inputs[0];
        return inputs.length ? 'ambiguous' : null;
      });
      try {
        const input = native.asElement();
        if (input) return { ok: true, selected: await interact(async () => {
          await input.setInputFiles(source, { timeout });
          return input.evaluate(element => Array.from(element.files, file => file.name));
        }) };
        check(await native.jsonValue() !== 'ambiguous', 'multiple_file_inputs_choose_specific_control');
      } finally {
        await native.dispose();
      }
      const [chooser] = await interact(() => Promise.all([
        active.waitForEvent('filechooser', { timeout }), locator.click({ timeout }),
      ]));
      await interact(() => chooser.setFiles(source, { timeout }));
      return { ok: true, selected: [path.basename(source)] };
    }
    if (command === 'download') {
      const destination = projectFile(config.outputs, file, false);
      const [download] = await interact(() => Promise.all([
        active.waitForEvent('download', { timeout }), locator.click({ timeout }),
      ]));
      return saveDownload(download, destination);
    }
    try {
      await checkPage();
    } catch (error) {
      // A dispatched action stays dispatched when an iframe or tab is still loading.
      if (error.message === 'page_changed_inspect_again') return { ok: true, inspect_again: true };
      throw error;
    }
    return { ok: true };
  }
  try {
    if (process.platform === 'win32')
      folderNotice = checkFolder(project, 'state_folder', [state], { protectNewState: true }) ?? folderNotice;
    await new Promise((resolve, reject) => {
      server.once('error', reject);
      server.listen(config.port, '127.0.0.1', resolve);
    }).catch(error => {
      if (error.code === 'EADDRINUSE') throw new Refusal('bridge_port_in_use');
      throw error;
    });
    bridgePort = server.address().port;
    // Use the installed stable channel. Playwright talks to this specific profile through a pipe.
    const env = { ...process.env };
    delete env.DEBUG;
    delete env.PWDEBUG;
    delete env.NODE_DEBUG;
    fs.mkdirSync(path.join(profile, 'Default'), { recursive: true, mode: 0o700 });
    fs.writeFileSync(path.join(profile, 'Default', 'Preferences'),
      JSON.stringify({ credentials_enable_service: false, profile: { password_manager_enabled: false } }),
      { mode: 0o600 });
    const chromeArgs = ['--use-mock-keychain', '--password-store=basic', '--disable-sync',
      '--disable-background-networking'];
    // Only fixture launches use the deny-only loopback proxy. HTTPS browsing uses normal Chromium.
    if (config.fixture || offlineTLS) {
      chromeArgs.push('--disable-quic', '--force-webrtc-ip-handling-policy=disable_non_proxied_udp');
      server.on('connect', (_, socket) => socket.destroy());
      chromeArgs.push('--proxy-server=http://127.0.0.1:' + bridgePort,
        '--proxy-bypass-list=<-loopback>;' + [offlineTLS ? config.target.hostname : config.target.origin, ...config.fixtureOrigins].join(';'));
      const mapping = offlineTLS ? 'MAP ' + config.target.hostname + ' 127.0.0.1, ' : '';
      chromeArgs.push('--host-resolver-rules=' + mapping + 'MAP * ~NOTFOUND, EXCLUDE 127.0.0.1');
      if (offlineTLS) chromeArgs.push('--ignore-certificate-errors-spki-list=' + offlineTLS);
    }
    try {
      context = await chromium.launchPersistentContext(profile, {
        ...(process.env.SFC_CHROME ? { executablePath: process.env.SFC_CHROME } : { channel: config.fixture ? 'chrome' : 'chromium' }),
        args: chromeArgs, headless, chromiumSandbox: true, env, downloadsPath: downloads,
        acceptDownloads: true, timeout: 12000,
      });
    } catch {
      throw new Refusal('desktop_browser_launch_failed');
    }
    context.once('close', () => { if (!closing) setImmediate(() => { void close(); }); });
    for (const tab of context.pages()) watch(tab);
    context.on('page', watch);
    const cdp = await context.newCDPSession(page);
    const { arguments: flags } = await cdp.send('Browser.getBrowserCommandLine');
    await cdp.detach();
    check(flags.includes('--use-mock-keychain') && flags.includes('--remote-debugging-pipe') &&
      flags.includes('--user-data-dir=' + profile) &&
      !flags.some(flag => flag === '--no-sandbox' || flag.startsWith('--remote-debugging-port')),
    'isolated_launch_flags_unverified');
    check(chromeArgs.every(flag => flags.includes(flag)), 'isolated_launch_flags_unverified');
    await page.goto(config.target.href, { waitUntil: 'domcontentloaded', timeout: 8000 });
    privacySession(project, true, token);
    fs.writeFileSync(connection, JSON.stringify({ port: bridgePort, token }), { flag: 'wx', mode: 0o600 });
    timer = setTimeout(() => { void close(); }, config.lifetime * 1000);
    process.once('SIGINT', stopOnSignal);
    process.once('SIGTERM', stopOnSignal);
    return { page, completed: finished, flags: { isolated_profile: true, mock_keychain: true,
      debugging_pipe_only: true, chromium_sandbox: true, visible: !headless }, ...(folderNotice ? { folder_check: folderNotice } : {}) };
  } catch (error) {
    await close();
    throw error;
  }
}

export async function sendCommand(project, msg) {
  checkCommand(msg);
  const dir = path.join(fs.realpathSync(project), STATE);
  const stat = existing(dir);
  const peerPath = path.join(dir, 'connection.json');
  const peerStat = existing(peerPath);
  check(stat?.isDirectory(), 'private_host_unavailable');
  check(peerStat?.isFile(), 'host_not_ready_or_stale');
  let folderNotice;
  if (process.platform === 'win32') {
    // Closing the browser, or giving it back to the tester, never waits for a choice or for the record of one.
    try { folderNotice = checkFolder(path.dirname(dir), 'command', [path.dirname(dir), dir, peerPath]); } catch (error) {
      if (!['stop', 'pause'].includes(msg.command)) throw error;
    }
  } else {
    check(stat.uid === process.getuid() && (stat.mode & 0o077) === 0, 'private_host_unavailable');
    check(peerStat.uid === process.getuid() && (peerStat.mode & 0o077) === 0, 'host_not_ready_or_stale');
  }
  const { port, token } = JSON.parse(fs.readFileSync(peerPath, 'utf8').replace(/^\uFEFF/, ''));
  check(Number.isInteger(port) && port >= 1024 && port <= 65535 && /^[a-f0-9]{64}$/.test(token),
    'invalid_local_connection_record');
  const payload = JSON.stringify(msg);
  const nonce = randomBytes(16).toString('hex');
  // Direct loopback HTTP. The per-session secret stays in the private file and process memory.
  return new Promise((resolve, reject) => {
    const req = http.request({ hostname: '127.0.0.1', port, method: 'POST', path: '/act',
      headers: { 'X-SFC-Nonce': nonce, 'X-SFC-Proof': signature(token, 'request', nonce, payload),
        'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(payload) },
    }, response => {
      const frames = [];
      response.on('data', chunk => frames.push(chunk));
      response.on('end', () => {
        const body = Buffer.concat(frames).toString('utf8');
        if (!matches(response.headers['x-sfc-proof'], signature(token, 'response', nonce, body))) {
          reject(new Refusal(response.statusCode === 409 ? 'host_busy_or_closing' : 'local_bridge_authentication_failed'));
          return;
        }
        try { resolve({ ...JSON.parse(body), ...(folderNotice ? { folder_check: folderNotice } : {}) }); } catch { reject(new Refusal('invalid_bridge_response')); }
      });
      response.on('error', () => reject(new Refusal('local_bridge_unavailable')));
    });
    req.on('error', () => reject(new Refusal('local_bridge_unavailable')));
    req.setTimeout(30000, () => req.destroy());
    req.end(payload);
  });
}
async function main() {
  const [command, rawProject, ...fields] = process.argv.slice(2);
  const project = rawProject ?? '.';
  if (command === 'check-config') {
    check(fields.length === 0, 'invalid_arguments');
    const config = readConfig(fs.realpathSync(project));
    console.log(JSON.stringify({ ok: true, mode: config.handoff ? 'handoff' : 'link',
      network: config.fixture ? 'invented_loopback' : 'standard_https' }));
    return;
  }
  if (command === 'serve') {
    check(fields.length <= 1 && (fields.length === 0 || fields[0] === '--headless'), 'invalid_arguments');
    const host = await startHost(project, { headless: fields[0] === '--headless' });
    console.log(JSON.stringify({ ok: true, bridge: 'ready', ...host.flags, ...(host.folder_check ? { folder_check: host.folder_check } : {}) }));
    const receipt = await host.completed;
    console.log(JSON.stringify(receipt));
    if (!receipt.ok) process.exitCode = 2;
    return;
  }
  if (command === 'folder-check' || command === 'folder-choice') {
    check(fields.length === (command === 'folder-choice' ? 1 : 0), 'invalid_arguments');
    const folder = fs.realpathSync(project);
    if (command === 'folder-choice') console.log(JSON.stringify(folderChoice(folder, fields[0])));
    else if (process.platform !== 'win32') console.log(JSON.stringify({ ok: true, folder_check: { result: 'not_applicable' } }));
    else {
      const notice = checkFolder(folder, 'setup', [folder]);
      const last = privacyRecord(folder).checks.at(-1);
      console.log(JSON.stringify({ ok: true, folder_check: notice ?? { result: last.result } }));
    }
    return;
  }
  check(Object.hasOwn(ACTIONS, command), 'unsupported_command');
  let destination;
  if (command === 'snapshot' && fields.length === 2 && fields[0] === '--out') {
    destination = configuredFile(fs.realpathSync(project), fields[1], false);
    fields.length = 0;
  }
  const names = ACTIONS[command];
  check(fields.length === names.length, 'invalid_arguments');
  const result = await sendCommand(project, { command, ...Object.fromEntries(names.map((key, i) => [key, fields[i]])) });
  if (!result.ok) process.exitCode = 2;
  if (destination && result.ok) {
    fs.writeFileSync(destination, JSON.stringify(result) + '\n', { encoding: 'utf8', flag: 'wx', mode: 0o600 });
  } else {
    console.log(JSON.stringify(result));
  }
}
if (process.argv[1] && fs.existsSync(process.argv[1]) &&
    import.meta.url === pathToFileURL(fs.realpathSync(process.argv[1])).href) {
  main().catch(error => {
    process.exitCode = 2;
    console.log(JSON.stringify(diagnostic(error, 'browser_host_unavailable')));
  });
}
