#!/usr/bin/env python3
r"""Privacy and file-safety changes to the UI-CAD editor (8 Dec 2026), made on the built file.

Run after a new editor build is copied to cad/app/, after tools/patch_undo_step.py and BEFORE tools/add_feedback.py:

    python3 tools/patch_hardening.py [path/to/index.html]

What it changes (the lasting fix is to make the same changes in src/core.js, src/app.js and src/template.html):

1. Recovery copies. The editor no longer shows a stored drawing on its own. When a copy exists it asks first:
   Restore, Start blank, or Delete. A copy of a drawing with unsaved changes is never overwritten by another
   drawing (each drawing gets a slot of its own). The status bar has a "Recovery copy" button: switch the copies
   off (nothing about the drawing is stored), restore one, delete one, delete all. Copies written by earlier
   builds (keys doc, ents:i, blk:..., asset:... and localStorage draftline.doc) are listed and can be restored.
2. Fonts come from this site (cad/app/fonts/), not from Google Fonts: the editor makes no request to another host.
3. Every drawing from outside (UI-CAD file, DWG/DXF after conversion, recovery copy, clipboard) is checked before
   it replaces the drawing on screen; a refused or failed file leaves the drawing as it was. Limits on file size,
   unpacked size, picture dimensions, object counts, block arrays and blocks inside blocks.
4. Text from a file is always written into the page as text (five places printed values without escaping).
5. PDF.js 3.11.174 is called with isEvalSupported:false (the published workaround for CVE-2024-4367).
6. CSV: a text cell that a spreadsheet would read as a formula gets a leading apostrophe; numbers are unchanged.

A build that already has these changes is left alone. Every replacement must match exactly once, otherwise
nothing is written.
"""
import pathlib, sys

page = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent / 'cad' / 'app' / 'index.html'
src = page.read_text(encoding='utf-8')
if 'function checkDoc(' in src:
    print(f'{page}: the hardening changes are already there, nothing to do')
    sys.exit(0)
if 'function undoStep(' not in src:
    sys.exit(f'{page}: run tools/patch_undo_step.py first')
out, done = src, []


def rep(old, new, name):
    global out
    n = out.count(old)
    if n != 1:
        sys.exit(f'{page}: patch "{name}": expected 1 match, found {n}; nothing written')
    out = out.replace(old, new)
    done.append(name)


def span(start, end, new, name):
    """Replace everything from the one place `start` begins to the end of the one `end` after it."""
    global out
    if out.count(start) != 1 or out.count(end) != 1:
        sys.exit(f'{page}: patch "{name}": markers found {out.count(start)} and {out.count(end)} times; nothing written')
    a, b = out.index(start), out.index(end)
    if b < a:
        sys.exit(f'{page}: patch "{name}": markers are in the wrong order; nothing written')
    out = out[:a] + new + out[b + len(end):]
    done.append(name)


# ---------------------------------------------------------------- 2. fonts from this site
rep('<title>UI-CAD</title>\n', """<title>UI-CAD</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='6' fill='%230f151c'/%3E%3Cpath d='M7 24 L16 8 L25 24 Z' fill='none' stroke='%23f2a33a' stroke-width='2.4' stroke-linejoin='round'/%3E%3C/svg%3E">
""", 'icon')
rep('''<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&display=swap" rel="stylesheet">
''', '''<link href="fonts/fonts.css" rel="stylesheet">
''', 'fonts')

# ---------------------------------------------------------------- limits (core script: also used inside the file worker)
rep("const P=(x,y)=>({x,y});\n", r"""const P=(x,y)=>({x,y});
/* Practical limits for what is brought in from outside. A file over a limit is refused before it replaces the drawing on screen. */
const LIM={file:300*1048576,unpacked:500*1048576,pic:100*1048576,pdf:200*1048576,imgSide:20000,imgPx:150e6,objects:3e6,expanded:5e7,array:100000,text:20000};
""", 'limits')

rep("nc=Math.max(1,F(r,70,1)),nr=Math.max(1,F(r,71,1)),dc=",
    "nc0=Math.max(1,Math.floor(F(r,70,1))||1),nr0=Math.max(1,Math.floor(F(r,71,1))||1),tooMany=nc0*nr0>LIM.array,nc=tooMany?1:nc0,nr=tooMany?1:nr0,dc=", 'insert array limit')
rep("      for(const a of r.attribs||[]){if(F(a,70)&1)continue;",
    "      if(tooMany)skip('block arrays of more than '+LIM.array+' copies (one copy kept)');\n      for(const a of r.attribs||[]){if(F(a,70)&1)continue;", 'insert array note')
rep("function parseDXF(input,opts){\n  opts=opts||{};const rd=dxfReader(input);", "function parseDXF(input,opts){\n  opts=opts||{};const rd=dxfReader(input);let dxfEnd=false;", 'dxf end flag')
rep("while((r=rd.next())){any=true;", "while((r=rd.next())){any=true;if(r.type==='EOF')dxfEnd=true;", 'dxf end mark')
rep("  if(!any)throw new Error('no drawing data found in this file.');", "  if(!any)throw new Error('no drawing data found in this file.');\n  if(!dxfEnd)throw new Error('the file stops before its end mark (EOF), so a part of the drawing is missing');", 'dxf cut off')
rep("n=Math.max(8,Math.ceil((t2-t1)/(TAU/72))),pts=[];", "n=Math.min(720,Math.max(8,Math.ceil((t2-t1)/(TAU/72)))),pts=[];", 'ellipse limit')

# ---------------------------------------------------------------- 6. CSV
rep(r"""const csvCell=v=>{if(v==null)return '';const s=String(v);return /[",\r\n;]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s;};""",
    r"""/* A cell that starts with = + - @ (or a tab or a line break) is read as a formula by Excel and LibreOffice. Text from the drawing (layer and
   block names, texts) must stay text, so such a cell gets a leading apostrophe. A plain number, such as a coordinate (-4930 or 12.5), is
   written as it is and stays a number. */
const CSV_NUM=/^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;
const csvCell=v=>{if(v==null)return '';let s=String(v);if(/^[=+\-@\t\r\n]/.test(s)&&!CSV_NUM.test(s))s="'"+s;return /[",\r\n;]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s;};""", 'csv cells')

# ---------------------------------------------------------------- 4. text is written as text
rep(r"""const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));""",
    r"""const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));""", 'esc')
rep("""<option value="${k}"${String(S.units)===String(k)?' selected':''}>""", """<option value="${esc(k)}"${String(S.units)===String(k)?' selected':''}>""", 'units option')
rep("""<span class="v">${TYPE_NAME[e.type]} #${e.id}</span>""", """<span class="v">${esc(TYPE_NAME[e.type])} #${esc(e.id)}</span>""", 'object number')
rep("""<option value="${v}"${cur===v?' selected':''}>${(v/100).toFixed(2)}</option>""", """<option value="${esc(v)}"${cur===v?' selected':''}>${esc((v/100).toFixed(2))}</option>""", 'lineweight option')
rep("""const row=(n,a,b)=>`<tr><td>${n}</td><td>${esc(a)}</td><td>${esc(b)}</td></tr>`;""", """const row=(n,a,b)=>`<tr><td>${esc(n)}</td><td>${esc(a)}</td><td>${esc(b)}</td></tr>`;""", 'import summary count')
rep("""<span class="cmn">${c.n}</span>""", """<span class="cmn">${esc(c.n)}</span>""", 'comment number')

