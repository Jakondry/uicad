#!/usr/bin/env python3
"""Undo inside a running command (7 Dec 2026).

Before: Ctrl+Z, the Undo button and a typed U during a command went to the drawing's history, so while a
polyline was being drawn they brought back the previous state of the drawing and left the wrong point in place.
After: they take back the last step of the running command (function undoStep in the editor).

Run after a new editor build is copied to cad/app/, BEFORE tools/add_feedback.py:

    python3 tools/patch_undo_step.py [path/to/index.html]

A build whose source already has undoStep is left alone. Every replacement must match exactly once,
otherwise nothing is written. The lasting fix is to make the same changes in src/app.js and
src/template.html of the editor source; then this script is no longer needed.
"""
import pathlib, sys

page = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent / 'cad' / 'app' / 'index.html'
src = page.read_text(encoding='utf-8')
if 'function undoStep(' in src:
    print(f'{page}: undoStep is already there, nothing to do')
    sys.exit(0)
out, done = src, []


def rep(old, new, name):
    global out
    n = out.count(old)
    if n != 1:
        sys.exit(f'{page}: patch "{name}": expected 1 match, found {n}; nothing written')
    out = out.replace(old, new)
    done.append(name)


# every history step remembers the running command that made it
rep("while(hist.length>cap)hist.shift();hi=hist.length-1;",
    "while(hist.length>cap)hist.shift();hi=hist.length-1;hist[hi].by=T;   /* the running command that made this step, for undoStep */",
    'commit')

rep("function redo(){exitVp(true);if(hi<hist.length-1){hi++;restore(hist[hi]);}else log('Nothing to redo.');}\n",
    r"""function redo(){exitVp(true);if(hi<hist.length-1){hi++;restore(hist[hi]);}else log('Nothing to redo.');}
/* Undo while a command is running takes back the last step of that command and leaves the rest of the drawing alone:
   the last point of a polyline, the last segment of a line, the last copy, a picked object. With nothing left to take
   back it stops the command; only the next Undo goes on to the history of the drawing. */
function undoStep(){
  const t=T;if(!t||t.name==='pan')return undo();
  let did=true;
  if(t.ent)t.ent=null;else if(t.e1)t.e1=null;                               /* an object picked for an offset, a fillet or a radius dimension */
  else if(!t.selecting&&t.def.opt&&t.def.opt(t,'U')){}                      /* line and polyline: the same as typing U */
  else if(hi>0&&hist[hi].by===t){const sel=new Set(S.sel);undo();T=t;       /* a finished step of this command: a copy, a point, a trim */
    for(const e of S.ents)if(sel.has(e.id))S.sel.add(e.id);renderProps();}  /* the objects the command works on stay selected */
  else if(t.pts.length){t.pts.pop();t.text=false;}                          /* a point given so far */
  else did=false;
  if(did){cursor.snap=null;refreshPrompt();recalcPt();req();return true;}
  endTool();log('Command stopped. Nothing in the drawing was changed. Undo once more takes back the last change.');return false;
}
""", 'undoStep')

# the four ways to ask for Undo
rep("if(k==='z'){ev.preventDefault();ev.shiftKey?redo():undo();}", "if(k==='z'){ev.preventDefault();ev.shiftKey?redo():undoStep();}", 'Ctrl+Z')
rep("$('bUndo').onclick=undo;", "$('bUndo').onclick=()=>undoStep();", 'Undo button')
rep("$('tfUndo').onclick=()=>undo();", "$('tfUndo').onclick=()=>undoStep();", 'touch Undo button')
rep("undo:{instant:undo},", "undo:{instant(){undoStep();}},", 'typed U')

# help
rep("<tr><td>Ctrl+Z / Y</td><td>Undo, redo</td></tr>",
    "<tr><td>Ctrl+Z / Y</td><td>Undo, redo. During a command, undo takes back its last point or step</td></tr>", 'help')
rep("<tr><td>Ctrl+Z</td><td>Undo</td></tr>",
    "<tr><td>Ctrl+Z</td><td>Undo. During a command it takes back the last point or step of that command; with nothing left to take back it stops the command</td></tr>",
    'shortcuts')

page.write_text(out, encoding='utf-8', newline='')
print(f'{page}: patched ({", ".join(done)})')
