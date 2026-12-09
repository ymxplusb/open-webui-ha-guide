# Runbook tab (OP #1079): every step's commands in rebuild order (phases from s00_order._ORDER), with a
# variables form whose values replace the lab values inside the commands, copy buttons and done-checkboxes.
# Exec'd by gen3.py after s00_order.py, so RB (gen1) is complete and _ORDER is defined.
import json as _json
import re as _re

# (group, NAME, lab value, meaning, kind) - kind 'ip' or 'name' decides the match boundary.
RB_VARS = [
    ('Chat stack', 'APP_A_HOST', 'owui-a', 'App node A hostname (runs DB migrations)', 'name'),
    ('Chat stack', 'APP_A_IP', '10.1.0.166', 'App node A IP', 'ip'),
    ('Chat stack', 'APP_B_HOST', 'owui-b', 'App node B hostname', 'name'),
    ('Chat stack', 'APP_B_IP', '10.1.0.167', 'App node B IP', 'ip'),
    ('Chat stack', 'DB_HOST', 'owui-db', 'DB VM hostname (Postgres, Redis, NFS)', 'name'),
    ('Chat stack', 'DB_IP', '10.1.0.168', 'DB VM IP', 'ip'),
    ('Chat stack', 'VIP', '10.1.0.169', 'keepalived virtual IP', 'ip'),
    ('Chat stack', 'NIC', 'ens33', 'NIC name on the VMs (ip -br link)', 'name'),
    ('Chat stack', 'CHAT_FQDN', 'chat.int.example.internal', 'Internal chat name', 'name'),
    ('Chat stack', 'PUBLIC_FQDN', 'chat.example.com', 'Public chat name (Cloudflare)', 'name'),
    ('Chat stack', 'SIDECAR_FQDN', 'owui-sidecars.int.example.internal', 'TLS ingress name on the MCP VM', 'name'),
    ('Chat stack', 'TUNNEL1_IP', '10.1.0.84', 'Cloudflare tunnel connector 1', 'ip'),
    ('Chat stack', 'TUNNEL2_IP', '10.1.0.85', 'Cloudflare tunnel connector 2', 'ip'),
    ('Network and directory', 'SUBNET', '10.1.0.0/24', 'Server subnet', 'ip'),
    ('Network and directory', 'GATEWAY', '10.1.0.1', 'Default gateway', 'ip'),
    ('Network and directory', 'DNS1', '10.1.0.5', 'DNS server / DC 1', 'ip'),
    ('Network and directory', 'DNS2', '10.1.0.16', 'DNS server / DC 2', 'ip'),
    ('Network and directory', 'DOMAIN', 'int.example.internal', 'Internal DNS / AD domain (also inside other names)', 'name'),
    ('Network and directory', 'CA_HOST', '10.1.0.6', 'Internal CA host', 'ip'),
    ('Network and directory', 'ADMIN_WS_IP', '10.1.2.198', 'Admin workstation', 'ip'),
    ('MCP VM', 'MCP_VM', 'ollama-1', 'MCP VM hostname (lab: ollama-1, which also runs Ollama on its GPUs; was TOOLHOST)', 'name'),
    ('MCP VM', 'MCP_VM_IP', '10.1.0.44', 'MCP VM IP (= SIDECAR_IP; lab: also the Ollama GPU host and the old chat host; was TOOLHOST_IP)', 'ip'),
    ('MCP VM', 'KALI_HOST', 'kali-1', 'Kali tool VM hostname', 'name'),
    ('MCP VM', 'KALI_IP', '10.1.0.23', 'Kali tool VM IP', 'ip'),
    ('MCP VM', 'BURP_IP', '10.1.0.17', 'Burp Suite workstation', 'ip'),
    ('MCP VM', 'GB10_1_IP', '10.1.2.220', 'GPU node 1 (Ollama)', 'ip'),
    ('MCP VM', 'GB10_2_IP', '10.1.2.221', 'GPU node 2 (Ollama)', 'ip'),
    ('Data lake', 'CHDL_HOST', 'chdl-1', 'ClickHouse VM hostname', 'name'),
    ('Data lake', 'CHDL_IP', '10.1.0.170', 'ClickHouse VM IP', 'ip'),
    ('Data lake', 'LAKE_INT_FQDN', 'lake.int.example.internal', 'Lake internal name', 'name'),
    ('Data lake', 'LAKE_PUBLIC_FQDN', 'lake.example.com', 'Lake public name', 'name'),
    ('Data lake', 'KAFKA1_IP', '10.1.0.121', 'Kafka broker 1', 'ip'),
    ('Data lake', 'KAFKA2_IP', '10.1.0.122', 'Kafka broker 2', 'ip'),
    ('Data lake', 'KAFKA3_IP', '10.1.0.123', 'Kafka broker 3', 'ip'),
    ('Data lake', 'NIFI1_IP', '10.1.0.105', 'NiFi node 1', 'ip'),
    ('Data lake', 'NIFI2_IP', '10.1.0.106', 'NiFi node 2', 'ip'),
    ('Data lake', 'WAZUH_IP', '10.1.0.160', 'Wazuh manager', 'ip'),
    ('Operations', 'PROM_IP', '10.1.0.80', 'Prometheus / Grafana host', 'ip'),
    ('Operations', 'GRAYLOG_IP', '10.1.0.12', 'Graylog', 'ip'),
    ('Operations', 'ARIA_IP', '10.1.0.11', 'Aria Log Insight', 'ip'),
    ('Operations', 'SCANNER_IP', '10.1.0.82', 'Vulnerability scanner', 'ip'),
    ('Operations', 'BACKUP_IP', '10.1.0.4', 'Off-host backup target', 'ip'),
]

