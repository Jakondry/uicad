#!/usr/bin/env node
// Pre-deploy check for uiproject.kz. Cloudflare runs it before every deploy and preview upload
// ("build" in wrangler.jsonc); run it by hand with `node tools/check_publish.mjs`.
//
// The site is published from the repository root, minus what .assetsignore hides. This script works out
// that list itself and stops the build (exit code 1) when:
//   1. a file would be published that tools/publish-allowlist.txt does not name, or a required file is missing;
//   2. a published file carries a source map, a private key, a licence file or an environment file;
//   3. the free editor (cad/app/index.html) contains Pro-only code, payment code or licence code;
//   4. the script of the private feedback table no longer matches the hash in _headers;
//   5. any inline script of a published page is not named by its hash in _headers.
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

// --- 3. the free editor must not carry Pro, payment or licence code
const FREE = 'cad/app/index.html';
if (existsSync(join(ROOT, FREE))) {
  const t = readFileSync(join(ROOT, FREE), 'latin1');
  const PRO = ['PdfPage', 'plotPdf', 'plotPrint', 'openPlot', 'addLayout', 'deleteLayout', 'sheetChange', 'window.print', 'plotDlg', 'bPlot', 'tabAdd', "'mview'", "'titleblk'",
    'UI-CAD-LICENCE', 'uicad.pro.', 'pro-edition', '/api/orders', '/_pro/', 'epayment.kz', 'homebank.kz', 'kaspi'];
  const found = PRO.filter(k => t.includes(k));
  if (found.length) fail(`${FREE} contains Pro-only, payment or licence code (${found.join(', ')}). Only the "pub/" build of the editor may be copied to cad/app/.`);
  if (!/const FREE\s*=\s*true\s*;/.test(t)) fail(`${FREE} is not the free edition (the line "const FREE=true;" is missing).`);
}

// --- 4. the private table's script and its hash in _headers
const ADMIN = 'admin/feedback/index.html';
if (existsSync(join(ROOT, ADMIN))) {
  const scripts = [...readFileSync(join(ROOT, ADMIN), 'utf8').matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/g)];
  const headers = existsSync(join(ROOT, '_headers')) ? readFileSync(join(ROOT, '_headers'), 'utf8') : '';
  if (!/^\/admin\/\*\s*$/m.test(headers) || !/Content-Security-Policy:/.test(headers)) fail('_headers has no Content-Security-Policy for /admin/*.');
  for (const s of scripts) {
    const h = `'sha256-${createHash('sha256').update(s[1], 'utf8').digest('base64')}'`;
    if (!headers.includes(h)) fail(`The script in ${ADMIN} changed. Put ${h} into script-src on the /admin/* line of _headers.`);
  }
}

// --- 5. every inline script of every published page is named by its hash in _headers (tools/make_headers.py writes them);
// otherwise the page's Content-Security-Policy reports it today and would block it once enforced.
{
  const headers = existsSync(join(ROOT, '_headers')) ? readFileSync(join(ROOT, '_headers'), 'utf8') : '';
  for (const f of published.filter(f => /\.html?$/i.test(f))) {
    for (const s of readFileSync(join(ROOT, f), 'utf8').matchAll(/<script(?![^>]*\bsrc=)(?:\s[^>]*)?>([\s\S]*?)<\/script>/gi)) {
      if (!s[1].trim()) continue;
      const h = `'sha256-${createHash('sha256').update(s[1], 'utf8').digest('base64')}'`;
      if (!headers.includes(h)) fail(`An inline script in ${f} is not named in _headers. Run: python3 tools/make_headers.py`);
    }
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
