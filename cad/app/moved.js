/* The editor at its old address, uiproject.kz, after the move to tulbar.com. The Worker sends this script only there
   (worker/routing.js); on every other address it is empty.
   Recovery copies are kept by the browser per address, so the new site cannot see one made here. A visitor without a copy goes
   straight on to tulbar.com. A visitor with one stays, the editor offers to restore it, and a bar says how to take it along.
   Nothing is deleted or sent anywhere. Uses openDb, listCopies and AS of the editor (cad/app/index.html). */
(async function () {
  'use strict';
  if (location.hostname !== 'uiproject.kz') return;
  var NEW = 'https://tulbar.com/cad/app/';
  var nav = performance.getEntriesByType('navigation')[0]; // the editor has already taken ?example off location
  var from; try { from = new URL(nav && nav.name || location.href); } catch (e) { from = location; }
  var target = NEW + from.search + from.hash;
  var copies;
  try {
    var db = AS.db || await openDb();
    if (!db) throw new Error('no storage');
    if (!AS.db) AS.db = db;
    await kvKeys();                       // throws when the storage cannot be read
    copies = (await listCopies()).length;
  } catch (e) { copies = -1; }            // unknown: stay, rather than leave a drawing behind
  if (!copies) { location.replace(target); return; }

  var bar = document.createElement('div');
  bar.id = 'movedBar'; bar.setAttribute('role', 'status');
  bar.style.cssText = 'position:fixed;left:50%;bottom:150px;transform:translateX(-50%);z-index:2147483000;box-sizing:border-box;width:min(640px,calc(100vw - 24px));padding:12px 16px;background:#1f2a36;color:#e8eef4;border:1px solid #f2a33a;border-radius:8px;font:14px/1.45 "IBM Plex Sans",sans-serif;box-shadow:0 8px 30px rgba(0,0,0,.5)';
  var text = document.createElement('span');
  var go = document.createElement('a');
  go.href = target; go.target = '_blank'; go.rel = 'noopener'; go.textContent = 'Open TulCAD at tulbar.com';
  go.style.cssText = 'color:#f2a33a;white-space:nowrap';
  bar.append(text, go);
  // the Recovery box is a modal dialog: the note goes inside it while it is open, so that it can be read and clicked
  var dlg = document.getElementById('recDlg');
  function place() {
    var inside = dlg && dlg.open;
    bar.style.position = inside ? 'static' : 'fixed';
    bar.style.transform = inside ? 'none' : 'translateX(-50%)';
    bar.style.width = inside ? 'auto' : 'min(640px,calc(100vw - 24px))';
    bar.style.boxShadow = inside ? 'none' : '0 8px 30px rgba(0,0,0,.5)';
    text.textContent = 'UI-CAD is now TulCAD at tulbar.com. ' + (inside
      ? 'This browser keeps a recovery copy of your drawing under the old address. To take it along: press Restore, then Save as, and open the saved file at the new address. '
      : 'To take a drawing along: press Save as, and open the saved file at the new address. ');
    (inside ? dlg : document.body).append(bar);
  }
  place();
  if (dlg) new MutationObserver(place).observe(dlg, { attributes: true, attributeFilter: ['open'] });
})();
