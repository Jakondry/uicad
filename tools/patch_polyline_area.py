#!/usr/bin/env python3
"""Area of a polyline in the Properties panel (21 Dec 2026).

Before: Properties showed Area only for a polyline whose Closed box was ticked. A shape drawn with the Polyline
command and finished with Enter (also when the last point was snapped back onto the first one) is an open polyline,
so it showed Length but no Area, and the only way to see it was the AA (Area) command.
After:
- One polyline with 3 or more vertices always shows its Area. When the polyline is open and its last point is not on
  its first one, the row is called "Area (if closed)": the area enclosed by the shape plus the closing segment, as
  the Area command and AutoCAD's Properties give it. A polyline that ends on its first point shows plain "Area".
- Several selected objects show "Total area" (the sum of every selected closed shape: polylines as above, circles,
  hatches) beside "Total length", when at least one of them has an area.
The CSV export is unchanged: its Area column stays empty for an open polyline.

Run after a new editor build is copied to cad/app/, BEFORE tools/make_headers.py:

    python3 tools/patch_polyline_area.py [path/to/index.html]

A build that already has plineArea is left alone. Every replacement must match exactly once, otherwise nothing is
written. The lasting fix is to make the same changes in the editor source; then this script is no longer needed.
"""
import pathlib, sys

page = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent / 'cad' / 'app' / 'index.html'
src = page.read_text(encoding='utf-8')
if 'function plineArea(' in src:
    print(f'{page}: plineArea is already there, nothing to do')
    sys.exit(0)
out, done = src, []


def rep(old, new, name):
    global out
    n = out.count(old)
    if n != 1:
        sys.exit(f'{page}: patch "{name}": expected 1 match, found {n}; nothing written')
    out = out.replace(old, new)
    done.append(name)


rep("""/* ---------- properties ---------- */
const TYPE_NAME=""",
    """/* ---------- properties ---------- */
/* the area a polyline encloses, open or closed: an open one is closed by a straight segment from its last point back
   to its first (the bulge stored on its last point belongs to no segment). null below 3 vertices.
   ends: the open polyline's last point lies on its first one, so the shape is closed in fact */
function plineArea(e){
  if(e.type!=='pline'||e.pts.length<3)return null;
  if(e.closed)return {a:entArea(e),open:false};
  const n=e.pts.length,a=e.pts[0],z=e.pts[n-1],pts=e.pts.slice(0,n-1).concat([P(z.x,z.y)]),x=bbox(e),tol=1e-9*Math.max(1,x.x1-x.x0,x.y1-x.y0);
  return {a:Math.abs(polyArea(pts)),open:dist(a,z)>tol};
}
/* the area shown in Properties for a selected object, or null */
const propArea=e=>{if(e.type==='pline'){const r=plineArea(e);return r?r.a:null;}return e.type==='circle'||e.type==='hatch'?entArea(e):null;};
const TYPE_NAME=""",
    'plineArea')

rep("""ro('Length',fmt(entLength(e)));if(e.closed)ro('Area',fmt(entArea(e)));break;""",
    """ro('Length',fmt(entLength(e)));{const A=plineArea(e);if(A)ro(A.open?'Area (if closed)':'Area',fmt(A.a));}break;""",
    'polyline area row')

rep("""const tot=sel.reduce((a,k)=>a+(k.type==='dim'?0:entLength(k)),0);
    head=`<span class="k">Selected</span><span class="v">${sel.length} objects: ${esc(Object.entries(kinds).map(([k,v])=>v+' '+k).join(', '))}</span><span class="k">Total length</span><span class="v">${fmt(tot)}</span>`;}""",
    """const tot=sel.reduce((a,k)=>a+(k.type==='dim'?0:entLength(k)),0),ar=sel.map(propArea).filter(v=>v!=null);
    head=`<span class="k">Selected</span><span class="v">${sel.length} objects: ${esc(Object.entries(kinds).map(([k,v])=>v+' '+k).join(', '))}</span><span class="k">Total length</span><span class="v">${fmt(tot)}</span>`+
      (ar.length?`<span class="k">Total area</span><span class="v">${fmt(ar.reduce((s,v)=>s+v,0))}</span>`:'');}""",
    'total area')

page.write_text(out, encoding='utf-8')
print(f'{page}: ' + ', '.join(done))
