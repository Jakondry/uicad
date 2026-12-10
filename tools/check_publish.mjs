#!/usr/bin/env node
// Pre-deploy check for uiproject.kz. Cloudflare runs it before every deploy and preview upload
// ("build" in wrangler.jsonc); run it by hand with `node tools/check_publish.mjs`.
//
// The site is published from the repository root, minus what .assetsignore hides. This script works out
// that list itself and stops the build (exit code 1) when:
//   1. a file would be published that tools/publish-allowlist.txt does not name, or a required file is missing;
//   2. a published file carries a source map, a private key, a licence file or an environment file;
//   3. the editor (cad/app/index.html) contains payment or licence code, is the offline single file, or is the reduced
//      pub/ build (since 10 Dec 2026 the site publishes the full edition for free: tools/patch_online_all_features.py);
//   3b. a published file is, links to, or switches on an offline copy of the editor (download or service worker);
//   4. the script of the private feedback table no longer matches the hash in _headers.
// It reads files only. Nothing is changed and nothing is sent anywhere.
import { readFileSync, readdirSync, statSync, existsSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { join, relative, sep, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const problems = [];
const fail = m => problems.push(m);

// --- .assetsignore: only the two simple forms used in this repository are understood (a name, or *.ext).
// Anything else stops the build, so that a pattern this script would misread can never hide a mistake.
const ignoreNames = new Set(), ignoreExts = [];
for (const raw of readFileSync(join(ROOT, '.assetsignore'), 'utf8').split(/\r?\n/)) {
  const line = raw.trim();
  if (!line || line.startsWith('#')) continue;
  if (/^\*\.[A-Za-z0-9]+$/.test(line)) ignoreExts.push(line.slice(1).toLowerCase());
  else if (/^[A-Za-z0-9._-]+$/.test(line)) ignoreNames.add(line);
  else fail(`.assetsignore: the pattern "${line}" is not understood by tools/check_publish.mjs. Use a plain name or *.ext.`);
}
// Cloudflare reads these itself and never serves them.
const CONFIG_FILES = new Set(['_headers', '_redirects', '.assetsignore']);
const ignored = name => ignoreNames.has(name) || ignoreExts.some(e => name.toLowerCase().endsWith(e));

function walk(dir, out) {
  for (const name of readdirSync(dir)) {
    if (ignored(name)) continue;
    const full = join(dir, name), st = statSync(full);
    if (st.isDirectory()) walk(full, out);
    else if (!(dir === ROOT && CONFIG_FILES.has(name))) out.push(relative(ROOT, full).split(sep).join('/'));
  }
  return out;
}
const published = walk(ROOT, []).sort();

// --- 1. allow-list
const required = [], allowed = [];
for (const raw of readFileSync(join(ROOT, 'tools/publish-allowlist.txt'), 'utf8').split(/\r?\n/)) {
  const line = raw.trim();
  if (!line || line.startsWith('#')) continue;
  const m = /^(required|allowed)\s+(\S+)$/.exec(line);
  if (!m) { fail(`tools/publish-allowlist.txt: cannot read the line "${line}".`); continue; }
  (m[1] === 'required' ? required : allowed).push(m[2]);
}
const matches = (file, rule) => rule.endsWith('/**') ? file.startsWith(rule.slice(0, -2)) : file === rule;
for (const f of published)
  if (![...required, ...allowed].some(r => matches(f, r)))
    fail(`"${f}" would be published but is not in tools/publish-allowlist.txt. Add it there if it belongs on the site, or to .assetsignore if it does not.`);
for (const r of required)
  if (!published.some(f => matches(f, r))) fail(`"${r}" is required on the site but would not be published.`);

// --- 2. content that must never be public
const BAD_NAME = /(\.map|\.bak|\.orig|\.zip|\.sql|\.lic|\.pem|\.key|\.env|\.dat|~)$|(^|\/)\.env|(^|\/)\.git(\/|$)|(^|\/)\.dev\.vars$/i;
const BAD_TEXT = [
  [/\/[/*][#@]\s*sourceMappingURL=/, 'a source map reference'],
  [/"sourcesContent"\s*:/, 'an embedded source map'],
  [/-----BEGIN [A-Z ]*PRIVATE KEY-----/, 'a private key'],
  [/"kty"\s*:\s*"(EC|RSA|OKP)"[^}]{0,600}"d"\s*:\s*"[A-Za-z0-9_-]{16,}"|"d"\s*:\s*"[A-Za-z0-9_-]{16,}"[^}]{0,600}"kty"\s*:/, 'a private signing key (JWK)'],
  [/LICENCE_PRIVATE_JWK|EPAY_CLIENT_SECRET|KASPI_PATH_SECRET/, 'the name of a server secret'],
  [/\bgh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}/, 'a GitHub token'],
];
const TEXT_FILE = /\.(html?|js|mjs|css|json|txt|svg|xml|webmanifest)$/i;
for (const f of published) {
  if (BAD_NAME.test(f)) fail(`"${f}": this kind of file must never be published.`);
  if (!TEXT_FILE.test(f)) continue;
  const text = readFileSync(join(ROOT, f), 'latin1');
  for (const [re, what] of BAD_TEXT) if (re.test(text)) fail(`"${f}" contains ${what}.`);
}

// --- 3. the editor is free: every feature (sheets, printing, PDF), no payment or licence code, not the offline file
// Since 10 Dec 2026 the full/ build is published as UI-CAD Online (README, tools/patch_online_all_features.py).
const EDITOR = 'cad/app/index.html';
if (existsSync(join(ROOT, EDITOR))) {
  const t = readFileSync(join(ROOT, EDITOR), 'latin1');
  const PAID = ['UI-CAD-LICENCE', 'uicad.pro.', 'pro-edition', '/api/orders', '/_pro/', 'epayment.kz', 'homebank.kz', 'kaspi'];
  const found = PAID.filter(k => t.includes(k));
  if (found.length) fail(`${EDITOR} contains payment or licence code (${found.join(', ')}). Copy the plain full/ build of the editor, never the Pro file.`);
  if (/window\.DWGBRIDGE_GZ_B64\s*=\s*"|window\.PDFJS_GZ\s*=\s*\{/.test(t)) fail(`${EDITOR} is the offline single file (it carries the DWG converter and PDF.js inside). Copy the full/ folder instead.`);
  if (/const FREE\s*=\s*true\s*;/.test(t)) fail(`${EDITOR} is the reduced pub/ build without sheets and printing. Copy the full/ build and run tools/patch_online_all_features.py.`);
  if (!['plotPdf', 'plotPrint', 'addLayout'].every(k => t.includes(k))) fail(`${EDITOR} is missing sheets or printing (plotPdf, plotPrint, addLayout). Copy the full/ build.`);
  if (!t.includes('<span class="ed">Online</span>')) fail(`${EDITOR} has lost the "Online" tag. Run python3 tools/patch_online_all_features.py.`);
}

// --- 3b. no offline copy of the editor: not served, not linked, no service worker (kept for a later paid release)
for (const f of published) {
  if (/offline/i.test(f)) fail(`"${f}": the offline editor is not published (it is kept for a later paid release).`);
  if (!TEXT_FILE.test(f)) continue;
  const text = readFileSync(join(ROOT, f), 'latin1');
  if (/ui-cad-offline|UI-CAD-offline|cad\/download\//i.test(text)) fail(`"${f}" links to the offline editor, which is not published.`);
  if (/serviceWorker\s*\.\s*register|\.webmanifest|rel=["']?manifest/.test(text)) fail(`"${f}" sets up an offline mode (service worker or web app manifest), which is not published.`);
}

// --- 4. the private table's script and its hash in _headers (written by tools/make_headers.py)
const ADMIN = 'admin/feedback/index.html';
if (existsSync(join(ROOT, ADMIN))) {
  const scripts = [...readFileSync(join(ROOT, ADMIN), 'utf8').matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/gi)];
  const headers = existsSync(join(ROOT, '_headers')) ? readFileSync(join(ROOT, '_headers'), 'utf8') : '';
  const admin = (/^\/admin\/\*\s*\n((?:[ \t]+.*\n?)+)/m.exec(headers) || [])[1] || '';
  const enforced = (/^\s*Content-Security-Policy:\s*(.+)$/m.exec(admin) || [])[1] || '';
  if (!enforced) fail('_headers has no enforced Content-Security-Policy for /admin/*. Run python3 tools/make_headers.py.');
  for (const s of scripts) {
    if (!s[1].trim()) continue;
    const h = `'sha256-${createHash('sha256').update(s[1], 'utf8').digest('base64')}'`;
    if (enforced && !enforced.includes(h)) fail(`The script in ${ADMIN} changed. Run python3 tools/make_headers.py (it writes ${h} into _headers).`);
  }
}

if (problems.length) {
  console.error('\nPublish check FAILED. Nothing was deployed.\n');
  for (const p of problems) console.error('  - ' + p);
  console.error('');
  process.exit(1);
}
console.log(`Publish check passed: ${published.length} files would be published.`);
for (const f of published) console.log('  ' + f);
