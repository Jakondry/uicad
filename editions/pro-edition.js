/* UI-CAD Pro edition layer.
   This file is added to the shared UI-CAD editor by tools/build_pro.py. It contains no drawing code:
   the editor (core and app scripts) is the same file that UI-CAD Online serves, so a fix there reaches both editions.
   What it adds: the "Add licence" button, the offline check of the licence signature and expiry date,
   and the view-and-save mode used while there is no valid licence. */
(function () {
  'use strict';
  const ED = window.UICAD_EDITION || {};
  const KEY = ED.key || {}, BUY = ED.buy || 'https://uiproject.kz/cad/buy/';
  const STORE = 'uicad.pro.licence', SEEN = 'uicad.pro.seen';
  const $ = id => document.getElementById(id);
  const st = { state: 'none', info: null, why: '' };   // none | valid | expired | invalid
  let loading = false, timer = null;

  // ---- small helpers ----
  const unb64 = s => { s = s.replace(/-/g, '+').replace(/_/g, '/'); while (s.length % 4) s += '='; const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u; };
  const pad = n => String(n).padStart(2, '0');
  const dayOf = t => { const d = new Date(t); return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); };
  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const nice = s => { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s || ''); return m ? (+m[3]) + ' ' + MONTHS[+m[2] - 1] + ' ' + m[1] : String(s || ''); };
  const get = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const put = (k, v) => { try { localStorage.setItem(k, v); return true; } catch (e) { return false; } };
  // the clock that is used for the expiry date never runs backwards
  function today() {
    let now = Date.now(); const seen = parseInt(get(SEEN) || '0', 10);
    if (seen > now) now = seen; else put(SEEN, String(now));
    return dayOf(now);
  }
  const daysLeft = exp => Math.round((Date.parse(exp + 'T00:00:00') - Date.parse(today() + 'T00:00:00')) / 864e5);
  const say = (m, cls) => { try { log(m, cls); } catch (e) { } };

  // ---- licence check: signature first, then the dates. Nothing is sent anywhere. ----
  async function readLicence(text) {
    let f; try { f = JSON.parse(text); } catch (e) { throw new Error('This file is not a UI-CAD Pro licence.'); }
    if (!f || f.format !== 'UI-CAD-LICENCE-1' || typeof f.payload !== 'string' || typeof f.sig !== 'string') throw new Error('This file is not a UI-CAD Pro licence.');
    if (!window.crypto || !crypto.subtle) throw new Error('This browser cannot check licence signatures. Open UI-CAD-Pro.html in a current Chrome, Edge or Firefox.');
    const key = await crypto.subtle.importKey('jwk', KEY.jwk, { name: 'ECDSA', namedCurve: 'P-256' }, false, ['verify']);
    const ok = await crypto.subtle.verify({ name: 'ECDSA', hash: 'SHA-256' }, key, unb64(f.sig), new TextEncoder().encode(f.payload));
    if (!ok) throw new Error('The signature of this licence file is not valid. The file was changed, or it was made for another build of UI-CAD Pro. Download the licence again from your order page.');
    let info; try { info = JSON.parse(new TextDecoder().decode(unb64(f.payload))); } catch (e) { throw new Error('The licence file is damaged.'); }
    if (!info || info.product !== 'UI-CAD Pro' || !/^\d{4}-\d{2}-\d{2}$/.test(info.expires || '')) throw new Error('The licence file is damaged.');
    return info;
  }
  function apply(info) {
    st.info = info;
    st.state = !info ? 'none' : today() > info.expires ? 'expired' : 'valid';
    paint();
  }
  async function addLicence(text, quiet) {
    let info;
    try { info = await readLicence(text); }
    catch (e) { if (!quiet) { say(e.message, 'err'); note(e.message, true); } else { st.state = 'invalid'; st.why = e.message; paint(); } return false; }
    const expired = today() > info.expires;
    if (!quiet && expired && st.state === 'valid') { // an old file must not replace a licence that still runs
      const m = 'This licence was valid until ' + nice(info.expires) + ' and has expired. Your current licence, valid until ' + nice(st.info.expires) + ', was kept.';
      say(m, 'err'); note(m, true); return false;
    }
    const kept = put(STORE, text);
    apply(info);
    if (!quiet) {
      const m = expired
        ? 'This licence was valid until ' + nice(info.expires) + ' and has expired. Your drawings are safe. To edit, print and export PDF again, renew the licence.'
        : 'Licence added. UI-CAD Pro is licensed to ' + info.name + ' until ' + nice(info.expires) + '.' + (kept ? '' : ' This browser does not keep the licence after the window is closed, so add the file again next time.');
      say(m, expired ? 'err' : 'res'); note(m, expired);
      showDlg();
    }
    return !expired;
  }

  // ---- interface ----
  const CSS_ID = 'proCss';
  function build() {
    document.title = 'UI-CAD Pro';
    const brand = document.querySelector('header.top .brand');
    if (brand) { const b = document.createElement('b'); b.className = 'proTag'; b.textContent = 'Pro'; brand.appendChild(document.createTextNode(' ')); brand.appendChild(b); }
    const chip = document.createElement('span'); chip.id = 'licChip'; chip.className = 'licChip'; chip.setAttribute('role', 'status');
    const btn = document.createElement('button'); btn.id = 'bLic'; btn.type = 'button'; btn.textContent = 'Add licence'; btn.title = 'Choose your .lic licence file';
    const inp = document.createElement('input'); inp.type = 'file'; inp.id = 'licIn'; inp.accept = '.lic,.json,.txt'; inp.hidden = true;
    const anchor = brand ? brand.nextSibling : null, top = document.querySelector('header.top');
    top.insertBefore(btn, anchor); top.insertBefore(chip, anchor); top.appendChild(inp);
    btn.onclick = () => inp.click();
    chip.onclick = showDlg; chip.tabIndex = 0; chip.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); showDlg(); } };
    inp.onchange = async () => { const f = inp.files[0]; inp.value = ''; if (f) addLicence(await f.text(), false); };

    const dlg = document.createElement('div'); dlg.className = 'pop'; dlg.id = 'licDlg'; dlg.hidden = true; dlg.setAttribute('role', 'dialog'); dlg.setAttribute('aria-labelledby', 'licTitle');
    dlg.innerHTML = '<h3 id="licTitle">UI-CAD Pro licence</h3><p id="licNote" class="licNote" hidden></p><div id="licBody"></div>' +
      '<div class="row"><button type="button" id="licAdd">Add licence</button><button type="button" id="licClose">Close</button></div>';
    ($('plotDlg') ? $('plotDlg').parentNode : document.body).appendChild(dlg);
    $('licAdd').onclick = () => inp.click();
    $('licClose').onclick = () => { dlg.hidden = true; };
    window.addEventListener('keydown', e => { if (e.key === 'Escape') dlg.hidden = true; });
    // a .lic file dropped on the window is a licence, not a drawing
    const isLic = e => e.dataTransfer && [...(e.dataTransfer.items || [])].length === 1 && e.dataTransfer.files && e.dataTransfer.files[0] && /\.lic$/i.test(e.dataTransfer.files[0].name);
    window.addEventListener('drop', async e => { if (!isLic(e)) return; e.preventDefault(); e.stopImmediatePropagation(); addLicence(await e.dataTransfer.files[0].text(), false); }, true);
  }
  function note(m, bad) { const n = $('licNote'); if (!n) return; n.textContent = m; n.hidden = !m; n.classList.toggle('bad', !!bad); }
  function row(k, v) { return '<span class="k">' + k + '</span><span>' + String(v).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c])) + '</span>'; }
  const RENEW = 'To renew: buy a new 12-month licence at <b>' + BUY.replace(/^https?:\/\//, '') + '</b> and enter your licence number there, so the new term continues from the end of the current one. Then press <b>Add licence</b> and choose the new .lic file. Nothing has to be installed again, and your drawings stay as they are.';
  function paint() {
    const chip = $('licChip'), btn = $('bLic'), body = $('licBody'); if (!chip) return;
    const i = st.info, test = KEY.test ? ' (test build)' : '';
    let cls = 'none', txt = 'No licence', html;
    if (st.state === 'valid') {
      const d = daysLeft(i.expires);
      cls = d <= 30 ? 'soon' : 'ok'; txt = 'Licence valid until ' + nice(i.expires) + (d <= 30 ? ' (' + d + (d === 1 ? ' day' : ' days') + ' left)' : '');
      html = '<div class="props">' + row('Licensed to', i.name) + row('Licence number', i.id) + row('Valid until', nice(i.expires)) + row('Issued', nice(i.issued)) + '</div>' +
        (d <= 30 ? '<p class="hint"><b>This licence ends in ' + d + (d === 1 ? ' day' : ' days') + '.</b> ' + RENEW + '</p>' : '<p class="hint">' + RENEW + '</p>');
    } else if (st.state === 'expired') {
      cls = 'bad'; txt = 'Licence expired, was valid until ' + nice(i.expires);
      html = '<div class="props">' + row('Licensed to', i.name) + row('Licence number', i.id) + row('Was valid until', nice(i.expires)) + '</div>' +
        '<p><b>Your drawings are safe.</b> You can still open them, look at them, save them and export CSV. Drawing, editing, sheets, printing and PDF export are switched off until a valid licence is added.</p><p class="hint">' + RENEW + '</p>';
    } else {
      if (st.state === 'invalid') txt = 'Licence not accepted';
      html = (st.state === 'invalid' ? '<p class="licNote bad">' + st.why.replace(/[&<>]/g, '') + '</p>' : '') +
        '<p>UI-CAD Pro needs a licence file (<b>.lic</b>). You downloaded it together with this application from your order page.</p>' +
        '<p>Press <b>Add licence</b> and choose that file. The licence is checked on this computer; no internet connection is used.</p>' +
        '<p class="hint">Without a licence you can open, view, save and export drawings. Drawing, editing, sheets, printing and PDF export need a valid licence. A licence costs USD 10 for 12 months at ' + BUY.replace(/^https?:\/\//, '') + '.</p>';
    }
    chip.className = 'licChip ' + cls; chip.textContent = txt + test; chip.title = 'Show the licence details';
    btn.textContent = st.state === 'valid' ? 'Licence' : 'Add licence';
    btn.onclick = st.state === 'valid' ? showDlg : () => $('licIn').click();
    btn.classList.toggle('need', st.state !== 'valid');
    if (body) body.innerHTML = html;
    document.documentElement.classList.toggle('proLocked', st.state !== 'valid');
  }
  function showDlg() { try { closePops(); } catch (e) { } paint(); $('licDlg').hidden = false; $('licAdd').focus(); }

  // ---- view-and-save mode while there is no valid licence ----
  const locked = () => { if (st.state === 'valid' && today() > st.info.expires) apply(st.info); return st.state !== 'valid'; };
  const VIEW = { select: 1, dist: 1, area: 1, pan: 1, zoomext: 1, keys: 1, opendoc: 1, selall: 1 };
  const WHY = () => (st.state === 'expired' ? 'The licence was valid until ' + nice(st.info.expires) + ' and has expired. ' : 'UI-CAD Pro has no licence yet. ') +
    'You can open, view, save and export drawings; for this action add a valid licence (button "Add licence").';
  function refuse() { say(WHY(), 'err'); note('', false); showDlg(); }
  function hook() {
    const _start = start, _commit = commit, _load = load, _plotSheet = plotSheet, _addLayout = addLayout, _openPlot = openPlot;
    // 1. tools: only looking, measuring, opening and selecting
    start = function (name) { if (locked() && TOOLS[name] && !VIEW[name]) { try { endTool(); } catch (e) { } refuse(); return; } return _start.apply(this, arguments); };
    // 2. a new document may always be loaded (open, new, example, recovery copy)
    load = function () { loading = true; clearTimeout(timer); timer = setTimeout(() => { loading = false; }, 0); return _load.apply(this, arguments); };
    // 3. every change of the drawing ends in commit(): when locked, the change is taken back at once
    commit = function () {
      const first = hi < 0 || loading; loading = false;
      const r = _commit.apply(this, arguments);
      if (!first && locked() && hi > 0) { hi--; restore(hist[hi]); hist.splice(hi + 1); try { renderProps(); syncName(); } catch (e) { } refuse(); }
      return r;
    };
    // 4. sheets, printing and PDF
    plotSheet = function () { if (locked()) { refuse(); return null; } return _plotSheet.apply(this, arguments); };
    addLayout = function () { if (locked()) { refuse(); return; } return _addLayout.apply(this, arguments); };
    openPlot = function () { if (locked()) { refuse(); return; } return _openPlot.apply(this, arguments); };
    // buttons that were wired to the original functions directly
    document.addEventListener('click', e => {
      if (!locked()) return;
      const t = e.target.closest && e.target.closest('#bPlot,#plPdf,#plPrint,[data-act="addLayout"],.tab.add');
      if (t) { e.preventDefault(); e.stopImmediatePropagation(); refuse(); }
    }, true);
  }

  async function boot() {
    for (const f of ['start', 'commit', 'load', 'plotSheet', 'addLayout', 'openPlot', 'restore', 'log'])
      if (typeof window[f] !== 'function') { document.body.insertAdjacentHTML('afterbegin', '<p style="background:#a33;color:#fff;margin:0;padding:8px">UI-CAD Pro could not start: the editor build does not match this edition file (' + f + '). Please download the application again.</p>'); return; }
    build(); hook();
    const saved = get(STORE);
    if (saved) await addLicence(saved, true); else apply(null);
    if (st.state !== 'valid') showDlg();
    else { const d = daysLeft(st.info.expires); if (d <= 30) say('Your UI-CAD Pro licence ends on ' + nice(st.info.expires) + ' (' + d + (d === 1 ? ' day' : ' days') + ' left). ' + 'Renew at ' + BUY.replace(/^https?:\/\//, '') + ' and add the new .lic file with the Licence button.', 'res'); }
    setInterval(() => { if (st.info) apply(st.info); }, 30 * 60 * 1000); // the date can change while the window stays open
  }
  window.UICAD_PRO = { state: () => ({ state: st.state, info: st.info }), add: t => addLicence(t, false) };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