_FILE_RE = _re.compile(r'^(?:\d+\.\s+)?(/[^\s(]+[^\s(/])\s+\(([^)]*)\)\s*(.*)$')
_NO_CONVERT = ('append', 'change', ' and ', 'excerpt', 'section', 'add ', 'merge', 'insert')


def _as_file_cmd(label, text):
    """'/etc/x  (root:root 0644)' + contents -> a paste-ready sudo tee block; None if the label is not a whole file."""
    if not label:
        return None
    m = _FILE_RE.match(label.strip())
    if not m:
        return None
    path, inside, rest = m.groups()
    if any(k in label.lower() for k in _NO_CONVERT) or '*' in path or 'OWUI_EOF' in text:
        return None
    mode = _re.search(r'\b(0?[0-7]{3,4})\b', inside)
    owner = _re.search(r'\b([a-z_][\w-]*(?::[a-z_][\w-]*)?)\b(?=[\s,]+0?[0-7]{3})', inside)
    lines = [f'sudo install -d "$(dirname {path})"',
             f"sudo tee {path} >/dev/null <<'OWUI_EOF'", text, 'OWUI_EOF']
    if owner:
        lines.append(f'sudo chown {owner.group(1)} {path}')
    if mode:
        lines.append(f'sudo chmod {mode.group(1)} {path}')
    return '\n'.join(lines)


_rb_blocks = []


def _rb_block(label, text):
    conv = _as_file_cmd(label, text)
    i = len(_rb_blocks)
    _rb_blocks.append({'l': label or '', 't': conv if conv else text, 'f': bool(conv)})
    return f'<div class="rbb" data-i="{i}"></div>'


_rb_by_sec = {}
for _it in RB:
    if _it['k'] != 'sec':
        _rb_by_sec.setdefault(_it['sec'], []).append(_it)
_rb_titles = {num: (sid, title) for sid, num, title in TOC}