# ---------------------------------------------------------------- 3. checking a drawing before it is loaded
rep("function load(json){\n  const d=typeof json==='string'?JSON.parse(json):json;\n", r"""/* ---------- checking a drawing before it replaces the one on screen ----------
   Every drawing that comes from outside the running page passes here first: a UI-CAD file, a DWG or DXF after conversion, a recovery copy,
   objects pasted from the clipboard. checkDoc throws when the data is not a drawing or is over a limit; nothing on screen has changed then.
   What would break the editor is repaired or left out and counted (docNote tells the user). */
const DOC_OK=new WeakMap(),ENT_TYPES=new Set(['line','pline','circle','arc','text','dim','point','hatch','insert','image','viewport']);
const isRec=v=>v!==null&&typeof v==='object'&&!Array.isArray(v),finN=v=>typeof v==='number'&&isFinite(v);
const cutStr=(v,n)=>String(v==null?'':v).slice(0,n||255);
const okPt=p=>isRec(p)&&finN(p.x)&&finN(p.y),okM=m=>isRec(m)&&finN(m.a)&&finN(m.b)&&finN(m.c)&&finN(m.d)&&finN(m.e)&&finN(m.f);
function okEnt(e){
  if(!isRec(e)||typeof e.type!=='string'||!ENT_TYPES.has(e.type))return false;
  if(typeof e.layer!=='string'||!e.layer)e.layer='0';else if(e.layer.length>255)e.layer=e.layer.slice(0,255);
  if(!(Number.isSafeInteger(e.id)&&e.id>0))e.id=0;                                   /* numbered again at the end of checkDoc */
  if(e.lw!=null&&!finN(e.lw))delete e.lw;
  if(e.lts!=null&&!(finN(e.lts)&&e.lts>0))delete e.lts;
  if(e.color!=null&&typeof e.color!=='string')delete e.color;
  if(e.lt!=null&&typeof e.lt!=='string')delete e.lt;
  switch(e.type){
    case 'line':return finN(e.x1)&&finN(e.y1)&&finN(e.x2)&&finN(e.y2);
    case 'dim':if(e.txt!=null)e.txt=cutStr(e.txt,LIM.text);return typeof e.mode==='string'&&finN(e.x1)&&finN(e.y1)&&finN(e.x2)&&finN(e.y2)&&finN(e.h);
    case 'point':return finN(e.x)&&finN(e.y);
    case 'circle':return finN(e.cx)&&finN(e.cy)&&finN(e.r);
    case 'arc':return finN(e.cx)&&finN(e.cy)&&finN(e.r)&&finN(e.a1)&&finN(e.a2);
    case 'pline':return Array.isArray(e.pts)&&e.pts.length>0&&e.pts.every(okPt);
    case 'text':e.s=cutStr(e.s,LIM.text);return finN(e.x)&&finN(e.y)&&finN(e.h);
    case 'hatch':if(e.pat!=null)e.pat=cutStr(e.pat,64);if(e.pdef!=null&&!Array.isArray(e.pdef))delete e.pdef;
      return Array.isArray(e.loops)&&e.loops.every(l=>isRec(l)&&Array.isArray(l.pts)&&l.pts.every(okPt));
    case 'insert':return typeof e.name==='string'&&okM(e.m);
    case 'image':if(e.name!=null)e.name=cutStr(e.name);return typeof e.asset==='string'&&okM(e.m)&&finN(e.w)&&finN(e.h);
    case 'viewport':return finN(e.x)&&finN(e.y)&&finN(e.w)&&finN(e.h)&&finN(e.cx)&&finN(e.cy)&&finN(e.sc);
  }
  return false;
}
function checkDoc(d){
  if(isRec(d)&&DOC_OK.has(d))return d;
  const bad=m=>{throw new Error('it is damaged or is not a drawing ('+m+')');};
  if(!isRec(d))bad('no drawing data');
  for(const k of ['ents','layouts','layers','comments'])if(d[k]!=null&&!Array.isArray(d[k]))bad('"'+k+'" is not a list');
  for(const k of ['blocks','ltypes','assets','set'])if(d[k]!=null&&!isRec(d[k]))bad('"'+k+'" is not a table');
  const st={dropped:0,loose:0,loops:0},used=new Set();
  const clean=list=>{let n=0;for(let i=0;i<list.length;i++){const e=list[i];if(okEnt(e)){used.add(e.layer);if(n!==i)list[n]=e;n++;}}st.dropped+=list.length-n;list.length=n;return list;};
  d.ents=clean(d.ents||[]);
  d.layouts=(d.layouts||[]).filter(isRec);
  for(const l of d.layouts){l.name=cutStr(l.name||'Layout');l.ents=clean(Array.isArray(l.ents)?l.ents:[]);
    for(const k of ['pw','ph','u','txtH','gridStep'])if(l[k]!=null&&!(finN(l[k])&&l[k]>0))delete l[k];
    if(l.mg!=null&&!(Array.isArray(l.mg)&&l.mg.length===4&&l.mg.every(finN)))delete l.mg;
    if(l.cam!=null&&!(isRec(l.cam)&&finN(l.cam.x)&&finN(l.cam.y)&&finN(l.cam.z)&&l.cam.z>0))delete l.cam;}
  /* blocks: each a list of objects under a name of its own */
  const blocks={},own=n=>Object.prototype.hasOwnProperty.call(blocks,n);
  if(d.blocks)for(const n of Object.keys(d.blocks)){const b=d.blocks[n];if(n==='__proto__'||n.length>255||!isRec(b)||!Array.isArray(b.ents)){st.dropped++;continue;}
    if(!finN(b.bx))b.bx=0;if(!finN(b.by))b.by=0;clean(b.ents);blocks[n]=b;}
  d.blocks=blocks;const names=Object.keys(blocks);
  /* a reference to a block that is not in the drawing is left out */
  const cut=(list,gone,key)=>{let n=0;for(let i=0;i<list.length;i++){const e=list[i];if(e.type==='insert'&&gone(e.name)){st[key]++;continue;}if(n!==i)list[n]=e;n++;}list.length=n;};
  const all=[d.ents].concat(d.layouts.map(l=>l.ents));
  for(const l of all)cut(l,n=>!own(n),'loose');for(const n of names)cut(blocks[n].ents,k=>!own(k),'loose');
  /* blocks inside blocks: w[n] is the number of objects block n stands for. A block that contains itself, directly or through others,
     never gets a weight in the first pass; the references that close such a loop are left out. */
  const w=Object.create(null),wait=Object.create(null),par=Object.create(null);
  for(const n of names){const ks=new Set();for(const e of blocks[n].ents)if(e.type==='insert')ks.add(e.name);wait[n]=ks.size;for(const k of ks)(par[k]||(par[k]=[])).push(n);}
  const weigh=n=>{let s=0;for(const e of blocks[n].ents)s+=1+(e.type==='insert'?w[e.name]||0:0);return Math.min(s,1e15);};
  const q=names.filter(n=>!wait[n]);
  while(q.length){const n=q.pop();w[n]=weigh(n);for(const p of par[n]||[])if(--wait[p]===0)q.push(p);}
  const stuck=names.filter(n=>!(n in w));
  if(stuck.length){const inLoop=new Set(stuck);for(const n of stuck)cut(blocks[n].ents,k=>inLoop.has(k),'loops');for(const n of stuck)w[n]=weigh(n);}
  let stored=0,shown=0;for(const l of all){stored+=l.length;for(const e of l)shown+=1+(e.type==='insert'?w[e.name]||0:0);}
  for(const n of names)stored+=blocks[n].ents.length;
  if(stored>LIM.objects)throw new Error('it holds '+stored+' objects; this editor opens drawings of up to '+LIM.objects);
  if(shown>LIM.expanded)throw new Error('its blocks inside blocks stand for more than '+LIM.expanded+' objects, more than this editor can draw');
  /* layers: one of each name, and one for every name the objects use */
  const lays=[],seen=new Set();
  for(const l of d.layers||[]){if(!isRec(l))continue;l.name=cutStr(l.name);if(!l.name||seen.has(l.name))continue;seen.add(l.name);
    if(typeof l.color!=='string'||!/^#[0-9a-fA-F]{6}$/.test(l.color))l.color='#ffffff';l.visible=l.visible!==false;l.locked=!!l.locked;
    if(l.lw!=null&&!finN(l.lw))delete l.lw;if(l.lt!=null&&typeof l.lt!=='string')delete l.lt;lays.push(l);}
  for(const n of used)if(!seen.has(n)){seen.add(n);lays.push({name:n,color:'#ffffff',visible:true,locked:false});}
  d.layers=lays;
  if(d.ltypes){const lt={};for(const k of Object.keys(d.ltypes)){const t=d.ltypes[k];if(k==='__proto__'||!isRec(t)||!Array.isArray(t.pat)||!t.pat.every(finN))continue;t.name=cutStr(t.name||k);t.desc=cutStr(t.desc);lt[k]=t;}d.ltypes=lt;}
  d.comments=(d.comments||[]).filter(isRec);
  for(const c of d.comments){c.text=cutStr(c.text,4000);c.by=cutStr(c.by,40);c.at=cutStr(c.at,40);c.mod=cutStr(c.mod,40);}
  if(d.assets){const as={};for(const id of Object.keys(d.assets)){const a=d.assets[id];if(id==='__proto__'||!isRec(a)||!(a.bytes instanceof Uint8Array)||(a.kind!=='img'&&a.kind!=='pdf'))continue;
      const kind=picKind(a.bytes);if(!kind||(kind==='pdf')!==(a.kind==='pdf'))continue;a.mime=PIC_MIME[kind];a.name=cutStr(a.name);as[id]=a;}d.assets=as;}
  if(d.set){const s=d.set;for(const k of ['gridStep','txtH','ltscale'])if(s[k]!=null&&!(finN(s[k])&&s[k]>0))delete s[k];
    if(s.prec!=null&&!(Number.isInteger(s.prec)&&s.prec>=0&&s.prec<=6))delete s.prec;
    if(s.units!=null&&!(Number.isInteger(s.units)&&s.units>=0&&s.units<=255))s.units=null;
    if(s.orig!=null)s.orig=cutStr(s.orig);}
  d.name=cutStr(d.name||'drawing');if(d.cur!=null)d.cur=cutStr(d.cur);
  if(d.imp!=null){const m=d.imp,counts=o=>isRec(o)&&Object.keys(o).every(k=>finN(o[k]));
    if(!isRec(m)||!counts(m.skipped)||!counts(m.conv)||!Array.isArray(m.xrefs))delete d.imp;else{m.file=cutStr(m.file);m.ver=cutStr(m.ver,40);m.xrefs=m.xrefs.map(x=>cutStr(x));}}
  let top=NEXT_ID-1;const zero=[],scan=l=>{for(const e of l){if(e.id>top)top=e.id;else if(!e.id)zero.push(e);}};
  for(const l of all)scan(l);for(const n of names)scan(blocks[n].ents);for(const e of zero)e.id=++top;
  DOC_OK.set(d,st);return d;
}
function docNote(d){
  const s=DOC_OK.get(d);if(!s)return;const p=[],pl=(n,one,many)=>n+' '+(n===1?one:many);
  if(s.dropped)p.push(pl(s.dropped,'damaged or unknown object was','damaged or unknown objects were')+' left out');
  if(s.loose)p.push(pl(s.loose,'reference to a block that is not in the file was','references to blocks that are not in the file were')+' left out');
  if(s.loops)p.push(pl(s.loops,'block reference that would place a block inside itself was','block references that would place a block inside itself were')+' left out');
  if(p.length)log('Check this drawing: '+p.join('; ')+'.','err');
}
/* objects pasted from the clipboard of another window */
function checkClip(c){
  if(!isRec(c)||!Array.isArray(c.ents)||!okPt(c.base))return null;
  const d=checkDoc({ents:c.ents,blocks:isRec(c.blocks)?c.blocks:{},layers:Array.isArray(c.layers)?c.layers:[]});
  return {id:cutStr(c.id,40),base:{x:c.base.x,y:c.base.y},ents:d.ents,blocks:d.blocks,layers:d.layers.filter(l=>(c.layers||[]).indexOf(l)>=0)};
}
function load(json){
  const d=checkDoc(typeof json==='string'?JSON.parse(json):json);
""", 'checkDoc')

