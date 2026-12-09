#!/usr/bin/env python3
"""Opening DWG and DXF files from a phone (9 Dec 2026).

Before: on an iPhone or iPad the Open file box asked for .dwg/.dxf by extension. iOS has no file type for those
extensions, so it showed the drawings greyed out and they could not be picked (Android had the same problem and was
already fixed in the build). A drawing picked in the Attach PDF / image box was refused with "it is not a PDF, PNG
or JPG file".
After: on Android, iPhone, iPod and iPad (an iPad may call itself a Mac; it is told apart by touch) the Open file box
lists every file; the first bytes of the file, not its name, decide what it is, as before. A drawing picked in the
picture box is opened as a drawing.

Run after a new editor build is copied to cad/app/, BEFORE tools/make_headers.py:

    python3 tools/patch_phone_open.py [path/to/index.html]

A build that already has isDrawing is left alone. Every replacement must match exactly once, otherwise nothing is
written. The lasting fix is to make the same changes in the editor source; then this script is no longer needed.
"""
import pathlib, sys

page = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent / 'cad' / 'app' / 'index.html'
src = page.read_text(encoding='utf-8')
if 'function isDrawing(' in src:
    print(f'{page}: isDrawing is already there, nothing to do')
    sys.exit(0)
out, done = src, []


def rep(old, new, name):
    global out
    n = out.count(old)
    if n != 1:
        sys.exit(f'{page}: patch "{name}": expected 1 match, found {n}; nothing written')
    out = out.replace(old, new)
    done.append(name)


rep("""  /* Android greys out drawings whose type it does not know when the file box asks for extensions */
  if(/Android/i.test(navigator.userAgent))$('fileIn').removeAttribute('accept');}""",
    """  /* Phones and tablets grey out drawings whose type they do not know when the file box asks for extensions:
     Android does, and iPhone and iPad do too, since they have no file type for .dwg or .dxf. There the box lists
     every file, and the bytes, not the name, say what the file is. An iPad can call itself a Mac, so touch decides. */
  const ua=navigator.userAgent;
  if(/Android|iPhone|iPad|iPod/i.test(ua)||(/Macintosh/.test(ua)&&navigator.maxTouchPoints>1))$('fileIn').removeAttribute('accept');}""",
    'open box on phones')

rep("""    const bytes=new Uint8Array(await f.arrayBuffer()),kind=picKind(bytes),isPdf=kind==='pdf';checkPic(bytes,kind);""",
    """    const bytes=new Uint8Array(await f.arrayBuffer()),kind=picKind(bytes),isPdf=kind==='pdf';
    /* a drawing picked in the picture box (easy on a phone, where the boxes list every file) is opened as a drawing */
    if(!kind&&isDrawing(bytes,f.name)){log('"'+f.name+'" is a drawing, not a picture, so it is opened as a drawing.');return openFile(f);}
    checkPic(bytes,kind);""",
    'drawing in the picture box')

rep("const isPic=f=>",
    r"""/* DWG (AC10xx), DXF (text or binary), a UI-CAD file (JSON, or packed with gzip): by its first bytes or, failing that, its name */
function isDrawing(b,name){const h=new TextDecoder('latin1').decode(b.subarray(0,32)).replace(/^\xef\xbb\xbf/,'');
  return /^AC(1\.|2\.|10)\d\d/.test(h)||/^AutoCAD Binary DXF/.test(h)||/^\s*0\s*\r?\n\s*(SECTION|EOF)/.test(h)||/^\s*999\s*\r?\n/.test(h)||/^\s*\{/.test(h)||(b[0]===0x1f&&b[1]===0x8b)||/\.(dwg|dxf|draftline|json)$/i.test(name||'');}
const isPic=f=>""",
    'isDrawing')

page.write_text(out, encoding='utf-8')
print(f'{page}: patched ' + ', '.join(done))