_rb_out = []
_rb_nav = []
_rb_side = []
_rb_nsteps = 0
for _pi, (_ph, _secs, _pnote) in enumerate(_ORDER):
    _pid = f'rbp-{_pi}'
    _body = []
    _side_secs = []
    for _sn in _secs:
        _items = _rb_by_sec.get(_sn, [])
        _sid, _stitle = _rb_titles.get(_sn, ('', ''))
        _cmds = [x for x in _items if x['k'] == 'code' or x['codes']]
        if not _cmds:
            _body.append(f'<p class="rbsec-empty"><b>{_sn} {esc(_stitle)}</b>: no commands (read in the guide). '
                         f'<a href="#{_sid}" class="rbgo">open in guide</a></p>')
            continue
        _side_secs.append(f'<li><a href="#rbs-{_sn}"><span class="n">{_sn}</span><span>{esc(_stitle)}</span></a></li>')
        _body.append(f'<h3 class="rbsec" id="rbs-{_sn}"><span class="pn">{_sn}</span> {esc(_stitle)} <a href="#{_sid}" class="rbgo">guide</a></h3>')
        for _it in _items:
            if _it['k'] == 'code':
                _body.append(f'<div class="rbstep rbloose"><div class="rbh"><span class="rbn">{_sn}</span> commands shown in the section text</div>'
                             + _rb_block(_it['label'], _it['text']) + '</div>')
                continue
            if not _it['codes']:
                continue
            _rb_nsteps += 1
            _key = _it['num']
            _nv = ' <span class="nv">Not yet verified</span>' if _it['nv'] else ''
            _blocks = ''.join(_rb_block(l, t) for l, t in _it['codes'])
            _chk = f'<p class="rbchk"><b>Expect:</b> {_it["check"]}</p>' if _it['check'] else ''
            _multi = '<button type="button" class="rbcopystep">copy all blocks</button>' if len(_it['codes']) > 1 else ''
            _body.append(
                f'<div class="rbstep" data-step="{esc(_key)}"><div class="rbh"><label><input type="checkbox" class="rbdone"> '
                f'<span class="rbn">{esc(_key)}</span> {esc(_it["title"])}</label>{_nv}'
                f'<a href="#st-{_key.replace(".", "-")}" class="rbgo">details</a>{_multi}</div>'
                f'<p class="rbwhy">{_it["why"]}</p>{_blocks}{_chk}</div>')
    _rb_nav.append(f'<li><a href="#{_pid}">{esc(_ph)}</a> <span class="rbprog" data-p="{_pid}"></span></li>')
    _rb_side.append(f'<li class="rbsp"><a href="#{_pid}" class="rbsph"><span>{esc(_ph)}</span> <span class="rbprog" data-p="{_pid}"></span></a>'
                    + (f'<ol>{"".join(_side_secs)}</ol>' if _side_secs else '') + '</li>')
    _rb_out.append(f'<section class="rbphase" id="{_pid}"><h2>{esc(_ph)}</h2><p class="intro">{esc(_pnote)}</p>{"".join(_body)}</section>')

_rb_groups = []
for _g in dict.fromkeys(v[0] for v in RB_VARS):
    _cells = ''.join(
        f'<label class="rbvar"><span class="rbvn">{n}</span><input data-v="{n}" data-lab="{esc(lab)}" value="{esc(lab)}" '
        f'spellcheck="false" autocomplete="off"><span class="rbvd">{esc(d)}</span></label>'
        for g, n, lab, d, k in RB_VARS if g == _g)
    _rb_groups.append(f'<fieldset><legend>{esc(_g)}</legend><div class="rbvgrid">{_cells}</div></fieldset>')

RUNBOOK_HTML = f"""<nav class="toc" id="rbtoc" aria-label="Runbook contents" hidden><details open><summary>Runbook contents</summary>
<ol><li><a href="#view-rb"><span>Variables</span></a></li>{"".join(_rb_side)}</ol>
<div class="count">{_rb_nsteps} steps with commands, {len(_rb_blocks)} blocks</div></details></nav>
<main id="view-rb" hidden>
<section class="rbphase rbtop"><h2>Runbook: commands in rebuild order</h2>
<p class="intro">Every command from the guide, phase by phase (A to O, the order in section 0). Fill in your values once; they replace the
lab values inside every block below (shown <mark class="v">highlighted</mark>), and <b>copy</b> copies the filled-in text. Whole-file blocks
are already wrapped as <code>sudo tee</code> commands, so you can paste them as-is on the host named in the step. Work top to bottom, tick each
step when its <b>Expect</b> line matches, and open <b>details</b> for the full explanation.</p>
<div class="callout"><b>Read before pasting.</b> <span class="sec">&lt;SECRET_PLACEHOLDERS&gt;</span> are secrets or site choices: type them in by hand
from Vault at the prompt; this page never asks for or stores a secret. Blocks labelled UI or API are actions in a browser or an API client, not shell.
Each step says which host it runs on; one block = one host. Steps tagged <span class="nv">Not yet verified</span> were rebuilt from the end state and
have not been run end to end.</div>
<details class="rbvars" open><summary>Variables ({len(RB_VARS)}) &mdash; saved in this browser only</summary>
{''.join(_rb_groups)}
<div class="rbvbar"><button type="button" id="rbreset">Reset to lab values</button> <button type="button" id="rbcleardone">Clear ticked steps</button>
<span id="rbvstat"></span></div></details>
<nav class="rbnav"><b>Phases</b><ol>{''.join(_rb_nav)}</ol><div class="count">{_rb_nsteps} steps with commands, {len(_rb_blocks)} blocks</div></nav>
</section>
{''.join(_rb_out)}
<script type="application/json" id="rbdata">{_json.dumps({'b': _rb_blocks, 'v': [[n, lab, k] for g, n, lab, d, k in RB_VARS]}).replace('</', '<\\/')}</script>
</main>"""