rep("if(j)own=JSON.parse(j);}catch(e){}", "if(j)own=checkClip(JSON.parse(j));}catch(e){own=null;}", 'clipboard check')
rep("for(const n in clip.blocks||{})if(!S.blocks[n]){S.blocks[n]=clip.blocks[n];nb++;}",
    "for(const n in clip.blocks||{})if(!Object.prototype.hasOwnProperty.call(S.blocks,n)){S.blocks[n]=clip.blocks[n];nb++;}", 'paste blocks')

# ---------------------------------------------------------------- 5. PDF.js: no eval
rep("lib.getDocument({data:S.assets[id].bytes.slice()}).promise",
    "lib.getDocument({data:S.assets[id].bytes.slice(),isEvalSupported:false,enableXfa:false,maxImageSize:LIM.imgPx}).promise   /* isEvalSupported:false closes CVE-2024-4367 in PDF.js before 4.2.67 */", 'pdf.js options')

# ---------------------------------------------------------------- 3. opening and attaching files
rep("let busy=false;\nasync function openFile(f){", r"""let busy=false;
const mb=n=>Math.round(n/1048576);
const PIC_MIME={pdf:'application/pdf',png:'image/png',jpg:'image/jpeg'};
/* what a picture or PDF really is, by its first bytes; the file name and the type the browser reports are not trusted */
const picKind=b=>b[0]===0x25&&b[1]===0x50&&b[2]===0x44&&b[3]===0x46?'pdf':b[0]===0x89&&b[1]===0x50&&b[2]===0x4e&&b[3]===0x47?'png':b[0]===0xff&&b[1]===0xd8&&b[2]===0xff?'jpg':'';
/* width and height of a PNG or JPG from its header, without unpacking the picture */
function picSize(b,kind){
  if(kind==='png'){if(b.length<24)return null;const v=new DataView(b.buffer,b.byteOffset,b.byteLength);return {w:v.getUint32(16),h:v.getUint32(20)};}
  let i=2;while(i+9<b.length){if(b[i]!==0xff){i++;continue;}const m=b[i+1];if(m===0xff){i++;continue;}
    if(m>=0xc0&&m<=0xcf&&m!==0xc4&&m!==0xc8&&m!==0xcc)return {h:(b[i+5]<<8)|b[i+6],w:(b[i+7]<<8)|b[i+8]};
    if(m===0xd8||m===0x01||(m>=0xd0&&m<=0xd7)){i+=2;continue;}
    i+=2+((b[i+2]<<8)|b[i+3]);}
  return null;
}
function checkPic(b,kind){
  if(!kind)throw new Error('it is not a PDF, PNG or JPG file');
  const max=kind==='pdf'?LIM.pdf:LIM.pic;if(b.length>max)throw new Error('it is larger than '+mb(max)+' MB');
  if(kind==='pdf')return;
  const s=picSize(b,kind);if(!s||!(s.w>0&&s.h>0))throw new Error('the size of the picture could not be read');
  if(s.w>LIM.imgSide||s.h>LIM.imgSide||s.w*s.h>LIM.imgPx)throw new Error('the picture is '+s.w+' x '+s.h+' pixels; the largest this editor shows is '+LIM.imgSide+' pixels on a side and '+Math.round(LIM.imgPx/1e6)+' megapixels in all');
}
/* the pictures and PDFs inside a UI-CAD file */
function fileAssets(src){
  const out={};if(src==null)return out;if(!isRec(src))throw new Error('this is not a UI-CAD file');
  for(const id of Object.keys(src)){const a=src[id];if(id==='__proto__'||!isRec(a)||typeof a.b64!=='string')continue;
    let bytes;try{bytes=unb64(a.b64);}catch(e){continue;}
    const kind=picKind(bytes);try{checkPic(bytes,kind);}catch(e){throw new Error('a picture or PDF inside it cannot be used: '+e.message);}
    out[id]={kind:kind==='pdf'?'pdf':'img',mime:PIC_MIME[kind],name:cutStr(a.name),bytes};}
  return out;
}
/* unpack a gzip-packed file, stopping at a size limit (a small packed file can unpack to an enormous one) */
async function gunzipCapped(u8,max){
  const r=new Blob([u8]).stream().pipeThrough(new DecompressionStream('gzip')).getReader(),parts=[];let n=0;
  for(;;){const x=await r.read();if(x.done)break;n+=x.value.length;
    if(n>max){try{await r.cancel();}catch(e){}throw new Error('it unpacks to more than '+mb(max)+' MB');}
    parts.push(x.value);}
  const all=new Uint8Array(n);let o=0;for(const p of parts){all.set(p,o);o+=p.length;}return all;
}
async function openFile(f){""", 'file helpers')

