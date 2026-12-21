#!/usr/bin/env python3
"""Esc keeps what was drawn (21 Dec 2026).

Before: pressing Esc while drawing a polyline (also the Cancel button, the Select tool, or starting another command)
threw away every segment drawn so far, because the polyline is only added to the drawing on Enter or C.
After: Esc ends the command and keeps the polyline drawn so far (2 or more points), as AutoCAD does. Undo takes it
back in one step. The Line command already kept its segments (each one is added as it is drawn); it is unchanged.

Run after a new editor build is copied to cad/app/, BEFORE tools/make_headers.py:

    python3 tools/patch_esc_keeps_drawing.py [path/to/index.html]

A build that already has stopTool is left alone. Every replacement must match exactly once, otherwise nothing is
written. The lasting fix is to make the same changes in the editor source; then this script is no longer needed.
"""
import pathlib, sys

page = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent / 'cad' / 'app' / 'index.html'
src = page.read_text(encoding='utf-8')
if 'function stopTool(' in src:
    print(f'{page}: stopTool is already there, nothing to do')
    sys.exit(0)
out, done = src, []


def rep(old, new, name):
    global out
    n = out.count(old)
    if n != 1:
        sys.exit(f'{page}: patch "{name}": expected 1 match, found {n}; nothing written')
    out = out.replace(old, new)
    done.append(name)


# a command stopped from outside (Esc, Cancel, Select, another command) keeps the polyline drawn so far
rep("function endTool(){T=null;cursor.snap=null;refreshPrompt();req();}",
    """function endTool(){T=null;cursor.snap=null;refreshPrompt();req();}
/* Stops the running command from outside (Esc, Cancel, the Select tool, another command) and keeps what was drawn:
   a polyline with 2 or more points is added as an open polyline, as Enter would. Line segments are already in. */
function stopTool(){
  const t=T;
  if(t&&t.name==='pline'&&!t.selecting&&t.pts.length>1){
    add(mk('pline',S.cur,{pts:t.pts.map(p=>P(p.x,p.y)),closed:false}));
    log('Polyline kept ('+t.pts.length+' points). Undo takes it back.');
  }
  endTool();
}""",
    'stopTool')

rep("function escapeAll(){drag=null;closeTextEdit(false);closeComment();if(T)endTool();",
    "function escapeAll(){drag=null;closeTextEdit(false);closeComment();if(T)stopTool();",
    'Esc')

rep("  T=null;S.measure=null;lastCmd=name;\n",
    "  if(T)stopTool();T=null;S.measure=null;lastCmd=name;\n",
    'another command')

page.write_text(out, encoding='utf-8')
print(f'{page}: ' + ', '.join(done))