RB_CSS = r"""
.tabs{display:flex;gap:6px;flex-wrap:wrap}
.tab{font:inherit;font-size:13px;font-weight:600;border:1px solid var(--border);background:var(--panel);color:var(--fg);border-radius:4px;padding:5px 14px;cursor:pointer}
.tab[aria-selected="true"]{background:var(--fg);color:var(--bg);border-color:var(--fg)}
#view-rb{min-width:0}
nav.toc li.rbsp{margin-top:6px}
nav.toc a.rbsph{font-weight:600}
nav.toc li.rbsp ol{margin:2px 0 4px 8px}
h3.rbsec,.rbphase{scroll-margin-top:12px}
.rbphase{border-top:1px solid var(--border);padding-top:18px;margin-top:26px}
.rbphase.rbtop{border-top:0;margin-top:0}
.rbphase h2{font-size:22px;margin:0 0 8px}
h3.rbsec{font-size:17px;margin:22px 0 6px;display:flex;gap:10px;align-items:baseline}
.rbgo{font-size:12px;font-weight:400}
.rbsec-empty{color:var(--muted);font-size:13.5px}
.rbstep{background:var(--panel);border:1px solid var(--border);border-radius:6px;padding:10px 14px;margin:10px 0}
.rbstep.isdone{opacity:.55}
.rbh{display:flex;flex-wrap:wrap;gap:10px;align-items:baseline;font-weight:600}
.rbh label{cursor:pointer}
.rbn{font-family:"IBM Plex Mono",ui-monospace,monospace;color:var(--accent)}
.rbloose .rbh{font-weight:400;color:var(--muted);font-size:13px}
.rbwhy{margin:4px 0 6px;color:var(--muted);font-size:13.5px}
.rbchk{margin:8px 0 2px;padding:5px 10px;border-left:3px solid var(--check-bd);background:var(--row-alt);font-size:13.5px}
.rbchk b{color:var(--ok-fg)}
.rbcopystep{font:12px "IBM Plex Sans",sans-serif;border:1px solid var(--border);background:var(--panel);color:var(--fg);border-radius:4px;padding:2px 8px;cursor:pointer;margin-left:auto}
mark.v{background:var(--accent-soft);color:var(--accent);border-radius:2px;padding:0 1px}
mark.v.chg{background:#d9f2df;color:#14532d}
:root[data-theme="dark"] mark.v.chg{background:#173a22;color:#9be3b0}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) mark.v.chg{background:#173a22;color:#9be3b0}}
.sec{background:var(--bad-bg);color:var(--bad-fg);border-radius:2px;padding:0 2px;font-weight:600}
.ftag{font-size:11px;font-weight:600;color:var(--ok-fg);margin-left:6px}
details.rbvars{border:1px solid var(--border);background:var(--panel);border-radius:6px;padding:8px 12px;margin:12px 0}
details.rbvars summary{font-weight:600;cursor:pointer}
details.rbvars fieldset{border:0;border-top:1px solid var(--border);margin:10px 0 0;padding:8px 0 0}
details.rbvars legend{font-weight:600;font-size:13px;color:var(--muted);padding:0 4px 0 0}
.rbvgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:8px 14px}
.rbvar{display:flex;flex-direction:column;gap:2px;font-size:12.5px}
.rbvn{font-family:"IBM Plex Mono",ui-monospace,monospace;font-weight:600}
.rbvar input{font:13px "IBM Plex Mono",ui-monospace,monospace;padding:4px 6px;border:1px solid var(--border);border-radius:4px;background:var(--bg);color:var(--fg);width:100%}
.rbvar input.chg{border-color:var(--check-bd);box-shadow:inset 3px 0 0 var(--check-bd)}
.rbvd{color:var(--muted);font-size:11.5px}
.rbvbar{margin-top:10px;display:flex;gap:8px;flex-wrap:wrap;align-items:center;font-size:12.5px;color:var(--muted)}
.rbvbar button{font:12px "IBM Plex Sans",sans-serif;border:1px solid var(--border);background:var(--panel);color:var(--fg);border-radius:4px;padding:3px 10px;cursor:pointer}
.rbnav{font-size:14px}
.rbnav ol{margin:6px 0;padding-left:22px;columns:2 300px}
.rbnav li{margin:2px 0;break-inside:avoid}
.rbprog{color:var(--muted);font-size:12px;font-variant-numeric:tabular-nums}
.rbnav .count{color:var(--muted);font-size:12px}
"""