rep("    let buf=new Uint8Array(await f.arrayBuffer());\n",
    "    if(f.size>LIM.file)throw new Error('it is '+mb(f.size)+' MB; the largest file this editor opens is '+mb(LIM.file)+' MB');\n    let buf=new Uint8Array(await f.arrayBuffer());\n", 'file size limit')
rep("buf=new Uint8Array(await new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());if(progEl)progEl.remove();}",
    "buf=await gunzipCapped(buf,LIM.unpacked);if(progEl)progEl.remove();}", 'unpack limit')
span("      const d=JSON.parse(new TextDecoder('utf-8').decode(buf));if(!d||!d.draftline||!d.ents)throw new Error('this is not a UI-CAD file');",
     "S.file={name:f.name.replace(/\\.json$/i,''),kind:'draftline',handle:null};S.savedRev=S.rev;syncName();busy=false;return;}",
     r"""      const d=JSON.parse(new TextDecoder('utf-8').decode(buf));if(!isRec(d)||!d.draftline||!Array.isArray(d.ents))throw new Error('this is not a UI-CAD file');
      /* checked as a whole first; only then does it take the place of the drawing on screen */
      const doc=checkDoc({comments:d.comments||[],ents:d.ents,layouts:d.layouts||[],layers:d.layers,blocks:d.blocks||{},ltypes:d.ltypes||{},assets:fileAssets(d.assets),cur:d.cur,name:f.name.replace(/(\.draftline)?(\.json)?$/i,''),set:d.set});
      await keepCopy();
      setDoc(doc,'Opened '+f.name+': '+doc.ents.length+' objects'+(doc.layouts.length?', '+doc.layouts.length+' layout'+(doc.layouts.length>1?'s':''):'')+(doc.comments.length?', '+doc.comments.length+' review comment'+(doc.comments.length>1?'s':'')+' ('+doc.comments.filter(c=>!c.done).length+' open)':'')+'.');
      docNote(doc);
      S.file={name:f.name.replace(/\.json$/i,''),kind:'draftline',handle:null};S.savedRev=S.rev;syncName();busy=false;return;}""", 'open UI-CAD file')
rep("const d=(await runJob(msg)).doc;setBlocks(d.blocks);", "const d=checkDoc((await runJob(msg)).doc);setBlocks(d.blocks);", 'check converted file')
rep("    setDoc({imp,ents:d.ents,layouts:d.layouts||[],", "    await keepCopy();\n    setDoc({imp,ents:d.ents,layouts:d.layouts||[],", 'keep copy before import')
rep("    S.file={name:f.name,kind:kindOf(f.name),handle:null};S.savedRev=S.rev;syncName();\n  }catch(err){log('Could not open \"'+f.name+'\": '+err.message,'err');}",
    "    docNote(d);\n    S.file={name:f.name,kind:kindOf(f.name),handle:null};S.savedRev=S.rev;syncName();\n"
    "  }catch(err){setBlocks(S.blocks);if(progEl)progEl.remove();   /* the drawing on screen keeps its own blocks */\n"
    "    log('Could not open \"'+f.name+'\": '+String(err&&err.message||err).replace(/\\.$/,'')+'. The drawing on screen was not changed.','err');}", 'failed open')

rep("    const bytes=new Uint8Array(await f.arrayBuffer()),isPdf=bytes[0]===0x25&&bytes[1]===0x50&&bytes[2]===0x44&&bytes[3]===0x46;\n",
    "    if(f.size>Math.max(LIM.pic,LIM.pdf))throw new Error('it is larger than '+mb(Math.max(LIM.pic,LIM.pdf))+' MB');\n"
    "    const bytes=new Uint8Array(await f.arrayBuffer()),kind=picKind(bytes),isPdf=kind==='pdf';checkPic(bytes,kind);\n", 'attach limits')
rep("S.assets[id]={kind:isPdf?'pdf':'img',mime:isPdf?'application/pdf':(f.type||(/\\.png$/i.test(f.name)?'image/png':'image/jpeg')),name:f.name,bytes};",
    "S.assets[id]={kind:isPdf?'pdf':'img',mime:PIC_MIME[kind],name:f.name,bytes};", 'attach type')

