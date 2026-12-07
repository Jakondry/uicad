/* "Send feedback" form for uiproject.kz and UI-CAD Online. One file, used two ways:

   Website page:  <div id="feedbackForm"></div>
                  <script src="../feedback.js" data-source="website" data-mount="#feedbackForm" defer></script>
   Editor:        <script src="../../feedback.js" data-source="editor" data-version="..." data-after="#bHelp" defer></script>
                  adds a "Send feedback" button after the Help button and opens the form as a dialog over the page.

   Only the form fields, the source and the version are sent, to /api/feedback on this site.
   The script does not read the drawing, file names, review comments or browser storage. */
(function () {
  'use strict';
  var me = document.currentScript; if (!me) return;
  var SOURCE = me.getAttribute('data-source') === 'editor' ? 'editor' : 'website';
  var VERSION = me.getAttribute('data-version') || '';
  var API = new URL('api/feedback', me.src).href; // the script lives in the site root
  var HINTS = {
    problem: 'What were you trying to do, and what happened?',
    idea: 'What would you like to be able to do?',
    other: ''
  };
  var MAX = 4000, TIMEOUT = 20000;

  var css = '' +
    '.fb{--fb-bg:var(--panel,#17202a);--fb-bg2:var(--panel2,#1f2a36);--fb-rule:var(--rule,#2b3948);--fb-ink:var(--ink,#dbe4ee);--fb-muted:var(--muted,#8497ab);--fb-accent:var(--accent,#f2a33a);--fb-ok:var(--snap,#3de0c5);--fb-bad:var(--danger,#ff7a6b);' +
    'color:var(--fb-ink);font:15px/1.5 var(--sans,system-ui,"Segoe UI",sans-serif);text-align:left}' +
    '.fb *{box-sizing:border-box}' +
    '.fb h1,.fb h2{margin:0 0 4px;max-width:none;font:600 19px/1.3 var(--sans,system-ui,"Segoe UI",sans-serif);letter-spacing:0;text-transform:none;color:var(--fb-ink)}' +
    '.fb h1{font-size:24px;margin-bottom:8px}' +
    '.fb .fb-lead{margin:0 0 16px;color:var(--fb-muted);font-size:14px}' +
    '.fb fieldset{border:0;margin:0 0 16px;padding:0;min-width:0}' +
    '.fb legend,.fb .fb-label{display:block;padding:0;margin:0 0 6px;font-size:14px;font-weight:600;color:var(--fb-ink)}' +
    '.fb .fb-opt{font-weight:400;color:var(--fb-muted)}' +
    '.fb .fb-cats{display:flex;flex-wrap:wrap;gap:8px}' +
    '.fb .fb-cat{position:relative;display:block}' +
    '.fb .fb-cat input{position:absolute;opacity:0;inset:0;width:100%;height:100%;margin:0;cursor:pointer}' +
    '.fb .fb-cat span{display:block;padding:8px 14px;border:1px solid var(--fb-rule);border-radius:6px;background:var(--fb-bg2);font-size:14px;white-space:nowrap}' +
    '.fb .fb-cat input:checked+span{border-color:var(--fb-accent);box-shadow:inset 0 0 0 1px var(--fb-accent);color:#fff}' +
    '.fb .fb-cat input:focus-visible+span{outline:2px solid var(--fb-accent);outline-offset:2px}' +
    '.fb .fb-field{margin:0 0 16px}' +
    '.fb .fb-hint{margin:0 0 6px;font-size:13px;color:var(--fb-muted);min-height:0}' +
    '.fb textarea,.fb input[type=email]{display:block;width:100%;padding:9px 11px;border:1px solid var(--fb-rule);border-radius:6px;background:var(--bg,#0f151c);color:var(--fb-ink);font:inherit;line-height:1.45}' +
    '.fb textarea{min-height:132px;resize:vertical}' +
    '.fb textarea:focus-visible,.fb input[type=email]:focus-visible{outline:2px solid var(--fb-accent);outline-offset:1px}' +
    '.fb [aria-invalid=true]{border-color:var(--fb-bad)}' +
    '.fb .fb-err{margin:6px 0 0;font-size:13px;color:var(--fb-bad)}' +
    '.fb .fb-hp{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}' +
    '.fb .fb-note{margin:0 0 16px;font-size:13px;color:var(--fb-muted)}' +
    '.fb .fb-status{margin:0 0 14px;padding:10px 12px;border:1px solid var(--fb-bad);border-radius:6px;font-size:14px}' +
    '.fb .fb-actions{display:flex;flex-wrap:wrap;gap:10px;align-items:center}' +
    '.fb button.fb-btn{appearance:none;padding:9px 18px;border:1px solid var(--fb-rule);border-radius:6px;background:var(--fb-bg2);color:var(--fb-ink);font:inherit;font-weight:500;cursor:pointer;white-space:nowrap}' +
    '.fb button.fb-btn:hover{border-color:var(--fb-muted)}' +
    '.fb button.fb-btn:focus-visible{outline:2px solid var(--fb-accent);outline-offset:2px}' +
    '.fb button.fb-send{background:var(--fb-accent);border-color:var(--fb-accent);color:#1a1206;font-weight:600}' +
    '.fb button.fb-send:hover{border-color:#ffc16b}' +
    '.fb button.fb-send:focus-visible{outline-color:#fff}' +
    '.fb button[disabled]{opacity:.6;cursor:default}' +
    '.fb .fb-done h2{color:var(--fb-ok)}' +
    '.fb .fb-done p{margin:0 0 16px}' +
    'dialog.fb-dlg{width:min(520px,calc(100vw - 24px));max-height:calc(100dvh - 24px);overflow:auto;padding:22px;border:1px solid var(--rule,#2b3948);border-radius:10px;background:var(--panel,#17202a);color:var(--ink,#dbe4ee);box-shadow:0 18px 60px rgba(0,0,0,.55)}' +
    'dialog.fb-dlg::backdrop{background:rgba(6,10,14,.62)}' +
    '@media (pointer:coarse){.fb textarea,.fb input[type=email]{font-size:16px}.fb button.fb-btn{padding:11px 18px}.fb .fb-cat span{padding:10px 14px}}' +
    '@media (max-width:420px){dialog.fb-dlg{padding:16px}.fb .fb-cats{flex-direction:column}.fb .fb-cat span{white-space:normal}}';
  var st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);

  var seq = 0;
  function uuid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    var b = new Uint8Array(16); crypto.getRandomValues(b); b[6] = b[6] & 15 | 64; b[8] = b[8] & 63 | 128;
    var h = Array.prototype.map.call(b, function (x) { return (x + 256).toString(16).slice(1); }).join('');
    return h.slice(0, 8) + '-' + h.slice(8, 12) + '-' + h.slice(12, 16) + '-' + h.slice(16, 20) + '-' + h.slice(20);
  }
  function el(tag, attrs, kids) {
    var e = document.createElement(tag), k;
    for (k in attrs || {}) { if (k === 'text') e.textContent = attrs[k]; else if (attrs[k] !== false && attrs[k] != null) e.setAttribute(k, attrs[k] === true ? '' : attrs[k]); }
    (kids || []).forEach(function (c) { if (c) e.appendChild(c); });
    return e;
  }

  /* Builds one form. opts.dialog: the <dialog> it sits in, or null on the page. */
  function build(opts) {
    var n = ++seq, p = 'fb' + n + '-', dlg = opts.dialog || null;
    var subId = uuid(), sending = false;

    var title = el(dlg ? 'h2' : 'h1', { id: p + 't', text: 'Send feedback' });
    var lead = el('p', { 'class': 'fb-lead', text: 'Report a problem, suggest an improvement, or tell us anything else. No account needed.' });

    var cats = el('div', { 'class': 'fb-cats' });
    [['problem', 'Report a problem'], ['idea', 'Suggest an improvement'], ['other', 'Other']].forEach(function (c, i) {
      cats.appendChild(el('label', { 'class': 'fb-cat' }, [
        el('input', { type: 'radio', name: p + 'cat', value: c[0], checked: i === 0 }),
        el('span', { text: c[1] })
      ]));
    });
    var catSet = el('fieldset', null, [el('legend', { text: 'Category' }), cats]);

    var hint = el('p', { 'class': 'fb-hint', id: p + 'mh', text: HINTS.problem });
    var msg = el('textarea', { id: p + 'm', name: 'message', required: true, maxlength: MAX, rows: 5, 'aria-describedby': p + 'mh ' + p + 'me', autocomplete: 'off' });
    var msgErr = el('p', { 'class': 'fb-err', id: p + 'me', hidden: true });
    var msgField = el('div', { 'class': 'fb-field' }, [el('label', { 'class': 'fb-label', 'for': p + 'm', text: 'Message' }), hint, msg, msgErr]);

    var mailLabel = el('label', { 'class': 'fb-label', 'for': p + 'e', text: 'Email ' }); mailLabel.appendChild(el('span', { 'class': 'fb-opt', text: '(optional)' }));
    var mail = el('input', { id: p + 'e', type: 'email', name: 'email', maxlength: 120, autocomplete: 'email', inputmode: 'email', 'aria-describedby': p + 'eh ' + p + 'ee' });
    var mailErr = el('p', { 'class': 'fb-err', id: p + 'ee', hidden: true });
    var mailField = el('div', { 'class': 'fb-field' }, [mailLabel, el('p', { 'class': 'fb-hint', id: p + 'eh', text: 'Leave your email if you\u2019d like a reply.' }), mail, mailErr]);

    // not shown to people; automatic senders fill it in and are ignored by the server
    var hp = el('input', { type: 'text', name: 'company', tabindex: '-1', autocomplete: 'off' });
    var hpWrap = el('div', { 'class': 'fb-hp', 'aria-hidden': 'true' }, [el('label', { text: 'Leave this field empty ' }, [hp])]);

    var note = el('p', { 'class': 'fb-note', text: SOURCE === 'editor'
      ? 'Only this form is sent. Your drawing, its file name and its review comments stay on your device.'
      : 'Only this form is sent.' });
    var status = el('div', { 'class': 'fb-status', role: 'alert', hidden: true });
    var send = el('button', { type: 'submit', 'class': 'fb-btn fb-send', text: 'Send feedback' });
    var cancel = dlg ? el('button', { type: 'button', 'class': 'fb-btn', text: 'Cancel' }) : null;
    var form = el('form', { novalidate: true, 'aria-labelledby': p + 't' }, [title, lead, catSet, msgField, mailField, hpWrap, note, status, el('div', { 'class': 'fb-actions' }, [send, cancel])]);

    var doneTitle = el('h2', { tabindex: '-1', text: 'Thank you. Your feedback has been saved.' });
    var doneText = el('p', { text: '' });
    var again = el('button', { type: 'button', 'class': 'fb-btn', text: 'Send another message' });
    var close = dlg ? el('button', { type: 'button', 'class': 'fb-btn fb-send', text: SOURCE === 'editor' ? 'Back to the drawing' : 'Close' }) : null;
    var done = el('div', { 'class': 'fb-done', hidden: true, role: 'status' }, [doneTitle, doneText, el('div', { 'class': 'fb-actions' }, [close, again])]);

    var root = el('div', { 'class': 'fb' }, [form, done]);

    function cat() { var r = form.querySelector('input[type=radio]:checked'); return r ? r.value : 'problem'; }
    function fieldErr(input, box, text) {
      if (text) { box.textContent = text; box.hidden = false; input.setAttribute('aria-invalid', 'true'); }
      else { box.hidden = true; box.textContent = ''; input.removeAttribute('aria-invalid'); }
    }
    function busy(on) {
      sending = on; send.disabled = on; if (cancel) cancel.disabled = on;
      send.textContent = on ? 'Sending\u2026' : (status.hidden ? 'Send feedback' : 'Try again');
      form.setAttribute('aria-busy', on ? 'true' : 'false');
    }
    function fail(text) {
      status.textContent = text + ' Your text is still here. You can try again.';
      status.hidden = false; busy(false); send.focus();
    }
    form.addEventListener('change', function (ev) { if (ev.target.type === 'radio') hint.textContent = HINTS[cat()] || ''; });
    msg.addEventListener('input', function () { if (msg.value.trim()) fieldErr(msg, msgErr, ''); });
    mail.addEventListener('input', function () { fieldErr(mail, mailErr, ''); });

    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      if (sending) return; // a double click or a second Enter does nothing while the first request is on its way
      var text = msg.value.trim(), addr = mail.value.trim();
      fieldErr(msg, msgErr, text ? '' : 'Write your message first.');
      var badMail = addr && !/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(addr);
      fieldErr(mail, mailErr, badMail ? 'The email address looks wrong. Correct it, or leave the field empty.' : '');
      if (!text) { msg.focus(); return; }
      if (badMail) { mail.focus(); return; }
      busy(true);
      var ctl = window.AbortController ? new AbortController() : null;
      var timer = setTimeout(function () { if (ctl) ctl.abort(); }, TIMEOUT);
      var body = { id: subId, category: cat(), message: text, email: addr, source: SOURCE, version: VERSION, hp: hp.value };
      fetch(API, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body), signal: ctl ? ctl.signal : undefined, credentials: 'omit', cache: 'no-store' })
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { r: r, j: j }; }); })
        .then(function (x) {
          clearTimeout(timer);
          if (x.r.ok && x.j && x.j.ok === true) { // the server answers ok only after the record is in the table
            subId = uuid(); status.hidden = true; busy(false);
            doneText.textContent = addr ? 'We will reply to ' + addr + ' if we need more detail.' : 'You did not leave an email address, so we cannot reply, but your message will be read.';
            form.reset(); hint.textContent = HINTS.problem;
            form.hidden = true; done.hidden = false; doneTitle.focus();
            return;
          }
          var m = x.j && x.j.error;
          fail(m || 'Your feedback was not sent (the server answered ' + x.r.status + ').');
        })
        .catch(function () {
          clearTimeout(timer);
          fail(navigator.onLine === false ? 'Your feedback was not sent: this device is offline.' : 'Your feedback was not sent: the server could not be reached.');
        });
    });

    function fresh() { done.hidden = true; form.hidden = false; status.hidden = true; busy(false); msg.focus(); }
    again.addEventListener('click', fresh);
    if (dlg) {
      cancel.addEventListener('click', function () { dlg.close(); });
      close.addEventListener('click', function () { dlg.close(); });
      dlg.addEventListener('close', function () { if (!done.hidden) { done.hidden = true; form.hidden = false; } });
      dlg.addEventListener('cancel', function (ev) { if (sending) ev.preventDefault(); }); // Esc waits for the answer
    }
    return { root: root, focus: function () { if (form.hidden) doneTitle.focus(); else msg.focus(); } };
  }

  function mountPage(sel) {
    var host = document.querySelector(sel); if (!host) return;
    var f = build({ dialog: null }); host.textContent = ''; host.appendChild(f.root);
  }

  function mountButton(afterSel) {
    var anchor = document.querySelector(afterSel);
    var btn = el('button', { id: 'bFeedback', type: 'button', title: 'Report a problem or suggest an improvement', 'aria-haspopup': 'dialog', text: 'Send feedback' });
    if (anchor) anchor.insertAdjacentElement('afterend', btn);
    else (document.querySelector('header') || document.body).appendChild(btn);
    var dlg = null, f = null;
    btn.addEventListener('click', function () {
      if (!dlg) {
        dlg = el('dialog', { 'class': 'fb-dlg', 'aria-label': 'Send feedback' });
        f = build({ dialog: dlg }); dlg.appendChild(f.root); document.body.appendChild(dlg);
        // Keys typed in the form belong to the form: the page underneath (the editor's shortcuts, Esc, Delete) never sees them.
        ['keydown', 'keyup', 'keypress'].forEach(function (t) { dlg.addEventListener(t, function (ev) { ev.stopPropagation(); }); });
        ['pointerdown', 'mousedown', 'wheel', 'contextmenu', 'paste'].forEach(function (t) { dlg.addEventListener(t, function (ev) { ev.stopPropagation(); }); });
        // a file dropped on the form is ignored: it is opened neither by the page underneath nor by the browser
        ['dragover', 'drop'].forEach(function (t) { dlg.addEventListener(t, function (ev) { ev.preventDefault(); ev.stopPropagation(); }); });
      }
      if (dlg.open) return;
      if (dlg.showModal) dlg.showModal(); else dlg.setAttribute('open', '');
      f.focus();
    });
  }

  function start() {
    var mount = me.getAttribute('data-mount'), after = me.getAttribute('data-after');
    if (mount) mountPage(mount);
    if (after) mountButton(after);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