RB_JS = r"""
(function(){
  var root=document.getElementById('view-rb'); if(!root) return;
  var data=JSON.parse(document.getElementById('rbdata').textContent);
  var VK='owui-rb-vars', DK='owui-rb-done';
  function load(k){ try{ return JSON.parse(localStorage.getItem(k)||'{}'); }catch(e){ return {}; } }
  function save(k,v){ try{ localStorage.setItem(k,JSON.stringify(v)); }catch(e){} }
  var saved=load(VK), done=load(DK);
  var inputs=root.querySelectorAll('.rbvar input');
  inputs.forEach(function(i){ if(saved[i.dataset.v]!==undefined) i.value=saved[i.dataset.v]; });
  function reEsc(s){ return s.replace(/[.*+?^${}()|[\]\\\/]/g,'\\$&'); }
  var vars=data.v.slice().sort(function(a,b){ return b[1].length-a[1].length; });
  var alts=vars.map(function(v){ return (v[2]==='ip'?'(?<![\\w.])':'(?<![\\w/-])')+'('+reEsc(v[1])+')(?![\\w-]|\\.\\d)'; });
  var secAlt='(<[A-Z][A-Z0-9_]{2,}>|<secret:[^>\\n]+>)';
  var RX=new RegExp(alts.join('|')+'|'+secAlt,'g');
  function esc(s){ return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
  function cur(){ var m={}; inputs.forEach(function(i){ m[i.dataset.v]=i.value.trim()||i.dataset.lab; }); return m; }
  function render(){
    var m=cur(), changed=0;
    inputs.forEach(function(i){ var c=(i.value.trim()&&i.value.trim()!==i.dataset.lab); i.classList.toggle('chg',c); if(c) changed++; });
    root.querySelectorAll('.rbb').forEach(function(el){
      var b=data.b[+el.dataset.i], t=b.t, out='', last=0, plain='';
      RX.lastIndex=0; var r;
      while((r=RX.exec(t))){
        out+=esc(t.slice(last,r.index)); plain+=t.slice(last,r.index);
        var gi=-1; for(var k=1;k<=vars.length;k++){ if(r[k]!==undefined){ gi=k-1; break; } }
        if(gi>=0){ var name=vars[gi][0], val=m[name], ch=val!==vars[gi][1];
          out+='<mark class="v'+(ch?' chg':'')+'" title="'+name+'">'+esc(val)+'</mark>'; plain+=val; }
        else { out+='<span class="sec" title="secret or site choice: type it in by hand">'+esc(r[0])+'</span>'; plain+=r[0]; }
        last=r.index+r[0].length;
      }
      out+=esc(t.slice(last)); plain+=t.slice(last);
      el._plain=plain;
      if(!el.firstChild){
        el.className='rbb cb';
        el.innerHTML=(b.l?'<div class="cl"></div>':'')+'<pre><code></code></pre><button type="button" class="copy">copy</button>';
        if(b.l){ el.querySelector('.cl').textContent=b.l; if(b.f){ var s=document.createElement('span'); s.className='ftag'; s.textContent='file, wrapped as sudo tee'; el.querySelector('.cl').appendChild(s);} el.querySelector('.copy').style.top='26px'; }
      }
      el.querySelector('code').innerHTML=out;
    });
    document.getElementById('rbvstat').textContent=changed?(changed+' value(s) differ from the lab'):'showing lab values';
  }
  function flash(b,t){ var o=b.textContent; b.textContent=t; setTimeout(function(){ b.textContent=o; },1400); }
  function copy(text,b){ try{ navigator.clipboard.writeText(text).then(function(){flash(b,'copied');},function(){flash(b,'copy failed');}); }catch(e){ flash(b,'copy failed'); } }
  root.addEventListener('click',function(e){
    var b=e.target.closest('button'); if(!b) return;
    if(b.classList.contains('copy')){ copy(b.parentNode._plain,b); }
    else if(b.classList.contains('rbcopystep')){ var st=b.closest('.rbstep'); copy(Array.prototype.map.call(st.querySelectorAll('.rbb'),function(x){ return x._plain; }).join('\n\n'),b); }
  });
  var tmr; root.addEventListener('input',function(e){ if(!e.target.dataset.v) return; clearTimeout(tmr);
    tmr=setTimeout(function(){ var s={}; inputs.forEach(function(i){ if(i.value.trim()&&i.value.trim()!==i.dataset.lab) s[i.dataset.v]=i.value.trim(); }); save(VK,s); render(); },250); });
  document.getElementById('rbreset').addEventListener('click',function(){ inputs.forEach(function(i){ i.value=i.dataset.lab; }); save(VK,{}); render(); });
  function prog(){
    root.querySelectorAll('.rbprog').forEach(function(p){ var sec=document.querySelector('section#'+p.dataset.p); var all=sec.querySelectorAll('.rbdone'), n=0;
      all.forEach(function(c){ if(c.checked) n++; }); p.textContent=all.length?(n+'/'+all.length):''; });
  }
  root.querySelectorAll('.rbstep[data-step]').forEach(function(st){ var c=st.querySelector('.rbdone'); var k=st.dataset.step;
    if(done[k]){ c.checked=true; st.classList.add('isdone'); }
    c.addEventListener('change',function(){ if(c.checked) done[k]=1; else delete done[k]; save(DK,done); st.classList.toggle('isdone',c.checked); prog(); }); });
  document.getElementById('rbcleardone').addEventListener('click',function(){ done={}; save(DK,done); root.querySelectorAll('.rbdone').forEach(function(c){ c.checked=false; c.closest('.rbstep').classList.remove('isdone'); }); prog(); });
  render(); prog();
  var rbl={}; document.getElementById('rbtoc').querySelectorAll('a').forEach(function(a){ rbl[a.getAttribute('href').slice(1)]=a; });
  if('IntersectionObserver' in window){ var io2=new IntersectionObserver(function(es){ es.forEach(function(e){ if(e.isIntersecting){ var l=rbl[e.target.id]; if(l){ Object.values(rbl).forEach(function(x){x.classList.remove('on');}); l.classList.add('on'); } } }); },{rootMargin:'-10% 0px -80% 0px'});
    root.querySelectorAll('h3.rbsec,section.rbphase').forEach(function(s){ io2.observe(s); }); }
  // tabs
  var guide=[document.querySelector('nav.toc:not(#rbtoc)'),document.getElementById('view-guide')]; var rbtoc=document.getElementById('rbtoc');
  var tabs=document.querySelectorAll('.tab');
  function show(rb){ guide.forEach(function(x){ if(x) x.hidden=rb; }); root.hidden=!rb; rbtoc.hidden=!rb;
    tabs.forEach(function(t){ t.setAttribute('aria-selected',String((t.dataset.tab==='rb')===rb)); }); }
  tabs.forEach(function(t){ t.addEventListener('click',function(){ var rb=t.dataset.tab==='rb'; show(rb); history.replaceState(null,'',rb?'#runbook':'#'); window.scrollTo(0,0); }); });
  root.addEventListener('click',function(e){ var a=e.target.closest('a.rbgo'); if(!a) return; e.preventDefault(); show(false);
    var id=a.getAttribute('href').slice(1); history.replaceState(null,'','#'+id); var el=document.getElementById(id); if(el) el.scrollIntoView(); });
  document.querySelectorAll('main#view-guide a[href^="#"], nav.toc:not(#rbtoc) a').forEach(function(a){ a.addEventListener('click',function(){ show(false); }); });
  if(location.hash==='#runbook'||location.hash.indexOf('#rbp-')===0||location.hash.indexOf('#rbs-')===0){ show(true); if(location.hash!=='#runbook'){ var el=document.getElementById(location.hash.slice(1)); if(el) el.scrollIntoView(); } }
})();
"""