# ---------------------------------------------------------------- 1. recovery copies
span("/* ---------- recovery copy, written every 10 seconds when something changed ---------- */",
     "  log('Restored the drawing autosaved at '+new Date(doc.time).toLocaleString()+(doc.unsaved?'. It has changes that were not saved to a file.':'.'));\n  return true;\n}\n",
     r"""/* ---------- recovery copies ----------
   A copy of the drawing on screen is written to this browser's own storage (IndexedDB 'draftline', store 'kv') every 10 seconds when something
   changed, so that work survives a crash or a closed tab. It holds the objects, layers, blocks, review comments, attached pictures and PDFs and
   the file name. It never leaves the device.
   - Nothing stored is shown on its own: when a copy exists the editor asks first (Restore, Start blank, Delete).
   - Each copy has a slot, a prefix shared by its keys. The copy of a drawing with unsaved changes is never overwritten by another drawing:
     opening a file, New, the example and Start blank make the next copy in a new slot, and the earlier one stays until the user deletes it.
   - Slot '' is the layout written by builds before 8 Dec 2026 (keys doc, ents:<i>, blk:<name>:<i>, asset:<id>); later slots are '@<id>/'.
     Slot 'ls' is the small copy older builds kept in localStorage (draftline.doc) when IndexedDB was not available.
   - With recovery copies switched off (AS.off, remembered as uicad.autosave=off) nothing about the drawing is stored, nor the reviewer name. */
const AS={db:null,rev:-1,blk:new Map(),meta:{},chunks:[],assets:new Set(),busy:false,warned:false,fails:0,failed:false,slot:null,time:0,hold:true,off:false,lsKept:false,lsMine:false,lsMove:false};
try{AS.off=localStorage.getItem('uicad.autosave')==='off';}catch(e){}
const CHUNK=8000,breathe=()=>new Promise(r=>setTimeout(r,0));
const openDb=()=>new Promise(res=>{try{const r=indexedDB.open('draftline',1);r.onupgradeneeded=()=>r.result.createObjectStore('kv');r.onsuccess=()=>res(r.result);r.onerror=r.onblocked=()=>res(null);}catch(e){res(null);}});
const kvGet=k=>new Promise((res,rej)=>{const r=AS.db.transaction('kv','readonly').objectStore('kv').get(k);r.onsuccess=()=>res(r.result);r.onerror=()=>rej(r.error);});
const kvWrite=fn=>new Promise((res,rej)=>{const tx=AS.db.transaction('kv','readwrite');fn(tx.objectStore('kv'));tx.oncomplete=()=>res();tx.onerror=tx.onabort=()=>rej(tx.error||new Error('storage error'));});
const kvKeys=()=>new Promise((res,rej)=>{const r=AS.db.transaction('kv','readonly').objectStore('kv').getAllKeys();r.onsuccess=()=>res(r.result);r.onerror=()=>rej(r.error);});
const slotOf=k=>typeof k!=='string'?null:k[0]==='@'&&k.indexOf('/')>1?k.slice(0,k.indexOf('/')+1):'';
const newSlot=()=>'@'+Date.now().toString(36)+Math.floor(Math.random()*46656).toString(36)+'/';
const asReset=()=>{AS.blk=new Map();AS.meta={};AS.chunks=[];AS.assets=new Set();};
const lsDoc=()=>{try{return localStorage.getItem('draftline.doc');}catch(e){return null;}};
function asStatus(){
  const el=$('asave'),b=$('bRec');if(!el||!b)return;
  el.textContent=AS.off?'':AS.failed?'Autosave failed':AS.time?'Autosaved '+new Date(AS.time).toLocaleTimeString():'';
  b.textContent='Recovery copy: '+(AS.off?'off':'on');b.setAttribute('aria-pressed',String(!AS.off));
}
/* Objects are stored in pieces, and only the pieces that changed are written again, so a large drawing costs little after its first copy. */
async function autosaveNow(){
  if(AS.busy||AS.hold||AS.off||S.rev===AS.rev||AS.fails>=3)return;
  if(AS.slot==null&&!AS.lsMine&&!hasContent()){AS.rev=S.rev;return;}                 /* an empty new drawing needs no copy */
  AS.busy=true;const rev=S.rev,used=usedAssets();
  try{
    if(AS.db){
      if(AS.slot==null){AS.slot=newSlot();asReset();}
      const slot=AS.slot,K=k=>slot+k;
      const blocks=Object.assign({},S.blocks),ents=modelEnts().slice(),meta={},lays=saveLayouts();
      for(const n in blocks){const b=blocks[n];
        if(AS.blk.get(n)!==b){const parts=Math.max(1,Math.ceil(b.ents.length/CHUNK));
          for(let i=0;i<parts;i++){await kvWrite(st=>st.put(b.ents.slice(i*CHUNK,(i+1)*CHUNK),K('blk:'+n+':'+i)));if(b.ents.length>1500)await breathe();}
          AS.blk.set(n,b);AS.meta[n]={bx:b.bx||0,by:b.by||0,parts};}
        meta[n]=AS.meta[n];}
      for(const n of [...AS.blk.keys()])if(!(n in blocks)){AS.blk.delete(n);delete AS.meta[n];}
      const parts=Math.max(1,Math.ceil(ents.length/CHUNK));
      for(let i=0;i<parts;i++){const cur=ents.slice(i*CHUNK,(i+1)*CHUNK),prev=AS.chunks[i];
        if(prev&&prev.length===cur.length&&cur.every((e,k)=>e===prev[k]))continue;
        await kvWrite(st=>st.put(cur,K('ents:'+i)));AS.chunks[i]=cur;if(parts>1)await breathe();}
      AS.chunks.length=parts;const time=Date.now();
      await kvWrite(st=>{
        st.put({v:3,rev,time,n:ents.length,comments:S.comments,name:S.name,layers:S.layers,ltypes:S.ltypes,cur:S.cur,set:modelSet(),layouts:lays,entParts:parts,blocks:meta,assetIds:used,
          file:S.file?{name:S.file.name,kind:S.file.kind}:null,unsaved:rev!==S.savedRev},K('doc'));
        for(const id of used)if(!AS.assets.has(id)&&S.assets[id])st.put(S.assets[id],K('asset:'+id));});
      for(const id of used)AS.assets.add(id);AS.time=time;
      if(AS.lsMove){AS.lsMove=false;try{localStorage.removeItem('draftline.doc');}catch(e){}}}     /* a small old copy that was restored now lives here */
    else{if(AS.lsKept)throw new Error('this browser has room for one recovery copy only, and an earlier one is kept. Delete it under "Recovery copy" to keep a copy of this drawing');
      if(S.weight>30000||used.length)throw new Error('this browser gives the page no storage for a drawing this size');
      const j=ser();if(j.length>4e6)throw new Error('the drawing is too large for this browser storage');localStorage.setItem('draftline.doc',j);AS.lsMine=true;AS.time=Date.now();}
    AS.fails=0;AS.failed=false;
  }catch(e){AS.fails++;AS.failed=true;AS.chunks=[];
    if(!AS.warned){AS.warned=true;log('The recovery copy could not be written: '+(e&&e.message||e)+'. Save to a file regularly.','err');}}
  AS.rev=rev;AS.busy=false;asStatus();
}
setInterval(autosaveNow,10000);
document.addEventListener('visibilitychange',()=>{if(document.hidden)autosaveNow();});
/* Called before another drawing takes the place of the one on screen. When that one has changes that are not saved to a file, its recovery
   copy is brought up to date and then left alone: the next drawing gets a slot of its own. */
async function keepCopy(){
  if(AS.hold||AS.off)return;
  if(!(S.rev!==S.savedRev&&hasContent()))return;          /* saved to a file, or empty: its copy may be replaced */
  while(AS.busy)await breathe();
  AS.fails=0;await autosaveNow();
  if(!AS.db){if(lsDoc())AS.lsKept=true;AS.lsMine=false;return;}
  if(AS.slot!=null){AS.slot=null;AS.time=0;asReset();}
}
/* the copies in this browser, newest first: when each was written and whether it had unsaved changes. Nothing of their content is read out. */
async function listCopies(){
  const list=[];
  if(AS.db){let keys=[];try{keys=await kvKeys();}catch(e){}
    const slots=new Set();for(const k of keys){const s=slotOf(k);if(s!=null&&k===s+'doc')slots.add(s);}
    for(const s of slots){try{const doc=await kvGet(s+'doc');if(!isRec(doc)||!(doc.entParts||doc.ents))continue;
      let has=(Array.isArray(doc.comments)&&doc.comments.length>0)||(Array.isArray(doc.layouts)&&doc.layouts.some(l=>l&&l.ents&&l.ents.length>0));
      if(!has){if(typeof doc.n==='number')has=doc.n>0;else if(Array.isArray(doc.ents))has=doc.ents.length>0;else{const c=await kvGet(s+'ents:0');has=!!(c&&c.length);}}
      if(has)list.push({slot:s,time:+doc.time||0,unsaved:!!doc.unsaved,cur:s===AS.slot});}catch(e){}}}
  const ls=lsDoc();if(ls&&ls.length>2)list.push({slot:'ls',time:0,unsaved:true,cur:AS.lsMine});
  return list.sort((a,b)=>b.time-a.time);
}
/* read one copy and check it; nothing on screen has changed when this throws */
async function readCopy(slot){
  if(slot==='ls'){const t=lsDoc();if(!t)throw new Error('the copy is no longer there');return {d:checkDoc(JSON.parse(t)),doc:{unsaved:true,time:0},meta:{},chunks:[],ids:[]};}
  const g=k=>kvGet(slot+k),miss=()=>{throw new Error('a part of the copy is missing');},doc=await g('doc');
  if(!isRec(doc)||!(doc.entParts||doc.ents))throw new Error('the copy is no longer there');
  const meta=isRec(doc.blocks)?doc.blocks:{},names=Object.keys(meta),blocks={},assets={},chunks=[],ids=[];let ents=Array.isArray(doc.ents)?doc.ents:null;
  if(names.length>20)progress('Bringing back the drawing ...');
  if(!ents){ents=[];for(let i=0;i<doc.entParts;i++){const c=await g('ents:'+i);if(!Array.isArray(c))miss();chunks.push(c.length);for(const e of c)ents.push(e);}}
  for(const n of names){const m=meta[n],be=[];if(n==='__proto__'||!isRec(m))continue;for(let i=0;i<m.parts;i++){const c=await g('blk:'+n+':'+i);if(!Array.isArray(c))miss();for(const e of c)be.push(e);}blocks[n]={bx:m.bx,by:m.by,ents:be};}
  for(const id of Array.isArray(doc.assetIds)?doc.assetIds:[]){const A=await g('asset:'+id);if(A){assets[id]=A;ids.push(id);}}
  const d=checkDoc({comments:doc.comments||[],ents,layouts:doc.layouts||[],layers:doc.layers,blocks,ltypes:doc.ltypes,assets,cur:doc.cur,name:doc.name,set:doc.set});
  return {d,doc,meta,chunks,ids};
}
/* put a copy on screen. During a session (from the Recovery copy box) the drawing it replaces stays one Undo away and keeps its own copy. */
async function restoreCopy(slot,inSession){
  let r;try{r=await readCopy(slot);}finally{if(progEl)progEl.remove();}
  if(inSession){escapeAll();await keepCopy();}
  const note=DOC_OK.get(r.d)||{},doc=r.doc;
  load(r.d);if(inSession){commit();zoomExtents();}
  asReset();AS.slot=slot==='ls'?null:slot;AS.lsMine=slot==='ls'&&!AS.db;AS.lsMove=slot==='ls'&&!!AS.db;if(AS.lsMine)AS.lsKept=false;
  const whole=slot!=='ls'&&!(note.dropped||note.loose||note.loops);      /* a copy that had to be repaired is left exactly as it is stored */
  if(whole){      /* what is already stored need not be written again */
    for(const n in r.meta)if(Object.prototype.hasOwnProperty.call(S.blocks,n)){AS.blk.set(n,S.blocks[n]);AS.meta[n]=r.meta[n];}
    let o=0;AS.chunks=r.chunks.map(len=>{const c=S.ents.slice(o,o+len);o+=len;return c;});for(const id of r.ids)AS.assets.add(id);}
  else if(slot!=='ls')AS.slot=null;                                      /* the repaired drawing gets a slot of its own when it changes */
  const fn=isRec(doc.file)?cutStr(doc.file.name):'';
  S.file=fn?{name:fn,kind:['dwg','dxf','draftline'].indexOf(doc.file.kind)>=0?doc.file.kind:kindOf(fn),handle:null}:null;
  S.savedRev=doc.unsaved?-1:S.rev;AS.rev=AS.lsMove?-1:S.rev;AS.time=+doc.time||0;AS.fails=0;AS.failed=false;syncName();asStatus();
  if(whole){try{const meta=r.meta,keys=(await kvKeys()).filter(k=>slotOf(k)===slot).map(k=>k.slice(slot.length));
    const stale=keys.filter(k=>{
      if(k.startsWith('asset:'))return !AS.assets.has(k.slice(6));
      if(k.startsWith('ents:'))return +k.slice(5)>=(doc.entParts||0);
      if(k.startsWith('blk:')){const q=k.lastIndexOf(':'),m=meta[k.slice(4,q)];return !m||+k.slice(q+1)>=m.parts;}
      return k==='blocks';});
    if(stale.length)await kvWrite(st=>{for(const k of stale)st.delete(slot+k);});}catch(e){}}
  log('Restored the drawing '+(doc.time?'autosaved at '+new Date(doc.time).toLocaleString():'kept in this browser')+(doc.unsaved?'. It has changes that were not saved to a file.':'.')+(inSession?' Undo brings the previous drawing back.':''),'res');
  docNote(r.d);
}
async function deleteCopy(slot){
  const h=AS.hold;AS.hold=true;
  try{while(AS.busy)await breathe();
    if(slot==='ls'){try{localStorage.removeItem('draftline.doc');}catch(e){}AS.lsKept=false;AS.lsMove=false;if(AS.lsMine){AS.lsMine=false;AS.rev=S.rev;AS.time=0;}return;}
    const keys=(await kvKeys()).filter(k=>slotOf(k)===slot);
    for(let i=0;i<keys.length;i+=400)await kvWrite(st=>{for(const k of keys.slice(i,i+400))st.delete(k);});
    if(slot===AS.slot){AS.slot=null;asReset();AS.rev=S.rev;AS.time=0;}       /* a new copy is written when the drawing changes next */
  }finally{AS.hold=h;asStatus();}
}
/* everything this editor keeps in the browser about drawings: all copies and the reviewer name */
async function deleteAllCopies(){
  const h=AS.hold;AS.hold=true;
  try{while(AS.busy)await breathe();
    if(AS.db)await kvWrite(st=>st.clear());
    try{localStorage.removeItem('draftline.doc');localStorage.removeItem('uicad.reviewer');}catch(e){}
    cmBy='';if($('cmBy'))$('cmBy').value='';
    AS.slot=null;asReset();AS.rev=S.rev;AS.time=0;AS.lsKept=false;AS.lsMine=false;AS.lsMove=false;
  }finally{AS.hold=h;asStatus();}
}
async function setRecovery(on){
  AS.off=!on;try{if(on)localStorage.removeItem('uicad.autosave');else{localStorage.setItem('uicad.autosave','off');localStorage.removeItem('uicad.reviewer');}}catch(e){}
  if(on){AS.fails=0;AS.failed=false;AS.warned=false;AS.rev=-1;}
  else if(AS.slot!=null)await deleteCopy(AS.slot);else if(AS.lsMine)await deleteCopy('ls');
  asStatus();
}
/* ---- the Recovery copy box: asked at the start when a copy exists ('start'), and opened from the status bar ('manage') ---- */
const REC={mode:'',done:null,ask:null,msg:'',example:false,busy:false};   /* ask: the slot whose deletion is being confirmed ('*' = all) */
const mkEl=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;};
const recWhen=t=>t?'Saved '+new Date(t).toLocaleString([], {day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'}):'Saved at an unknown time';
async function renderRec(){
  const start=REC.mode==='start',copies=await listCopies(),list=$('recList'),btns=$('recBtns');
  if(start&&!copies.length){finishRec({blank:true});return;}
  $('recTitle').textContent=start?(copies.length>1?copies.length+' recovery copies are stored in this browser':'A recovery copy is stored in this browser'):'Recovery copies';
  $('recLead').textContent=start?'From an earlier session on this device. Nothing from '+(copies.length>1?'them':'it')+' is shown until you choose. Restore a copy to carry on where you stopped, or start without it: the copy stays here until you delete it.'
    :'While you work, a copy of the drawing is kept in this browser every 10 seconds, with its review comments, pictures, PDFs and file name, so that a crash or a closed tab does not cost your work. It stays on this device and is not uploaded.';
  list.textContent='';
  for(const c of copies){
    const row=mkEl('div','rc'),info=mkEl('span',null,c.cur?'The drawing on screen':recWhen(c.time));
    info.appendChild(mkEl('small',null,c.cur?(c.time?recWhen(c.time).replace('Saved','autosaved'):''):c.unsaved?'has changes that were not saved to a file':'was also saved to a file'));row.appendChild(info);
    if(REC.ask===c.slot){
      row.appendChild(mkEl('span','ask','Delete this copy? It cannot be brought back.'));
      const y=mkEl('button','danger','Yes, delete'),n=mkEl('button',null,'Keep it');y.dataset.del=c.slot;n.dataset.keep='1';row.appendChild(y);row.appendChild(n);
    }else{
      if(!c.cur){const r=mkEl('button',start?'primary':null,'Restore');r.dataset.restore=c.slot;row.appendChild(r);}
      const x=mkEl('button',null,c.cur?'Delete this copy':'Delete');x.dataset.ask=c.slot;row.appendChild(x);}
    list.appendChild(row);}
  if(!copies.length)list.appendChild(mkEl('p','hint',AS.off?'No copy is stored.':'No copy is stored yet. One is written within 10 seconds of the next change.'));
  $('recOn').checked=!AS.off;
  $('recOnNote').textContent=AS.off?'Off: nothing about your drawings is stored in this browser, and the reviewer name is not remembered. If the tab closes or the browser stops, work that was not saved to a file is lost. Save to a file regularly.'
    :'On. Switch it off to work without anything being stored in this browser, for example with a confidential drawing on a shared computer.';
  $('recMsg').textContent=REC.msg;$('recMsg').hidden=!REC.msg;
  btns.textContent='';
  if(REC.ask==='*'){btns.appendChild(mkEl('span','ask','Delete every copy and the reviewer name stored in this browser? This cannot be undone.'));
    const y=mkEl('button','danger','Yes, delete all'),n=mkEl('button',null,'Keep them');y.dataset.del='*';n.dataset.keep='1';btns.appendChild(y);btns.appendChild(n);}
  else{
    if(copies.length>1||!start){const a=mkEl('button','danger','Delete all copies and the reviewer name');a.dataset.ask='*';btns.appendChild(a);}
    const b=mkEl('button',start?null:'primary',start?(REC.example?'Open the example':'Start blank'):'Close');b.dataset.blank='1';btns.appendChild(b);}
  if(navigator.storage&&navigator.storage.estimate&&!start){try{const e=await navigator.storage.estimate();if(e&&e.usage>1048576)$('recMsg').textContent=(REC.msg?REC.msg+' ':'')+'This site uses about '+mb(e.usage)+' MB of browser storage.',$('recMsg').hidden=false;}catch(e){}}
}
function finishRec(v){const dlg=$('recDlg'),done=REC.done;REC.done=null;REC.mode='';REC.ask=null;REC.msg='';if(dlg.open)dlg.close();if(done)done(v||{blank:true});cmdIn.focus();}
function openRec(mode){
  const dlg=$('recDlg');REC.mode=mode;REC.ask=null;REC.msg='';
  return new Promise(res=>{REC.done=res;renderRec().then(()=>{if(REC.mode&&!dlg.open){if(dlg.showModal)dlg.showModal();else dlg.setAttribute('open','');}});});
}
$('recDlg').addEventListener('click',async ev=>{
  const b=ev.target.closest('button');if(!b||REC.busy)return;const d=b.dataset;REC.busy=true;
  try{
    if('keep' in d){REC.ask=null;REC.msg='';await renderRec();}
    else if('ask' in d){REC.ask=d.ask;REC.msg='';await renderRec();}
    else if('del' in d){REC.ask=null;if(d.del==='*'){await deleteAllCopies();REC.msg='All copies and the reviewer name were deleted from this browser.';}
      else{const cur=d.del===AS.slot||(d.del==='ls'&&AS.lsMine);await deleteCopy(d.del);REC.msg=cur&&!AS.off?'The copy was deleted. A new one is written when the drawing changes next; switch recovery copies off below to stop that.':'The copy was deleted.';}
      await renderRec();}
    else if('restore' in d){
      if(REC.mode==='start'){try{await restoreCopy(d.restore,false);finishRec({restored:true});}catch(e){REC.msg='This copy could not be read ('+(e&&e.message||e)+'). It was left as it is; you can delete it or start without it.';await renderRec();}}
      else{try{await restoreCopy(d.restore,true);finishRec({restored:true});}catch(e){REC.msg='This copy could not be read ('+(e&&e.message||e)+'). The drawing on screen was not changed.';await renderRec();}}}
    else if('blank' in d)finishRec({blank:true});
  }finally{REC.busy=false;}
});
$('recOn').addEventListener('change',async ev=>{await setRecovery(ev.target.checked);REC.msg='';await renderRec();});
$('recDlg').addEventListener('cancel',ev=>{ev.preventDefault();if(!REC.busy)finishRec({blank:true});});   /* Esc: start without a copy, or close */
['keydown','keyup','keypress','pointerdown','mousedown','wheel','contextmenu','paste','copy','cut'].forEach(t=>$('recDlg').addEventListener(t,ev=>ev.stopPropagation()));
['dragover','drop'].forEach(t=>$('recDlg').addEventListener(t,ev=>{ev.preventDefault();ev.stopPropagation();}));
$('bRec').onclick=ev=>{ev.currentTarget.blur();if(!REC.mode)openRec('manage');};
""", 'recovery copies')

rep("try{localStorage.setItem('uicad.reviewer',cmBy);}catch(e){}", "try{if(AS.off)localStorage.removeItem('uicad.reviewer');else localStorage.setItem('uicad.reviewer',cmBy);}catch(e){}", 'reviewer name')
rep("function newDrawing(){escapeAll();setDoc(", "async function newDrawing(){escapeAll();await keepCopy();setDoc(", 'New keeps the copy')
rep("function loadExample(){escapeAll();setDoc(", "async function loadExample(){escapeAll();await keepCopy();setDoc(", 'Example keeps the copy')

span("(async function init(){\n  let ok=false;", "  if(document.fonts&&document.fonts.ready)document.fonts.ready.then(invalidate);\n})();",
     r"""(async function init(){
  /* a link ending in ?example opens the example drawing */
  let wantEx=false;try{wantEx=new URLSearchParams(location.search).has('example');}catch(e){}
  if(wantEx){try{history.replaceState(null,'',location.pathname+location.hash);}catch(e){}}
  const blank=()=>({ents:[],layers:[{name:'0',color:'#ffffff',visible:true,locked:false}],blocks:{},ltypes:{},cur:'0',name:'drawing',set:{units:4}});
  const begin=()=>{hist.length=0;hist.push(snapNow());hi=0;S.savedRev=S.rev;AS.rev=S.rev;refreshPrompt();syncName();zoomExtents();};
  let copies=[];try{AS.db=await openDb();copies=await listCopies();}catch(e){}
  if(!copies.length){
    load(sampleDoc());begin();
    log(wantEx?'This is the example: a midship section drawn in millimetres. CSV: points saves its coordinates as midship-section-points.csv.':'Example drawing loaded: midship section, units mm. Press New for an empty sheet.',wantEx?'res':undefined);
  }else{
    /* A drawing from an earlier session is stored here. An empty sheet is shown and nothing is written until the user has chosen. */
    load(blank());begin();asStatus();$('cmBy').value='';                    /* the remembered reviewer name is not shown either until the choice is made */
    REC.example=wantEx;const ans=await openRec('start');$('cmBy').value=cmBy;
    if(ans.restored){const u=S.savedRev,r=AS.rev,same=r===S.rev;hist.length=0;hist.push(snapNow());hi=0;S.savedRev=u;AS.rev=same?S.rev:r;refreshPrompt();syncName();zoomExtents();}
    else{
      if(!AS.db&&lsDoc())AS.lsKept=true;
      if(wantEx){load(sampleDoc());begin();log('This is the example: a midship section drawn in millimetres. CSV: points saves its coordinates as midship-section-points.csv.','res');}
      else log('New empty drawing.'+((await listCopies()).length?' The stored recovery copy is kept: the Recovery copy button in the status bar restores or deletes it.':''));}
  }
  AS.hold=false;asStatus();
  log('Type a command (L, PL, C, O, TR, F, DLI, M ...) or pick a tool. Help lists everything.');
  if(document.fonts&&document.fonts.ready)document.fonts.ready.then(invalidate);
})();""", 'start')

# ---------------------------------------------------------------- markup: the box, the status bar button, the help text
rep('''  <span class="asave" id="asave" title="A recovery copy is kept in this browser every 10 seconds"></span>
</footer>''', '''  <span class="asave" id="asave" title="The last time the recovery copy of this drawing was written in this browser"></span>
  <button class="tg" id="bRec" aria-pressed="true" aria-haspopup="dialog" title="Recovery copies of your drawings in this browser: switch them off, restore one or delete them">Recovery copy: on</button>
</footer>

<dialog class="recdlg" id="recDlg" aria-labelledby="recTitle">
  <h3 id="recTitle">Recovery copies</h3>
  <p id="recLead"></p>
  <div id="recList"></div>
  <div class="recopt"><label><input type="checkbox" id="recOn" checked> Keep a recovery copy of my drawing in this browser</label><p class="hint" id="recOnNote"></p></div>
  <p class="hint" id="recMsg" role="status" hidden></p>
  <div class="row" id="recBtns"></div>
</dialog>''', 'markup')

rep(".asave{margin-left:auto;color:var(--muted);font-family:var(--mono);font-size:11px;white-space:nowrap}",
    """.asave{margin-left:auto;color:var(--muted);font-family:var(--mono);font-size:11px;white-space:nowrap}
dialog.recdlg{width:min(500px,calc(100vw - 24px));max-height:calc(100dvh - 24px);overflow:auto;padding:16px 18px;border:1px solid var(--rule);border-radius:8px;background:var(--panel);color:var(--ink);box-shadow:0 18px 60px rgba(0,0,0,.55)}
dialog.recdlg::backdrop{background:rgba(6,10,14,.78)}
.recdlg h3{margin:0 0 8px;font-size:15px}
.recdlg p{margin:6px 0}
.recdlg .rc{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:8px 0;border-top:1px solid var(--rule)}
.recdlg .rc>span:first-child{flex:1 1 170px}
.recdlg .rc small{display:block;color:var(--muted);font-size:12px}
.recdlg .ask{flex:1 1 100%;color:var(--danger)}
.recdlg .recopt{margin-top:4px;padding-top:10px;border-top:1px solid var(--rule)}
.recdlg .row{display:flex;flex-wrap:wrap;gap:6px;justify-content:flex-end;align-items:center;margin-top:12px}
.recdlg .primary{background:var(--accent);border-color:var(--accent);color:#1a1206;font-weight:600}
.recdlg .danger{border-color:var(--danger);color:var(--danger)}""", 'styles')

rep("A copy for recovery is also kept in this browser every 10 seconds and is brought back when you open UI-CAD again.",
    "A copy for recovery is also kept in this browser every 10 seconds. When you open UI-CAD again it asks whether to restore that copy or start blank; nothing stored is shown before you choose. The Recovery copy button in the status bar switches the copies off, restores one or deletes them.", 'help text')

page.write_text(out, encoding='utf-8', newline='')
print(f'{page}: patched ({len(done)} changes: {", ".join(done)})')
