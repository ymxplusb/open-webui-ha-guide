# Part 1 of the guide generator: helpers + sections 0-6
import html

OUT = []
TOC = []
NV_COUNT = [0]
RB = []  # OP #1079: every section/step/code block, in build order, for the Runbook tab
_RBC = {'sec': None, 'in_step': False}


def esc(s):
    return html.escape(s, quote=False)


def w(s):
    OUT.append(s)


def section(sid, num, title, intro=None):
    TOC.append((sid, num, title))
    _RBC['sec'] = num
    RB.append({'k': 'sec', 'sec': num, 'sid': sid, 'title': title})
    w(f'<section class="phase" id="{sid}"><h2><span class="pn">{num}</span> {esc(title)}</h2>')
    if intro:
        w(f'<p class="intro">{intro}</p>')


def end():
    w('</section>')


def code(text, label=None):
    text = text.strip('\n')
    lab = f'<div class="cl">{esc(label)}</div>' if label else ''
    w(f'<div class="cb">{lab}<pre><code>{esc(text)}</code></pre></div>')


def step(num, title, why, codes=(), check=None, nv=True, note=None, comment=None):
    tag = ''
    if nv:
        NV_COUNT[0] += 1
        tag = ' <span class="nv">Not yet verified in lab</span>'
    w(f'<div class="step" id="st-{num.replace(".", "-")}"><h3><span class="sn">{num}</span> {esc(title)}{tag}</h3>')
    if comment:
        w('<!-- ' + comment.replace('--', '- -') + ' -->')
    w(f'<p class="why">{why}</p>')
    _rb = {'k': 'step', 'sec': _RBC['sec'], 'num': num, 'title': title, 'why': why, 'check': check, 'nv': nv, 'codes': []}
    RB.append(_rb)
    _RBC['in_step'] = True
    try:
        for c in codes:
            if isinstance(c, tuple):
                _rb['codes'].append((c[0], c[1].strip(chr(10))))
                code(c[1], c[0])
            else:
                _rb['codes'].append((None, c.strip(chr(10))))
                code(c)
    finally:
        _RBC['in_step'] = False
    if note:
        w(f'<p class="note">{note}</p>')
    if check:
        w(f'<p class="check"><b>Check:</b> {check}</p>')
    w('</div>')


def table(headers, rows, cls=''):
    w(f'<div class="tw"><table class="{cls}"><thead><tr>' + ''.join(f'<th>{h}</th>' for h in headers) + '</tr></thead><tbody>')
    for r in rows:
        w('<tr>' + ''.join(f'<td>{c}</td>' for c in r) + '</tr>')
    w('</tbody></table></div>')


def p(s):
    w(f'<p>{s}</p>')


# ------------------------------------------------------------------ 0
section('s0', '0', 'How to use this guide',
        'A step-by-step manual for building Open WebUI in a highly available layout ("Option A"): two app VMs behind a floating virtual IP and one database VM. It also covers moving an existing single-container SQLite install onto the new layout while keeping the same URL. Work top to bottom. Every step says what it does and why, gives the exact command or file, and ends with a <b>Check</b> line telling you what you should see.')
w('<div class="callout"><b>Status of this guide (2026-11-24).</b> Written for OpenProject #1055. <b>The lab build is complete and in production:</b> three VMs, database VM, backups, both app nodes, a full migration rehearsal and the cutover were done on 2026-11-24 (user-visible outage 05:10:47-05:20:43Z = <b>9 min 56 s</b>, no rollback), followed by failover drills A-C, rolling OS patching of all three VMs and the DB VM reboot (Drill D). Commands and Check lines come from those runs. Facts measured on the old install (versions, digests, sizes, settings) are marked as such.'
  '<br><b>Still tagged <span class="nv">Not yet verified in lab</span>, and why:</b> '
  '<b>0.1, 0.2</b> variables file and render helper: the lab rendered its files with per-phase helpers instead, so these two are not proven as written; '
  '<b>4.6</b> certificate expiry tracking and renewal: no renewal has been due; '
  '<b>9.6</b> pre-seeding the embedding cache: the lab let each node download it on first start; '
  '<b>15.2b</b> LDAP member sign-in: transport proven, a real member login was not attempted (STIG lockout after 3 tries); '
  '<b>16.4</b> full restore: only the scratch-database test restore (16.3) was run; '
  '<b>17.1, 17.2</b> Open WebUI image upgrade: no new release has been applied yet; '
  '<b>18.1</b> cutover rollback: written from the cutover report, not executed; '
  '<b>18.2</b> upgrade rollback: depends on 17.2. '
  'Parts added for the by-hand rebuild (OP #1074): Open WebUI configuration 40-49, MCP VM 50-59, operations 60-67; their own untested steps carry the same tag. '
  '<b>OP #1080:</b> a new site goes straight onto Postgres with no SQLite: the default path is <b>39</b> (first start on the empty database, first admin) and then 41-49; '
  'the SQLite migration (13) and the cutover from an old host (14) are only for a site that already runs an old install (a fresh site does 14.0 only). '
  'The <b>MCP VM</b> (parts 8 and 50-59) is the dedicated VM for the MCP / tool servers, terminals and the sidecar ingress; in the lab it is ollama-1, which also runs Ollama on its GPUs (50 says which pieces must sit with the GPU).</div>')
w('<!--@@OPEN_FINDINGS@@-->')   # filled by s00_order.py
w('<!--@@REBUILD_ORDER@@-->')   # filled by s00_order.py
p('<b>Conventions.</b> Commands run as a normal admin user with <code>sudo</code>. <code>@NAME@</code> tokens in files are filled from the variables file by the render helper below. <code>&lt;ANGLE_BRACKET&gt;</code> placeholders are <b>secrets or site choices you type in by hand</b>, never with the render helper and never on a command line. Secrets live in your secret manager (lab: HashiCorp Vault); this guide never contains a secret value.')
w('<h3 class="sub">Variables (fill these in first)</h3>')
p('This is the only variables table: every part (data lake, MCP VM, operations) uses the names below. Parts 21-36 and 50-67 write lab values inline in their commands; substitute your own from this table.')
table(['Variable', 'Meaning', 'Lab worked example'], [
    ['<code>APP_A_HOST / APP_A_IP</code>', 'App node A (primary; the only node that runs DB migrations)', 'owui-a / 10.1.0.166'],
    ['<code>APP_B_HOST / APP_B_IP</code>', 'App node B (secondary)', 'owui-b / 10.1.0.167'],
    ['<code>DB_HOST / DB_IP</code>', 'Database VM: Postgres + pgvector, Redis, NFS export', 'owui-db / 10.1.0.168'],
    ['<code>VIP / VIP_CIDR</code>', 'Floating virtual IP held by keepalived', '10.1.0.169 / 24'],
    ['<code>VRID</code>', 'VRRP virtual router id, unique on the VLAN', '55'],
    ['<code>NIC</code>', 'Primary NIC name on the app VMs (check with <code>ip -br link</code>)', 'ens33 (measured on owui-a/b/db built 2026-11-24)'],
    ['<code>SUBNET / GATEWAY</code>', 'Server subnet and default gateway', '10.1.0.0/24 / 10.1.0.1'],
    ['<code>DNS1 / DNS2 / DOMAIN</code>', 'Internal DNS servers and search domain', '10.1.0.5 (DC1), 10.1.0.16 (DC2) / int.example.internal'],
    ['<code>CHAT_FQDN</code>', 'Internal name of the chat service (tunnel origin, SNI)', 'chat.int.example.internal'],
    ['<code>PUBLIC_FQDN</code>', 'Public name. Internet users reach it via Cloudflare; LAN clients resolve it straight to the VIP through a UDM static record', 'chat.example.com'],
    ['<code>OLD_HOST_IP</code>', 'Existing single-container install being migrated', '10.1.0.44 (ollama-1)'],
    ['<code>SIDECAR_FQDN / SIDECAR_IP / SIDECAR_PORT</code>', 'TLS ingress on the MCP VM that the app nodes use to reach Ollama and tool servers (SIDECAR_IP = MCP_VM_IP)', 'owui-sidecars.int.example.internal / 10.1.0.44 / 8443'],
    ['<code>TUNNEL1_IP / TUNNEL2_IP</code>', 'Cloudflare tunnel connector hosts', '10.1.0.84 / 10.1.0.85'],
    ['<code>USER_NETS</code>', 'Networks allowed to reach the VIP on 80/443', '10.1.5.0/16, 10.0.0.0/8'],
    ['<code>ADMIN_NETS</code>', 'Networks allowed to SSH to the VMs', '10.1.5.0/16 (tighten if you can)'],
    ['<code>UPLOADS_UID</code>', 'Local uid/gid on the DB VM that owns the NFS upload export', '10055 (confirm it is free)'],
    ['<code>OWUI_IMAGE</code>', 'Open WebUI image, pinned by digest (must equal the version the old install runs)', 'ghcr.io/open-webui/open-webui:v0.13.4@sha256:d5168bfb…5b901 (measured on the old host)'],
    ['<code>PG_IMAGE / REDIS_IMAGE</code>', 'Database images, pinned by digest, at least 2 weeks old', 'pgvector 0.8.6-pg16-bookworm / redis 7.4.11-bookworm'],
    ['<code>CA_NAME / CA_HOST</code>', 'Internal certificate authority', 'int-EXAMPLE-CA / 10.1.0.6'],
    ['<code>OIDC_PROVIDER_URL</code>', 'OIDC discovery URL of the identity provider', 'https://keycloak.example.com/realms/devnet/.well-known/openid-configuration'],
    ['<code>LDAP_HOST</code>', 'Directory server for LDAPS', 'dc1.int.example.internal:636'],
    ['<code>PROM_IP / GRAYLOG_IP / ARIA_IP / WAZUH_IP / SCANNER_IP</code>', 'Monitoring, log, EDR and vulnerability-scanner hosts', '.202.80 / .202.12 / .202.11 / .202.160 / .202.82'],
    ['<code>BACKUP_TARGET</code>', 'Off-host backup destination (rsync over SSH)', 'owui-backup@10.1.0.4 (TrueNAS2)'],
    ['<code>MCP_VM / MCP_VM_IP</code>', '<b>The MCP VM</b>: a dedicated VM for the MCP / tool servers, the terminals, the Systems Admin broker and the sidecar ingress (parts 8 and 50-59). Same machine as SIDECAR_IP. Earlier drafts called it TOOLHOST / TOOLHOST_IP', 'ollama-1 / 10.1.0.44 (the lab MCP VM also runs Ollama on two L4 GPUs)'],
    ['<code>OLLAMA_GPU_HOST / OLLAMA_GPU_IP</code>', 'The box that runs Ollama on a GPU (51.1-51.2, 52). If it is NOT the MCP VM, the <code>/ollama/</code> location of 8.1 proxies to it instead of 127.0.0.1:11434 (50)', 'lab: the MCP VM itself (ollama-1 / 10.1.0.44)'],
    ['<code>KALI_HOST / KALI_IP</code>', 'Kali Linux tool VM reached by the Kali MCP bridge (56-57)', 'kali-1 / 10.1.0.23'],
    ['<code>BURP_HOST / BURP_IP</code>', 'Windows workstation running Burp Suite Pro for the Burp MCP tunnel (53)', 'WinDesk3 / 10.1.0.17'],
    ['<code>CHDL_HOST / CHDL_IP</code>', 'Data lake ClickHouse VM (21-36)', 'chdl-1 / 10.1.0.170'],
    ['<code>LAKE_INT_FQDN / LAKE_PUBLIC_FQDN</code>', 'Data lake names, internal and public (33)', 'lake.int.example.internal / lake.example.com'],
])
step('0.1', 'Create the variables file on every VM',
     'One file holds every non-secret site value, so the same templates work at any site. <b>Never put a secret in this file.</b>',
     [('/root/owui-ha.vars  (root:root 0600, identical on all three VMs)', r"""
APP_A_HOST=owui-a
APP_A_IP=10.1.0.166
APP_B_HOST=owui-b
APP_B_IP=10.1.0.167
DB_HOST=owui-db
DB_IP=10.1.0.168
VIP=10.1.0.169
VIP_CIDR=24
VRID=55
NIC=ens33
CHAT_FQDN=chat.int.example.internal
PUBLIC_FQDN=chat.example.com
SIDECAR_FQDN=owui-sidecars.int.example.internal
SIDECAR_IP=10.1.0.44
SIDECAR_PORT=8443
MCP_VM=ollama-1
MCP_VM_IP=10.1.0.44
TUNNEL1_IP=10.1.0.84
TUNNEL2_IP=10.1.0.85
UPLOADS_UID=10055
OWUI_IMAGE=ghcr.io/open-webui/open-webui:v0.13.4@sha256:d5168bfbc28609eff5bea1b438dd864cf64d185cf6582c02244865e18385b901
PG_IMAGE=pgvector/pgvector:0.8.6-pg16-bookworm@sha256:ccc6e83d6e35e931dc7c5def2022729d5a6c370318d099181995567ff1fb4d6b
REDIS_IMAGE=redis:7.4.11-bookworm@sha256:44960b3100c48159a66d28c18b0588c193492e25f7551d60e51dd464fc3eca5b
FRAME_ANCESTORS='self' https://cortex-ai.int.example.internal https://cortex-1.int.example.internal https://cortex-2.int.example.internal https://cortex-1.example.com
OLLAMA_BASE_URLS=https://owui-sidecars.int.example.internal:8443/ollama;http://10.1.2.220:11434;http://10.1.2.221:11434;http://10.1.2.20:11434
""")],
     check='<code>sudo stat -c "%U %a" /root/owui-ha.vars</code> prints <code>root 600</code>; <code>sudo grep -c = /root/owui-ha.vars</code> prints 25.',
     note='Values must not contain the characters <code>|</code> or <code>&amp;</code> (the render helper uses sed). FRAME_ANCESTORS is the list of sites allowed to embed the chat in an iframe; use <code>\'self\'</code> alone if nothing else embeds it. '
          '<b>MCP_VM / MCP_VM_IP</b> name the MCP VM (parts 8 and 50-59; lab ollama-1 / 10.1.0.44). At a new site it is a dedicated VM next to the app nodes; it needs a GPU only if Ollama runs on it too (50). SIDECAR_IP is the same address.')
step('0.2', 'Install the render helper on every VM',
     'Templates in this guide contain <code>@NAME@</code> tokens. The helper fills them from the variables file, refuses to install a file with an unfilled token, and sets owner and mode in one go.',
     [('/usr/local/sbin/owui-render  (root:root 0755)', r"""
#!/bin/bash
# owui-render SRC DEST [MODE] [OWNER:GROUP] - fill @NAME@ tokens from /root/owui-ha.vars
set -euo pipefail
src=$1 dest=$2 mode=${3:-0644} owner=${4:-root:root}
vars=/root/owui-ha.vars
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
cp "$src" "$tmp"
while IFS='=' read -r k v; do
  case "$k" in ''|\#*) continue ;; esac
  v=${v%$'\r'}
  sed -i "s|@${k}@|${v}|g" "$tmp"
done < "$vars"
if grep -n '@[A-Z0-9_]\+@' "$tmp"; then
  echo "ERROR: unrendered tokens above - add them to $vars" >&2
  exit 1
fi
install -o "${owner%%:*}" -g "${owner##*:}" -m "$mode" "$tmp" "$dest"
echo "rendered $dest ($owner $mode)"
"""),
      r"""
sudo install -m 0755 owui-render /usr/local/sbin/owui-render
sudo install -d -m 0700 /root/owui-ha/templates   # put each template from this guide here as <name>.in
"""],
     check='<code>printf \'x=@VIP@\\n\' | sudo tee /root/owui-ha/templates/t.in &gt;/dev/null &amp;&amp; sudo owui-render /root/owui-ha/templates/t.in /tmp/t &amp;&amp; cat /tmp/t</code> prints <code>x=</code> followed by your VIP. Remove <code>/tmp/t</code> and <code>t.in</code> afterwards.')
end()

# ------------------------------------------------------------------ 1
section('s1', '1', 'Architecture and operating rules')
w(r'''<pre class="diagram">
 Internet users ── Cloudflare edge (Access) ── tunnel connectors (TUNNEL1/2) ──┐ origin https://CHAT_FQDN (SNI CHAT_FQDN)
 LAN users ── DNS: CHAT_FQDN (AD) and PUBLIC_FQDN (UDM static) ─────────────────┤
                                                                               v
                                              VIP:443  (keepalived, VRRP between A and B)
                          ┌──────────────────────────────┴──────────────────────────────┐
                   APP A  │ nginx :80/:443 (2 server blocks, 2 certs)                    │ APP B (same stack)
                          │   -> haproxy 127.0.0.1:8081 (roundrobin, sticky cookie,      │
                          │      health check GET /ready)                                │
                          │   -> Open WebUI :8080 on A  and  :8080 on B                   │
                          └──────────────┬───────────────────────────────┬──────────────┘
                                         │ 5432 Postgres+pgvector         │ 8443 TLS ingress (Ollama, tool
                                         │ 6379 Redis                     │ servers, terminals) and SSH relay
                                         │ 2049 NFSv4.2 uploads           │ for a unix-socket tool
                                     DB VM (single)                 MCP VM (unchanged services)
</pre>''')
p('<b>Why this shape.</b> nginx terminates TLS for both names. haproxy adds what nginx open source lacks: active health checks and per-browser cookie stickiness (all tunnel traffic arrives from only two connector IPs, so IP hashing would not spread load). keepalived moves the VIP if the local nginx or Open WebUI dies. Postgres holds the relational data and the vectors (pgvector), Redis carries cross-node websocket events, sessions, task stop signals and caches, and an NFS export holds uploaded files so both nodes see the same files. The DB VM is a single point of failure: this design makes the <i>app tier</i> highly available, not the data tier.')
w('<h3 class="sub">Operating rules (learned in design; obey them every time)</h3>')
w('''<ol class="rules">
<li><b>Migrations run only on node A.</b> <code>ENABLE_DB_MIGRATIONS=true</code> on A, <code>false</code> on B. Open WebUI runs Alembic on every start with no lock; two nodes migrating at once can corrupt the schema.</li>
<li><b>Always start A before B</b>, on first boot, after a restore and after every upgrade. Wait for A's <code>/ready</code> to return 200 before starting B.</li>
<li><b>No rolling upgrades.</b> An Open WebUI version change is a short full outage: <code>pg_dump</code> first, stop B, upgrade A, wait for <code>/ready</code>, then upgrade and start B. Never run two versions against one database. Reverting the image does not undo a migration.</li>
<li><b>Restart both nodes</b> after changing the embedding model, the reranker, MCP OAuth tool connections, or any OAuth/OIDC/LDAP environment value. These live in per-process memory; the other node keeps the old value until restarted.</li>
<li><b>haproxy checks <code>/ready</code></b> (200 only after startup, DB and Redis are OK). keepalived checks <code>/health</code> (liveness) so a shared DB outage, which makes both nodes not-ready, does not cause pointless VIP flapping.</li>
<li><b>FORWARDED_ALLOW_IPS</b> = <code>127.0.0.1,APP_A_IP,APP_B_IP</code>. Open WebUI now listens on 0.0.0.0; the default <code>*</code> would let any host spoof client IPs into the audit log.</li>
<li><b>Pre-create the <code>vector</code> extension</b> as the Postgres superuser and set <code>PGVECTOR_CREATE_EXTENSION=false</code>, so the app needs no superuser and two first starts cannot race on DDL.</li>
<li><b>Same <code>WEBUI_SECRET_KEY</code> on both nodes, and the same value the old install used.</b> It signs sessions and encrypts stored tool, MFA and OAuth secrets. A different key logs everyone out and makes stored secrets unreadable.</li>
<li><b>Never attach an external sqlite3 or Python process to a live WAL-mode <code>webui.db</code>.</b> Snapshot it from <i>inside</i> the running container with SQLite's backup API, then work only on the snapshot.</li>
<li><b>Keep <code>ENABLE_PERSISTENT_CONFIG=true</code></b> (the default). With it false, admin settings stay on whichever node received them and vanish on restart.</li>
<li><b>Ollama URL order is load-bearing.</b> Per-connection settings are keyed by index; never reorder <code>OLLAMA_BASE_URLS</code>.</li>
<li><b>One uvicorn worker per node</b> (<code>UVICORN_WORKERS=1</code>); scale by node, not by worker.</li>
</ol>''')
end()

# ------------------------------------------------------------------ 2
section('s2', '2', 'Prerequisites, accounts, secrets, DNS and sizing')
w('<h3 class="sub">2a. Decisions recorded for our lab build</h3>')
table(['#', 'Question', 'Ruling (2026-11-23)'], [
    ['D1', 'Where does the DB VM disk live?', 'vSAN (HA restart), and verify none of its components sit on the slow esxi-7 SSD groups'],
    ['D2', 'How are uploads shared?', 'NFS export from the DB VM. No MinIO (upstream archived).'],
    ['D3', 'Keep the sleeping workstation Ollama backend (Luna .50.20)?', 'Keep'],
    ['D4', 'Keep the jar-inventory tool (327 MB sample jar)?', 'Keep; read-only copy of the jar on both app nodes'],
    ['D5', 'Cutover window (30-60 min outage)', 'Pending'],
])
w('<!-- Source conflict: out/rick-capacity.md proposed owui-db on Host_3_Local; BUILD-PLAN D1 ruled vSAN. Guide follows BUILD-PLAN. -->')
w('<h3 class="sub">2b. Sizing</h3>')
table(['VM', 'vCPU', 'RAM', 'Disk', 'Placement (lab)'], [
    ['APP A', '4', '8 GiB', '60 GiB', 'esxi-1, Host_1_Local'],
    ['APP B', '4', '8 GiB', '60 GiB', 'esxi-2, Host_2_Local (DRS anti-affinity rule keeps A and B apart)'],
    ['DB', '4', '16 GiB', '250 GiB', 'vSAN (D1)'],
])
p('Data on the old host (measured 2026-11-23): webui.db 176-184 MB plus about 52 MB WAL, Chroma vectors 134 MB, uploads 16 MB (78 files), model cache 889 MB, sample jar 313-327 MB. Postgres memory settings in section 7 assume 16 GiB on the DB VM.')
w('<h3 class="sub">2c. Accounts you need before starting</h3>')
table(['Account', 'Where', 'Purpose', 'Lab'], [
    ['Directory bind account (LDAP)', 'AD', 'Open WebUI LDAPS login fallback (<code>LDAP_APP_DN</code>)', 'existing <code>svc-openwebui-ldap</code>; reuse'],
    ['OIDC client (confidential, PKCE S256)', 'Identity provider', 'SSO login. Redirect URIs for <b>both</b> names: <code>https://CHAT_FQDN/oauth/oidc/callback</code> and <code>https://PUBLIC_FQDN/oauth/oidc/callback</code>', 'existing Keycloak client <code>openwebui-devnet</code>, realm devnet; nothing IP-bound, no change'],
    ['Local break-glass admin', 'Open WebUI', 'Sign-in when SSO and LDAP are down', 'existing local admin from the old install (migrates with the data)'],
    ['Postgres superuser <code>postgres</code>', 'DB VM container', 'Admin, init, backups', 'new'],
    ['Postgres app role <code>openwebui</code>', 'DB VM', 'Owns the <code>openwebui</code> database; used by both app nodes', 'new'],
    ['Redis password', 'DB VM', '<code>requirepass</code>', 'new'],
    ['<code>owui-uploads</code> (uid/gid UPLOADS_UID)', 'DB VM (local)', 'Owner of the NFS export; every client write is squashed to it', 'new'],
    ['<code>owui-ops-relay</code>', 'MCP VM and both app nodes', 'Only if you have a unix-socket tool (lab: Systems Admin broker). SSH socket forward, no shell', 'new'],
    ['Backup push user', 'Backup target', 'Write-only and read-only rsync keys for off-host copies', 'existing <code>owui-backup</code> on TrueNAS2'],
    ['OS admin accounts', 'All three VMs', 'Your standard admin and automation accounts', 'claude_admin, codex_admin, james, AD labadmin (fleet baseline)'],
])
w('<h3 class="sub">2d. Secret-manager entries (paths only)</h3>')
p('Create or confirm these before the build. Store values only in the secret manager; write them onto hosts by hand with <code>sudoedit</code> (section 9), never on a command line. To generate a password without echoing it, use the secret manager\'s generator or for Vault: <code>openssl rand -hex 32 | vault kv patch &lt;path&gt; &lt;field&gt;=-</code> (hex avoids URL-encoding problems in <code>DATABASE_URL</code>).')
table(['Secret', 'Used by', 'Lab path', 'State'], [
    ['WEBUI_SECRET_KEY, local admin email/password', 'Both app nodes', '<code>creds/apps/openwebui/devnet</code> (fields <code>secret_key</code>, <code>admin_email</code>, <code>admin_password</code>)', 'exists'],
    ['LDAP bind password', 'Both app nodes', '<code>creds/infra-accounts/ad/svc-openwebui-ldap</code>', 'exists'],
    ['OIDC client secret', 'Both app nodes', '<code>creds/apps/keycloak/clients/openwebui-devnet</code>', 'exists'],
    ['Postgres superuser and app passwords', 'DB VM, app nodes', '<code>creds/apps/openwebui/postgres</code> (<code>superuser_password</code>, <code>openwebui_password</code>)', 'proposed'],
    ['Redis password', 'DB VM, app nodes', '<code>creds/apps/openwebui/redis</code> (<code>password</code>)', 'proposed'],
    ['VRRP auth (max 8 characters)', 'Both app nodes', '<code>creds/apps/openwebui/keepalived</code>', 'proposed'],
    ['TLS keys: chat.int, chat public, sidecar ingress', 'App nodes; MCP VM', '<code>creds/apps/openwebui/tls/*</code> or <code>kv/openwebui/sidecars/tls</code>', 'proposed'],
    ['JADX ingress bearer', 'MCP VM nginx; Open WebUI connection', '<code>kv/openwebui/sidecars/jadx-bearer</code>', 'proposed'],
    ['ops-relay SSH keys (one per node)', 'App nodes', '<code>kv/openwebui/ops-relay/owui-a</code>, <code>…/owui-b</code>', 'proposed'],
    ['Backup GPG passphrase', 'DB VM', '<code>creds/apps/openwebui/backup</code>', 'exists (old host)'],
    ['Backup off-host keys and known_hosts', 'DB VM', '<code>creds/apps/openwebui/backup-offhost</code>', 'exists (old host)'],
])
w('<!-- Source conflict: proposed secret paths differ across drafts: compose templates propose creds/apps/openwebui/{app,postgres,redis,ldap,oidc}; out/kimi-backup.md verified existing creds/apps/openwebui/devnet, creds/infra-accounts/ad/svc-openwebui-ldap, creds/apps/keycloak/clients/openwebui-devnet and proposed creds/apps/openwebui/ha-db; the sidecar plan proposes kv/openwebui/*. Guide lists the verified existing paths and marks the rest proposed; pick one convention at build time. -->')
w('<h3 class="sub">2e. DNS names</h3>')
table(['Record', 'Type', 'Value', 'When'], [
    ['APP_A_HOST, APP_B_HOST, DB_HOST (and PTRs)', 'A + PTR', 'their IPs', 'Build (section 5)'],
    ['SIDECAR_FQDN', 'A', 'SIDECAR_IP (= MCP_VM_IP)', 'Build (section 8)'],
    ['CHAT_FQDN (AD DNS)', 'A', 'Migration: OLD_HOST_IP now, VIP at cutover. Fresh site: VIP', 'Migration: TTL to 5 min before cutover (14.1). Fresh site: create it in 14.0'],
    ['PUBLIC_FQDN (UDM / LAN resolver static record)', 'A', 'Migration: old front end now, VIP at cutover. Fresh site: VIP', 'Cutover (14.6) / fresh site 14.0'],
    ['PUBLIC_FQDN (public zone)', 'CNAME to the tunnel', 'Migration: unchanged. Fresh site: created with the tunnel route', 'never (fresh site: 14.0)'],
    ['VIP PTR', 'PTR', 'CHAT_FQDN (optional)', 'Cutover'],
])
step('2.1', 'Confirm the addresses are free and reserve them',
     'An address that pings dead can still belong to a powered-off VM. Check your IP inventory first, then DNS, ping and the DHCP server, and reserve all four.',
     [('1. Inventory first (lab: Codex Registry client)', r"""
python ~/.claude/bin/codex_registry.py get systems > systems.json
# search the export for 10.1.0.166/.167/.168/.169 and the names owui-a/owui-b/owui-db
"""), ('2. DNS (A and PTR) on DC1, with a name that must resolve as the control', r"""
for ip in 10.1.0.166 10.1.0.167 10.1.0.168 10.1.0.169; do nslookup "$ip" 10.1.0.5; done
for n in owui-a owui-b owui-db; do nslookup "$n.int.example.internal" 10.1.0.5; done
nslookup ollama-1.int.example.internal 10.1.0.5      # control: must resolve
"""), ('3. Ping, then ARP from a host on the same VLAN (a dead ping alone proves nothing)', r"""
for ip in 10.1.0.166 10.1.0.167 10.1.0.168 10.1.0.169; do ping -n 1 -w 1500 "$ip"; echo "rc=$?"; done   # Windows ping
ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.44 \
  'for i in 166 167 168 169; do ping -c1 -W1 10.1.0.$i >/dev/null; ip neigh show 10.1.0.$i; done'
"""), ('4. vCenter: any VM (any power state) reporting the address, plus a control', r"""
export MSYS_NO_PATHCONV=1; source ~/.govc-credentials
for ip in 10.1.0.44 10.1.0.166 10.1.0.167 10.1.0.168 10.1.0.169; do
  echo "$ip: $(govc find / -type m -guest.ipAddress "$ip")"; done
for n in owui-a owui-b owui-db; do govc vm.info "$n"; done        # no output = name free
""")],
     check='Verified 2026-11-24: Registry 182 rows, none with .166-.169 and no owui-a/b/db names. DC1 returned <code>Non-existent domain</code> for all four PTRs and three names, while the control <code>ollama-1</code> resolved to 10.1.0.44. Ping rc=1 four times. ARP from .44 showed <code>INCOMPLETE</code> four times. <code>govc find</code> was empty for all four, while the control .44 returned <code>/example/vm/Applications/ollama-1</code>. <code>govc vm.info</code> printed nothing for the three names.',
     nv=False,
     note='<b>Not done in the lab build:</b> UniFi DHCP reservations/exclusions for the four addresses (DevNet DHCP spans .6-.254). Do this at your site. Do not use the MetalLB range (lab .130-.149). <b>Gotcha:</b> in Git Bash set <code>MSYS_NO_PATHCONV=1</code> before govc, or inventory paths starting with <code>/</code> are rewritten into Windows paths.')
end()

# ------------------------------------------------------------------ 3
section('s3', '3', 'Ports, protocols and services (PPSM)',
        'Every network flow the design needs. "In" and "Out" are relative to the three new VMs. Rows marked <span class="plain">NO</span> under Encrypted carry clear text on the wire; each has a stated compensating control or is flagged as an open item.')
w('<h3 class="sub" id="ppsm-index">PPSM index (all parts)</h3>')
table(['Part', 'Table', 'Covers'], [
    ['Open WebUI HA stack (0-19)', '<a href="#ppsm-main">Section 3, below</a>', 'VIP, app nodes, DB VM, sidecar ingress, tunnel connectors, directory, backups, fleet services'],
    ['Data lake (21-36)', '<a href="#s35">Section 35</a>', 'chdl-1, Kafka KSEC, NiFi, Vector, Grafana, MCP, publishing'],
    ['MCP VM (50-59)', '<a href="#s50">Section 50</a> (Listens / Ingress columns)', 'Every listener on ollama-1 and how it is reached (all through the 8443 ingress of section 8, already in section 3)'],
    ['Monitoring (60-67)', '<a href="#s61">Section 61</a> (rows M1-M10)', 'Prometheus scrapes and blackbox probes from PROM_IP'],
])
w('<span id="ppsm-main"></span>')
P = []


def flow(src, dst, port, svc, d, enc, purpose, enf):
    e = '<span class="enc">Yes</span>' if enc is True else ('<span class="plain">NO</span>' if enc is False else enc)
    P.append([str(len(P) + 1), src, dst, port, svc, d, e, purpose, enf])


flow('LAN / VPN users (USER_NETS)', 'VIP', '443/tcp', 'HTTPS', 'In', True, 'Chat UI and API on CHAT_FQDN and PUBLIC_FQDN', 'ufw on A and B')
flow('LAN / VPN users', 'VIP', '80/tcp', 'HTTP', 'In', False, 'Redirect to HTTPS only; no content served', 'ufw; nginx returns 301')
flow('Internet users', 'Cloudflare edge', '443/tcp', 'HTTPS', 'n/a', True, 'Public access to PUBLIC_FQDN', 'Cloudflare Access app + WAF')
flow('Tunnel connectors TUNNEL1_IP, TUNNEL2_IP', 'VIP', '443/tcp', 'HTTPS (origin TLS verified against internal CA, SNI CHAT_FQDN)', 'In', True, 'Carries all Internet traffic to the origin', 'ufw named rules on A and B')
flow('nginx (A, B)', 'haproxy 127.0.0.1:8081', '8081/tcp', 'HTTP', 'Local', 'Loopback', 'Proxy hop on the same host', 'bind 127.0.0.1')
flow('haproxy (A, B)', 'Open WebUI on A and B', '8080/tcp', 'HTTP', 'Internal', False, 'Load-balanced app traffic between the two nodes (same /24)', 'ufw 8080 from APP_A_IP, APP_B_IP only')
flow('Admin on A or B', 'haproxy stats 127.0.0.1:8404', '8404/tcp', 'HTTP', 'Local', 'Loopback', 'Backend state, drain', 'bind 127.0.0.1')
flow('APP A', 'APP B (and reverse)', 'IP protocol 112', 'VRRP (unicast)', 'Internal', False, 'VIP election; PASS auth is clear text', 'ufw before.rules, peer IP only')
flow('APP A, B', 'DB 5432', '5432/tcp', 'PostgreSQL', 'Out / In', False, 'Relational data and vectors (TLS not drafted; open item)', 'ufw on DB; scram-sha-256 password auth')
flow('APP A, B', 'DB 6379', '6379/tcp', 'Redis', 'Out / In', False, 'Websocket fan-out, sessions, task signals, caches (open item: TLS)', 'ufw on DB; requirepass')
flow('APP A, B', 'DB 2049', '2049/tcp', 'NFSv4.2 sec=sys', 'Out / In', False, 'Shared upload files (krb5p not drafted; open item)', 'ufw on DB; exports lists the two app IPs; all_squash')
flow('APP A, B', 'MCP VM SIDECAR_IP', '8443/tcp', 'HTTPS', 'Out', True, 'Ollama on the MCP VM, MCP/OpenAPI tool servers, terminals', 'ufw on MCP VM + nginx allow list')
flow('APP A, B', 'MCP VM SIDECAR_IP /kali', '8443/tcp', 'HTTPS', 'Out', True, 'Kali MCP server behind the same ingress (details TBD)', 'TBD: same ingress allow list')
flow('APP A, B', 'Remote Ollama hosts (.50.220, .50.221, .50.20)', '11434/tcp', 'HTTP', 'Out', False, 'Model inference on GPU hosts in another VLAN', 'UniFi inter-VLAN rule + host firewalls (not yet checked)')
flow('APP A, B', 'MCP VM SIDECAR_IP', '22/tcp', 'SSH (no forwarding; ForceCommand bridge)', 'Out', True, 'ops relay for the Systems Admin tool (optional)', 'sshd Match block, DisableForwarding, restrict + from= on each key')
flow('APP A, B', 'Identity provider (lab: via Cloudflare edge)', '443/tcp', 'HTTPS', 'Out', True, 'OIDC discovery and token exchange', 'egress')
flow('APP A, B', 'Domain controllers', '636/tcp', 'LDAPS', 'Out', True, 'LDAP login fallback', 'egress; DC firewall')
flow('APP A, B', 'Other MCP/tool servers (GitLab, SonarQube, Graylog, OpenProject, Grafana, CORTEX)', '443/tcp', 'HTTPS', 'Out', True, 'Network tool servers already configured', 'egress')
flow('APP A, B', 'Home Assistant MCP (.50.202)', '8123/tcp', 'HTTP', 'Out', False, 'Existing plain-HTTP tool connection (bearer in clear)', 'UniFi inter-VLAN rule (open item)')
flow('APP A, B', 'External AI APIs', '443/tcp', 'HTTPS', 'Out', True, 'OpenAI-compatible providers', 'egress')
flow('All three VMs', 'Package mirrors, ghcr.io, Docker Hub', '80, 443/tcp', 'HTTP(S)', 'Out', 'apt: signed over HTTP; registries: Yes', 'OS patches and image pulls', 'egress')
flow('Admin workstations (ADMIN_NETS)', 'All three VMs', '22/tcp', 'SSH', 'In', True, 'Administration', 'ufw')
flow('Prometheus PROM_IP', 'All three VMs', '9100/tcp', 'HTTP (node_exporter)', 'In', False, 'Host metrics', 'ufw from PROM_IP only')
flow('All three VMs', 'Graylog GRAYLOG_IP', '5555/udp', 'Syslog', 'Out', False, 'Central logs', 'egress')
flow('All three VMs', 'Aria Logs ARIA_IP', '514/tcp', 'Syslog', 'Out', False, 'Central logs (second copy)', 'egress')
flow('All three VMs', 'Wazuh manager WAZUH_IP', '1514/tcp, 1515/tcp', 'Wazuh agent / enrollment', 'Out', True, 'Endpoint detection', 'egress')
flow('Scanner SCANNER_IP', 'All three VMs', '22/tcp + scan range', 'SSH (credentialed scan)', 'In', True, 'Vulnerability scanning', 'ufw allows 22 from ADMIN_NETS (includes scanner)')
flow('All three VMs', 'DNS1, DNS2', '53/udp+tcp', 'DNS', 'Out', False, 'Name resolution', 'egress')
flow('All three VMs', 'NTP servers', '123/udp', 'NTP', 'Out', False, 'Time sync (Kerberos, TLS, logs need it)', 'egress')
flow('All three VMs', 'Config management master (lab: Salt)', '4505-4506/tcp', 'ZeroMQ (AES)', 'Out', True, 'OS baseline', 'egress')
flow('DB VM', 'BACKUP_TARGET', '22/tcp', 'rsync over SSH (archives also GPG-encrypted)', 'Out', True, 'Nightly off-host backup push and read-back', 'restricted rsync keys on the target')
flow('Admin workstation', 'Secret manager (lab: Vault 8200)', '8200/tcp', 'HTTPS', 'n/a', True, 'Reading secrets to type into hosts', 'secret manager policy')
w('<div class="tw"><table class="ppsm"><thead><tr><th>#</th><th>Source</th><th>Destination</th><th>Port / proto</th><th>Service</th><th>Dir</th><th>Encrypted</th><th>Purpose</th><th>Enforced at</th></tr></thead><tbody>')
for r in P:
    cls = ' class="plainrow"' if 'class="plain"' in r[6] else ''
    w(f'<tr{cls}>' + ''.join(f'<td>{c}</td>' for c in r) + '</tr>')
w('</tbody></table></div>')
p('<b>Not in the guest:</b> VM-image backups (lab: Veeam) read disks through the hypervisor (vCenter/ESXi 443, 902), not through the guest network. VIP movement uses gratuitous ARP on the local segment.')
p('<b>Open items:</b> TLS for Postgres and Redis, Kerberos for NFS, and the Home Assistant plain-HTTP connection all carry data in clear text on the server VLAN. They match the trust model of the rest of the server VLAN today; decide explicitly before go-live.')
end()

# ------------------------------------------------------------------ 4
section('s4', '4', 'Certificates',
        'Three certificates, all from the internal CA: one for CHAT_FQDN and one for PUBLIC_FQDN (both installed on both app nodes, because the VIP can land on either) and one for SIDECAR_FQDN on the MCP VM. The tunnel connectors trust only the internal CA root and connect with SNI CHAT_FQDN; a certificate from any other issuer gives a 502 on the public site.')
step('4.1', 'Generate the key and CSR on the host that will use it',
     'Lab: only the sidecar ingress certificate was new. The two front-end certificates already existed on the old host (chat.int RequestId 198, to 2027-10-15; chat.example.com RequestId 238, to 2027-11-24) and were reused (4.3). The key is generated on the MCP VM itself and never leaves it, so it is not in the secret manager. If it is lost, re-issue (about 2 minutes).',
     [('on the MCP VM (lab .44), as root', r"""
test ! -e /etc/nginx/ssl/owui-sidecars.int.example.internal.key          # never overwrite an existing key
install -d -m 700 -o root -g root /root/owui-sidecars-1055
umask 077; openssl req -new -newkey rsa:2048 -nodes \
  -keyout /etc/nginx/ssl/owui-sidecars.int.example.internal.key \
  -out /root/owui-sidecars-1055/owui-sidecars.csr \
  -subj "/CN=owui-sidecars.int.example.internal" -addext "subjectAltName=DNS:owui-sidecars.int.example.internal"
chmod 600 /etc/nginx/ssl/owui-sidecars.int.example.internal.key; chown root:root /etc/nginx/ssl/owui-sidecars.int.example.internal.key
openssl req -in /root/owui-sidecars-1055/owui-sidecars.csr -noout -text | grep -A1 "Subject Alternative Name"
""")],
     check='Verified 2026-11-24 (lab .44): the key is <code>-rw------- root root</code> and the CSR shows CN and <code>DNS:owui-sidecars.int.example.internal</code>.',
     nv=False,
     note='The design draft proposed ECDSA P-384 keys; the lab used RSA 2048 for this one, which nginx and every client accept. ECDSA is untested here.')
step('4.2', 'Submit the CSR to the internal CA and retrieve the certificate',
     'Lab CA: Microsoft standalone CA <code>int-EXAMPLE-CA</code> on .202.6. A standalone CA drops a requested SAN unless the <code>EDITF_ATTRIBUTESUBJECTALTNAME2</code> flag is set, so the signing script checks the flag first.',
     [('sign-owui-sidecars.ps1 on the CA (ASCII only), run with: powershell -NoProfile -ExecutionPolicy Bypass -File C:\\Temp\\sign-owui-sidecars-1055.ps1', r"""
# stop unless the SAN flag is set
certutil -getreg "policy\EditFlags"        # must contain EDITF_ATTRIBUTESUBJECTALTNAME2
certreq -submit -f -config 'CA\int-EXAMPLE-CA' -attrib "SAN:dns=owui-sidecars.int.example.internal" C:\Temp\owui-sidecars-1055.csr C:\Temp\owui-sidecars-1055.cer
certutil -resubmit <RequestId>                                       # standalone CA: requests start pending
certreq -f -config 'CA\int-EXAMPLE-CA' -retrieve <RequestId> C:\Temp\owui-sidecars-1055.cer
"""), ('admin workstation: check the issued certificate before installing it', r"""
openssl x509 -in owui-sidecars.crt -noout -subject -issuer -enddate -serial -ext subjectAltName
diff <(openssl x509 -in owui-sidecars.crt -pubkey -noout | sha256sum) <(openssl req -in owui-sidecars.csr -pubkey -noout | sha256sum) && echo "cert matches CSR"
""")],
     check='Verified: <code>SAN2 flag present</code>, <b>RequestId 239</b>, <code>Certificate issued</code>, <code>Certificate retrieved(Issued)</code>. CN/SAN <code>owui-sidecars.int.example.internal</code>, issuer int-EXAMPLE-CA, serial <code>7D000000EF742239B62E2F3B4F0000000000EF</code>, notAfter 2027-11-24. The cert and CSR public keys are identical (<code>0f027168…</code>).',
     nv=False,
     note='Keep the CSR, certificate and script on the CA (<code>C:\\Temp\\owui-sidecars-1055.*</code>) per the CA\'s audit convention. Revoke when retiring: <code>certutil -revoke 7D000000EF742239B62E2F3B4F0000000000EF 4</code> (4 = superseded).')
step('4.3', 'Install the two front-end certificates on both app nodes',
     'Lab: the existing chat.int (RequestId 198) and chat.example.com (RequestId 238) certificates and keys were copied from the old host to each app node, host to host through an SSH pipe, so no file lands on the admin box and nothing is printed. nginx reads them from <code>/etc/nginx/ssl/&lt;fqdn&gt;.{crt,key}</code>, the same paths as on the old host. The old host\'s files hold the <b>leaf only</b> (the root issues directly), and they are mirrored exactly.',
     [('admin workstation, for each node A/B and each name chat.int.example.internal / chat.example.com', r"""
ssh <node> 'sudo -n install -d -m 755 -o root -g root /etc/nginx/ssl'
ssh <old-host> 'sudo -n cat /etc/nginx/ssl/<name>.key' | ssh <node> "sudo -n sh -c 'umask 077; cat > /etc/nginx/ssl/<name>.key; chown root:root /etc/nginx/ssl/<name>.key; chmod 600 /etc/nginx/ssl/<name>.key'"
ssh <old-host> 'sudo -n cat /etc/nginx/ssl/<name>.crt' | ssh <node> "sudo -n sh -c 'umask 022; cat > /etc/nginx/ssl/<name>.crt; chmod 644 /etc/nginx/ssl/<name>.crt'"
# on EVERY host (old, A, B): key and cert belong together, and files are identical
sudo openssl pkey -in /etc/nginx/ssl/<name>.key -pubout | sha256sum
sudo openssl x509 -in /etc/nginx/ssl/<name>.crt -pubkey -noout | sha256sum
sudo sha256sum /etc/nginx/ssl/<name>.key /etc/nginx/ssl/<name>.crt
""")],
     check='Verified 2026-11-24 on .44, .166 and .167: key pub == cert pub (chat.int <code>cbdb441a…</code>, public <code>2aa72218…</code>); file hashes identical on all three hosts; keys <code>600 root</code>.',
     nv=False,
     note='If you issue new certificates instead, generate each key once and copy it to the second node so both serve the same certificate.')
step('4.4', 'Put the CA files the container and the node trust in place',
     'Open WebUI calls the identity provider (public CA), the sidecar ingress and LDAPS (internal CA). Lab: the old host\'s two files were copied unchanged, so the container sees exactly what it saw before. <code>int-EXAMPLE-CA.crt</code> is the internal root (used as <code>LDAP_CA_CERT_FILE</code>). <code>oidc-ca-bundle.crt</code> holds the public roots plus int-EXAMPLE-CA (151 certs, used as <code>SSL_CERT_FILE</code>). The node\'s own trust store also gets the internal root, so the curl checks in 9 and 12 verify.',
     [r"""
# admin workstation, per node
ssh <node> 'sudo -n install -d -m 750 -o root -g root /etc/open-webui'
for f in int-EXAMPLE-CA.crt oidc-ca-bundle.crt; do
  ssh <old-host> "sudo -n cat /etc/open-webui/$f" | ssh <node> "sudo -n sh -c 'cat > /etc/open-webui/$f; chmod 644 /etc/open-webui/$f'"
done
ssh <old-host> 'cat /usr/local/share/ca-certificates/clrootca.crt' \
  | ssh <node> 'sudo -n tee /usr/local/share/ca-certificates/clrootca.crt >/dev/null && sudo -n update-ca-certificates'
ssh <node> 'sha256sum /etc/open-webui/int-EXAMPLE-CA.crt /etc/open-webui/oidc-ca-bundle.crt /usr/local/share/ca-certificates/clrootca.crt'
"""],
     check='Verified: <code>update-ca-certificates</code> printed <code>done.</code>; sha256 equals the old host for all three (<code>clrootca.crt</code> / <code>int-EXAMPLE-CA.crt</code> <code>6b9be3b6…</code>, <code>oidc-ca-bundle.crt</code> <code>629f280e…</code>) on A and on B. Sign-in endpoints answered from both nodes: the Keycloak discovery URL returned 200 using the container\'s own <code>oidc-ca-bundle.crt</code>, and <code>dc1:636</code> LDAPS gave <code>Verify return code: 0</code> against <code>int-EXAMPLE-CA.crt</code>.',
     nv=False,
     note='<b>Gotcha:</b> <code>/etc/open-webui</code> is 0750 root, so a probe run without sudo reports 000/empty. Run checks as root.')
step('4.5', 'Install the sidecar ingress certificate on the MCP VM', 'The key was created in place in 4.1; only the certificate is copied in. Used by the :8443 ingress in section 8.',
     [r"""
scp owui-sidecars.crt <mcp-vm>:/tmp/owui-sidecars-1055.crt
sudo install -m 644 -o root -g root /tmp/owui-sidecars-1055.crt /etc/nginx/ssl/owui-sidecars.int.example.internal.crt; rm /tmp/owui-sidecars-1055.crt
diff <(sudo openssl x509 -in /etc/nginx/ssl/owui-sidecars.int.example.internal.crt -pubkey -noout) \
     <(sudo openssl pkey -in /etc/nginx/ssl/owui-sidecars.int.example.internal.key -pubout) && echo "KEY-CERT MATCH"
openssl verify -CAfile /usr/local/share/ca-certificates/clrootca.crt /etc/nginx/ssl/owui-sidecars.int.example.internal.crt
"""],
     check='Verified: <code>KEY-CERT MATCH</code> and <code>OK</code>. Later, from .44: <code>openssl s_client -connect 10.1.0.44:8443 -servername owui-sidecars.int.example.internal</code> gives <code>Verify return code: 0 (ok)</code>, and the same from both app nodes.',
     nv=False)
step('4.6', 'Track expiry and know the renewal steps',
     'An expired front-end certificate breaks the public site (the tunnel verifies it). Put every expiry date in your monitoring, then renew 30 days ahead by repeating 4.1-4.5 and reloading.',
     [r"""
# Expiry check (run from cron or your monitoring on each app node and on the MCP VM)
for f in /etc/nginx/ssl/chat*.crt /etc/nginx/ssl/owui-sidecars*.crt; do
  [ -f "$f" ] || continue
  end=$(openssl x509 -in "$f" -noout -enddate | cut -d= -f2)
  days=$(( ( $(date -d "$end" +%s) - $(date +%s) ) / 86400 ))
  echo "$f expires in $days days"
done
# Renewal: install the new cert+key on BOTH nodes, then
sudo nginx -t && sudo systemctl reload nginx
"""],
     check='The loop prints a positive day count for every certificate; after a renewal, <code>openssl s_client -connect VIP:443 -servername chat.int.example.internal &lt;/dev/null 2&gt;/dev/null | openssl x509 -noout -enddate</code> shows the new date from both nodes (move the VIP or use each node IP).')
end()

# ------------------------------------------------------------------ 5
section('s5', '5', 'Build the three VMs')
step('5.1', 'Clone the VMs from the Ubuntu 24.04 template',
     'Same OS everywhere keeps the steps identical. Lab: template <code>Ubuntu_24.04_Server</code> (generalized: each clone mints its own SSH host keys and machine-id), port group <code>DevNet Data</code> (VLAN 55), folders Applications (A, B) and Database (DB). App nodes go on host-local datastores; the DB goes on vSAN (ruling D1).',
     [('Git Bash on the admin workstation', r"""
export MSYS_NO_PATHCONV=1; source ~/.govc-credentials
# which local datastore is really on which host? (labels do not have to match host numbers)
for h in 25 26 27; do echo ".176.$h: $(govc object.collect -s /example/host/LabCluster/10.1.1.$h datastore)"; done
govc object.collect -s Datastore:<id> name        # resolve each id to its name

govc vm.clone -vm=Ubuntu_24.04_Server -host=10.1.1.25 -ds=Host_1_Local -folder=/example/vm/Applications \
  -pool=/example/host/LabCluster/Resources -net='DevNet Data' -c=4 -m=8192 -on=false owui-a
govc vm.clone -vm=Ubuntu_24.04_Server -host=10.1.1.26 -ds=Host_3_Local -folder=/example/vm/Applications \
  -pool=/example/host/LabCluster/Resources -net='DevNet Data' -c=4 -m=8192 -on=false owui-b
govc vm.clone -vm=Ubuntu_24.04_Server -host=10.1.1.27 -ds=vsanDatastore -folder=/example/vm/Database \
  -pool=/example/host/LabCluster/Resources -net='DevNet Data' -c=4 -m=16384 -on=false owui-db

# grow the root VMDK BEFORE first boot (and before any snapshot: vSphere refuses to extend a disk with snapshots)
govc vm.disk.change -vm owui-a  -disk.label "Hard disk 1" -size 60G
govc vm.disk.change -vm owui-b  -disk.label "Hard disk 1" -size 60G
govc vm.disk.change -vm owui-db -disk.label "Hard disk 1" -size 250G
govc device.info -vm owui-a "disk-*"
""")],
     check='Verified 2026-11-24: each clone printed <code>Cloning ... OK</code> and got the IDs vm-15535 (owui-a), vm-15536 (owui-b) and vm-15537 (owui-db). <code>govc device.info</code> shows disk Summary 62,914,560 / 62,914,560 / 262,144,000 KB. The template disk was 26,214,400 KB (25 GiB).',
     nv=False,
     note='<b>Gotcha (lab): the local datastore labels are swapped.</b> <code>Host_1_Local</code> is on .176.25 (esxi-1), but <b>.176.26 (esxi-2) mounts <code>Host_3_Local</code></b> and .176.27 (esxi-3) mounts <code>Host_2_Local</code>. The first clone of owui-b with <code>-ds=Host_2_Local</code> failed with <code>Unable to access file [Host_2_Local]</code> and left no partial VM (<code>govc vm.info owui-b</code> was empty). Always map datastores to hosts first. <b>Note:</b> DRS (fully automated) placed owui-db on esxi-6 (.176.30) at power-on, not esxi-3; that is fine for a vSAN VM. <b>vSAN placement check (D1):</b> read-only pyVmomi query (<code>HostVsanInternalSystem.QueryVsanObjects</code> + <code>QueryPhysicalVsanDisks</code> + host <code>scsiLun</code>) found 5 of owui-db\'s 18 components on esxi-7\'s slow SSDs. James ruled keep it and monitor it (Grafana alert on write latency over 20 ms for 10 min). A first attempt that read <code>diskMapping</code> returned an empty disk-to-host map and a false "none on esxi-7"; it was discarded.')
step('5.2', 'Keep A and B on different hosts',
     'If both app nodes share a host, one host failure takes the service down.',
     [r"""
govc cluster.rule.create -cluster LabCluster -name owui-a-b-separate-hosts -enable -mandatory -anti-affinity owui-a owui-b
govc cluster.rule.info -cluster LabCluster -name owui-a-b-separate-hosts
govc object.collect -s vm/Applications/owui-a runtime.host     # then owui-b; map host-N ids with: govc object.collect -s HostSystem:host-N name
"""],
     check='Verified: <code>Reconfigure /example/host/LabCluster...OK</code>; rule info lists <code>VM: owui-a</code> and <code>VM: owui-b</code>; configurationEx shows <code>enabled=True mandatory=True</code>; owui-a on host-9 = .176.25 and owui-b on host-1004 = .176.26. Cluster DRS is fullyAutomated and HA is on. With host-local datastores DRS cannot move A or B anyway; the rule documents intent.',
     nv=False)
step('5.3', 'Set static IP, hostname and DNS (guest customization)',
     'The lab sets the address, hostname, domain and both DNS servers with a vSphere guest customization spec before first boot, so no netplan file is written by hand. The NIC is <code>ens33</code>.',
     [r"""
govc vm.customize -vm owui-a -name owui-a -domain int.example.internal -ip 10.1.0.166 -netmask 255.255.255.0 \
  -gateway 10.1.0.1 -dns-server 10.1.0.5,10.1.0.16 -dns-suffix int.example.internal
# repeat for owui-b (.167) and owui-db (.168)
govc vm.power -on owui-a
govc vm.ip -wait=6m -a owui-a
ssh -o StrictHostKeyChecking=accept-new -i ~/.ssh/claude_admin claude_admin@10.1.0.166 \
  'hostname -f; cat /etc/machine-id; for k in /etc/ssh/ssh_host_*_key.pub; do ssh-keygen -lf $k; done'
"""],
     check='Verified: <code>vm.ip</code> returned 10.1.0.166/.167/.168, and the FQDNs <code>owui-a.int.example.internal</code> etc. are correct. Machine-ids are unique (<code>af78b46a…</code>, <code>6fc2b1fd…</code>, <code>d6f9bdd8…</code>), as are the host keys (ED25519 owui-a <code>SHA256:8bVoy8ep…</code>, owui-b <code>SHA256:IRY8igrd…</code>, owui-db <code>SHA256:5+eqaino…</code>). Record these fingerprints; first login used <code>accept-new</code>.',
     nv=False,
     note='Not using customization? Write the netplan file by hand for <code>ens33</code> with the same values instead.')
step('5.4', 'Grow the root filesystem to the full disk',
     'The template\'s disk is 25 GiB; the VMDK was grown in 5.1, now the partition, LVM and filesystem must follow.',
     [r"""
ssh -i ~/.ssh/claude_admin claude_admin@<ip> '
  sudo growpart /dev/sda 3
  sudo pvresize /dev/sda3
  sudo lvextend -l +100%FREE /dev/ubuntu-vg/ubuntu-lv
  sudo resize2fs /dev/ubuntu-vg/ubuntu-lv
  sudo vgs --units g -o vg_name,vg_size,vg_free --noheadings; df -hT /'
"""],
     check='Verified: <code>CHANGED: partition=3 ...</code>, then <code>ubuntu-vg 56.95g 0g</code> / <code>56.95g 0g</code> / <code>246.95g 0g</code>, and <code>df</code> shows <code>/</code> = 56G, 56G, 243G. <b>Pass condition: vg_free is 0.</b> The rest of each disk is the 1 GiB + 2 GiB boot partitions.',
     nv=False)
step('5.5', 'Time sync',
     'Kerberos, TLS validation and log correlation need correct time. In the lab the Salt baseline (5.7) writes <code>/etc/systemd/timesyncd.conf.d/50-domain-time.conf</code> (NTP = DC1, DC2, TM2000B 10.1.2.2) and keeps the clock on UTC; nothing is set by hand.',
     [r"""
timedatectl show -p NTPSynchronized --value
timedatectl show-timesync -p ServerName --value
"""],
     check='Verified on all three after the baseline: <code>yes</code> and <code>10.1.0.5</code>. Timezone stays <code>Etc/UTC</code> (the baseline does not change it).',
     nv=False)
step('5.6', 'Patch the OS one node at a time, and stop upgrades from restarting HA services on their own',
     'Fully patched base, automatic security updates on, but <b>never</b> an automatic restart of Open WebUI, keepalived, nginx or haproxy at a random time: on an HA node every such restart is an unplanned VIP failover. Order: B, then A (VIP moves to B and back), then the DB VM last in a quiet moment (its reboot = short outage). Run a VIP watcher from another host the whole time.',
     [('1. On all three VMs first: needrestart list-only + staggered, non-persistent upgrade timers (copy the files, do not echo them through nested shell quotes)', r"""
# /etc/needrestart/conf.d/90-owui.conf   (root:root 0644)
# OP #1055: never auto-restart services after package upgrades (HA nodes: a restart = unplanned VIP failover)
$nrconf{restart} = 'l';

# /etc/systemd/system/apt-daily-upgrade.timer.d/50-owui-stagger.conf   (root:root 0644)
#   owui-a 03:30, owui-b 04:30, owui-db 05:30 America/Denver  (A and B never together; DB after the 02:15/02:45 backups)
[Timer]
OnCalendar=
OnCalendar=*-*-* 03:30:00 America/Denver
RandomizedDelaySec=0
Persistent=false

sudo systemctl daemon-reload && sudo systemctl restart apt-daily-upgrade.timer
systemctl show apt-daily-upgrade.timer -p TimersCalendar -p RandomizedDelayUSec -p Persistent --value
# prove needrestart really reads it (evaluate the config the way needrestart does):
sudo perl -e 'our %nrconf; do "/etc/needrestart/needrestart.conf"; do $_ for sort glob("/etc/needrestart/conf.d/*.conf"); print "mode=$nrconf{restart}\n"'
"""), ('2. VIP watcher on an observer host (lab: the MCP VM), started before each node', r"""
# vip-watch.sh <seconds>: HTTPS /health through the VIP every 0.5 s, counts failures
CA=/usr/local/share/ca-certificates/clrootca.crt; end=$(( $(date +%s) + ${1:-300} )); ok=0; bad=0; first=""; last=""
while [ $(date +%s) -lt $end ]; do
  c=$(curl -s -m 2 -o /dev/null -w '%{http_code}' --cacert $CA --resolve chat.int.example.internal:443:10.1.0.169 https://chat.int.example.internal/health)
  if [ "$c" = 200 ]; then ok=$((ok+1)); else bad=$((bad+1)); t=$(date -u +%T.%N | cut -c1-12); [ -z "$first" ] && first=$t; last="$t($c)"; fi
  sleep 0.5
done
echo "VIP watch: ok=$ok fail=$bad first_fail=${first:-none} last_fail=${last:-none}"
"""), ('3. Per node (patch-node.sh app|db, as root), then reboot and wait', r"""
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
apt-mark hold docker.io docker-compose-v2 containerd runc            # 6.3 first: the upgrade must not restart Docker
apt-get install -y -qq curl jq; [ "$1" = db ] && apt-get install -y -qq python3-psycopg
apt-get update -qq
apt-get -y -qq -o Dpkg::Options::=--force-confold full-upgrade
apt-get install -y -qq unattended-upgrades
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /etc/apt/apt.conf.d/20auto-upgrades
systemctl enable --now unattended-upgrades
apt list --upgradable 2>/dev/null | tail -n +2 | wc -l; [ -f /var/run/reboot-required ] && echo reboot-required
systemctl reboot
# from the admin box: wait for SSH, then
until curl -s -o /dev/null -w %{http_code} http://127.0.0.1:8080/ready | grep -q 200; do sleep 5; done        # app node
docker inspect -f {{.State.Health.Status}} owui-postgres owui-redis                                            # DB VM
"""), ('4. After each node', r"""
uname -r; apt list --upgradable 2>/dev/null | tail -n +2 | wc -l
systemctl is-active open-webui nginx haproxy keepalived owui-ops-relay.socket docker wazuh-agent salt-minion sssd
findmnt -no SOURCE,FSTYPE /srv/owui-uploads
curl -s "http://127.0.0.1:8404/stats;csv" | awk -F, '/^owui_back,owui-/{print $2, $18}'        # both UP
journalctl -u keepalived -b | grep STATE | tail -2
# after the DB VM, on A and B: no stale handle, and writes still squash to 10055
timeout 10 sudo ls /srv/owui-uploads >/dev/null && echo x | sudo tee /srv/owui-uploads/.probe >/dev/null && stat -c %u:%g /srv/owui-uploads/.probe && sudo rm /srv/owui-uploads/.probe
""")],
     check='Verified 2026-11-24.<br>'
           '<b>All three:</b> kernel 6.8.0-151, 0 upgradable, no reboot pending; docker.io/docker-compose-v2/containerd/runc held (plus the baseline\'s salt hold); unattended-upgrades enabled; needrestart mode <code>l</code>; timers next 10:30 / 11:30 / 12:30 UTC with RandomizedDelay 0 and Persistent no.<br>'
           '<b>owui-b</b> (06:05-06:07:31): /ready 200 and rejoined haproxy.<br>'
           '<b>owui-a</b> (06:15-06:18:18): the upgrade restarted nothing (list-only works); B went MASTER at 06:17:12 and A took the VIP back at 06:18:16 (preempt). Watcher: <b>876 ok / 2 failed</b>, one at the handover and one at the handback.<br>'
           '<b>owui-db</b> (06:25-06:27:26): reboot 06:26:46, Postgres + Redis healthy 06:27:20, A /ready 06:27:23, B 06:27:26. Watcher: <b>~24 s outage</b> (06:26:56-06:27:20, 45 of 1111 failed). All app errors fall inside that window, 0 after. NFS on A and B: no stale handle, 78 files, write squashed to 10055:10055. Data intact (3 users / 387 chats / 78 files). Backup timers unchanged.',
     nv=False,
     note='<b>Gotchas hit in the lab:</b> '
          '(1) <b>Unplanned failover from unattended-upgrades:</b> after a reboot (Drill C) the stock <code>apt-daily-upgrade.timer</code> (<code>Persistent=true</code>, 60 min random delay) ran a catch-up upgrade on owui-a at 06:07, and needrestart then restarted open-webui and keepalived. The VIP jumped to B (1 failed request). That is why step 1 sets list-only restarts, fixed staggered times and <code>Persistent=false</code>; package postinst scripts may still restart their own service, but never on A and B at once. '
          '(2) <b>needrestart quoting:</b> the first write of <code>90-owui.conf</code> through nested <code>ssh "sudo bash -c \'printf ...\'"</code> quotes produced <code>\\{restart} = "l";</code>, a silently ignored line (effective mode still unset). Copy the file instead, and always run the Perl check, which prints <code>mode=l</code>. '
          '(3) A report line using <code>dpkg-query -W</code> for a package that is not installed aborts a <code>set -e</code> script; use <code>|| true</code>. '
          '(4) needrestart in list mode still prints "Services to be restarted"; nothing is restarted. The reboot handles it.')
step('5.7', 'Apply the fleet baseline (accounts, directory join, monitoring, logs, EDR, scanner, inventory)',
     'Lab: <code>deploy-vm</code> bootstrap + the Salt <code>salt-system-baseline</code> release through its GitLab pipeline. Secrets (one-time AD passwords) travel <b>only on stdin</b>, never in a script or on a command line.',
     [('a. Inventory rows (lab: Codex Registry); one run id for the whole build', r"""
python ~/.claude/bin/codex_registry.py upsert systems --skill deploy-vm --run-id deploy-vm-owui-1055-<UTC> \
  --key hostname=owui-a --field kind=vm --field ip=10.1.0.166 --field fqdn=owui-a.int.example.internal \
  --field os="Ubuntu 24.04.5 LTS" --field role="Open WebUI HA frontend A" --field vcpu:=4 --field ram_gb:=8 \
  --field lifecycle=active --field power_state=on --field ad_joined:=false --field last_verified_at=<UTC> \
  --field 'attributes.build:={"method":"deploy-vm","template":"Ubuntu_24.04_Server","datastore":"Host_1_Local"}' \
  --ref network_id=networks:subnet=10.1.0.0/24 --ref hosted_on_id=systems:hostname=10.1.1.25
"""), ('b. DNS A+PTR and a pre-created AD computer account on DC1 (dns-ad-owui.ps1 reads the OTP from stdin)', r"""
scp -i ~/.ssh/claude_admin dns-ad-owui.ps1 claude_admin@10.1.0.5:dns-ad-owui.ps1
OTP=$(python -c "import secrets,sys; sys.stdout.write(secrets.token_urlsafe(30))")      # never printed
printf '%s\n' "$OTP" | ssh -i ~/.ssh/claude_admin claude_admin@10.1.0.5 \
  "powershell -NoProfile -ExecutionPolicy Bypass -File dns-ad-owui.ps1 owui-a 10.1.0.166"
# script: $Otp=[Console]::In.ReadLine(); Add-DnsServerResourceRecordA -ZoneName int.example.internal -Name owui-a -IPv4Address <ip> -CreatePtr
#         New-ADComputer -Name OWUI-A -SamAccountName 'OWUI-A$' -DNSHostName owui-a.int.example.internal `
#           -Path 'OU=Ubuntu,DC=int,DC=example,DC=internal' -AccountPassword <OTP as SecureString> -Enabled $true
"""), ('c. AD join + login policy on the VM (join-ad.sh; same OTP alone on stdin)', r"""
scp -i ~/.ssh/claude_admin join-ad.sh claude_admin@10.1.0.166:/tmp/
printf '%s\n' "$OTP" | ssh -i ~/.ssh/claude_admin claude_admin@10.1.0.166 "sudo -n bash /tmp/join-ad.sh owui-a"; OTP=
# join-ad.sh does, as root:
#   apt-get install sssd-ad sssd-tools adcli krb5-user libnss-sss libpam-sss   (NEEDRESTART_MODE=l)
#   /etc/krb5.conf: default_realm int.example.internal, udp_preference_limit 0, rdns false, kdc dc1
#   printf '%s' "<OTP>" | adcli join --domain int.example.internal --domain-realm int.example.internal \
#     --domain-controller 10.1.0.5 --login-type computer --stdin-password --computer-name OWUI-A --host-fqdn owui-a.int.example.internal
#   /etc/sssd/sssd.conf written WHOLE, 0600: id_provider ad, ldap_sasl_authid OWUI-A$, access_provider simple,
#     simple_allow_groups = Domain Admins, Linux-Admins, dyndns_update False
#   pam-auth-update --enable mkhomedir; systemctl restart sssd
#   /etc/sudoers.d/91-ad-linux-admins  "%linux-admins ALL=(ALL:ALL) ALL"   (visudo -cf first)
#   /etc/ssh/sshd_config.d/60-agent-keys-only.conf  (Match User claude_admin,codex_admin -> PasswordAuthentication no)
#   /etc/ssh/sshd_config.d/65-ad-linux-admins-password.conf  (Match Group linux-admins -> PasswordAuthentication yes)
#   sshd -t && systemctl reload ssh
ssh ... 'sudo -n bash -c "adcli testjoin; klist -k -e /etc/krb5.keytab; id labadmin; id zz-no-such-user-9;
  sssctl user-checks -a acct -s sshd claude.admin; sssctl user-checks -a acct -s sshd svc-grafana-ldap;
  sudo -l -U labadmin; sshd -T -C user=claude_admin,host=x,addr=10.9.0.2 | grep passwordauthentication"'
"""), ('d. Salt minion (Windows checkouts are CRLF: strip CRs first), compare fingerprints, then accept', r"""
tr -d '\r' < salt-system-baseline/bootstrap/enroll-ubuntu.sh > enroll-ubuntu.sh
scp enroll-ubuntu.sh claude_admin@<ip>:/tmp/ && ssh claude_admin@<ip> "sudo -n bash /tmp/enroll-ubuntu.sh owui-a"
#   -> minion_id=owui-a master=10.1.0.40 version=3006.30  local: <guest key fingerprint>
ssh claude_admin@10.1.0.40 "sudo -n salt-key -f owui-a --out=json"    # must equal the guest fingerprint
ssh claude_admin@10.1.0.40 "sudo -n salt-key -y -a owui-a"
"""), ('e. Per-minion pillar on the master (back up top.sls first)', r"""
# /srv/salt-cluster-staging/pillar/environment_baseline/hosts/owui-a.sls  (root:salt 0640)
environment_baseline:
  network: devnet
  interface: ens33
  ad_mode: kerberos
  ad_joined: true
  logging:
    graylog_enabled: true
# top.sls (after cp -a top.sls top.sls.pre-<task>-<ts>):
#   "owui-a":
#     - match: list
#     - environment_baseline.hosts.owui-a
sudo salt owui-a saltutil.refresh_pillar; sudo salt owui-a pillar.get environment_baseline:network
"""), ('f. Baseline + Wazuh through the GitLab pipeline (manual jobs; project labadmin/salt-system-baseline)', r"""
ssh claude_admin@10.1.0.40 'sudo -n cat /srv/salt-cluster-staging/salt/environment_baseline/.baseline_commit'  # == pipeline sha
export MSYS_NO_PATHCONV=1
python gl_api.py POST /api/v4/projects/57/jobs/<deploy-canary id>/play '{"job_variables_attributes":[{"key":"TARGET_MINIONS","value":"owui-a"}]}'
python gl_api.py POST /api/v4/projects/57/jobs/<deploy-production id>/play '{"job_variables_attributes":[{"key":"TARGET_MINIONS","value":"owui-a,owui-b,owui-db"}]}'
python gl_api.py POST /api/v4/projects/57/jobs/<deploy-production id>/retry                       # the second apply must change nothing
python gl_api.py POST /api/v4/projects/57/jobs/<deploy-wazuh-canary id>/play '{"job_variables_attributes":[{"key":"TARGET_MINIONS","value":"owui-a"}]}'
python gl_api.py POST /api/v4/projects/57/jobs/<deploy-wazuh-production id>/play '{"job_variables_attributes":[{"key":"TARGET_MINIONS","value":"owui-b,owui-db"}]}'
python gl_api.py GET  /api/v4/projects/57/jobs/<id>/trace > job.log      # read the per-minion Salt JSON, not the job status
"""), ('g. node_exporter (Ubuntu package) + Prometheus target + scanner account', r"""
sudo apt-get install -y prometheus-node-exporter
sudo ufw allow from 10.1.0.80 to any port 9100 proto tcp comment 'Prometheus node exporter'
# on the Prometheus host: back up prometheus.yml, add owui-a/b/db.int.example.internal:9100 to job ubuntu-node-exporter,
#   docker exec prometheus promtool check config /etc/prometheus/prometheus.yml; docker kill -s HUP prometheus
# scanner account (public key copied from an existing host; fp SHA256:qe3emp4579g41a7ZBy9kE3d9pxXksf3Sk6vQ8IVjpn4):
sudo useradd -m -s /bin/bash nessus; sudo passwd -l nessus
sudo install -d -m 0700 -o nessus -g nessus /home/nessus/.ssh   # authorized_keys 0600 = scanner public key
echo 'nessus ALL=(ALL) NOPASSWD: ALL' > /tmp/n; sudo visudo -cf /tmp/n && sudo install -m 0440 /tmp/n /etc/sudoers.d/nessus
"""), ('h. Prove it', r"""
dig +short @10.1.0.16 owui-a.int.example.internal; dig +short @10.1.0.16 -x 10.1.0.166
ssh -o BatchMode=yes -o IdentitiesOnly=yes -i ~/.ssh/codex_admin codex_admin@<ip> 'sudo -n true'; echo rc=$?
logger -t owui-1055-baseline "graylog-arrival-probe $(hostname) $(date -u +%H%M%S)"     # then search Graylog for it
# from the scanner host, with its key:  ssh -i <scanner key> nessus@<ip> 'sudo -n true'; echo rc=$?
""")],
     check='Verified 2026-11-24:<br>'
           '<b>AD:</b> <code>Sucessfully validated join</code>; AES256/AES128 keys in the keytab; <code>id labadmin</code> resolves, <code>zz-no-such-user-9</code> is rejected (control); claude.admin gets <code>pam_acct_mgmt: Success</code>, svc-grafana-ldap gets <code>Permission denied</code> (control); <code>sudo -l -U labadmin</code> shows <code>(ALL : ALL) ALL</code>; agent accounts are <code>passwordauthentication no</code>, james is <code>yes</code> (control).<br>'
           '<b>DNS:</b> A + PTR answer from DC1 <b>and</b> DC2.<br>'
           '<b>Salt:</b> guest and master fingerprints match exactly before accept. Pipeline jobs: canary owui-a <b>30/30 ok, 24 changed</b>; production a/b/db 30/30 ok; the retry <b>30/30 ok, 0 changed on all three</b>.<br>'
           '<b>Wazuh:</b> 5/5 ok, agent 4.14.10-1, manager shows Active (051/052/053).<br>'
           '<b>Monitoring and logs:</b> Prometheus targets <b>up</b> (control ht-1 up); the logger probe arrived in Graylog from .166/.167/.168; <code>rsyslogd -N1</code> OK.<br>'
           '<b>SSH:</b> claude_admin and codex_admin key + sudo rc=0, wrong key rc=255 (control); the scanner key from .82 gets login+sudo rc=0, wrong user rc=255.<br>'
           '<b>Inventory:</b> rows 444/445/446 <code>applied</code>, accounts 821-832 <code>applied</code>.',
     nv=False,
     note='<b>Gotchas hit in the lab:</b> '
          '(1) Registry: <code>attributes.op</code> is 403 (skill may not write it); <code>attributes.build</code> must be a JSON object via <code>:=</code>, not a string or dotted keys. '
          '(2) <code>klist -k</code> shows no key types, use <code>klist -k -e</code>. <code>sssctl user-checks</code> run straight after an sssd restart can print nothing; wait a few seconds. '
          '(3) The Salt enroll script from a Windows checkout has CRLF endings (<code>set: pipefail: invalid option</code>); it stops before installing anything. Strip CRs and rerun. '
          '(4) Git Bash rewrites <code>/api/v4/...</code> into <code>C:/Program Files/Git/api/...</code> unless <code>MSYS_NO_PATHCONV=1</code>. '
          '(5) The deploy jobs are <code>allow_failure</code>, so a green job proves nothing: parse the per-minion Salt JSON in the trace. '
          '(6) Wazuh agents show <code>pending</code> for a few minutes after enrollment before turning Active. '
          '(7) Aria Logs (.202.11) is intentionally off in the lab, so Aria receipt is pending. '
          '(8) The reference host ht-1 had no <code>nessus</code> account; the standard plus ollama-1/sonar/git do, so it was added here. '
          '(9) james / labadmin live login can only be tested with James\'s own key; the key files carry the right fingerprint (<code>labadmin-github</code>).')
step('5.8', 'Create the DNS record for the sidecar ingress',
     'The app nodes reach the MCP VM by name so the TLS certificate validates. Forward A only: the MCP VM already has a PTR (its real name), and a second PTR on the same IP makes reverse lookups unpredictable.',
     [r"""
# On DC1 (PowerShell)
Get-DnsServerResourceRecord -ZoneName int.example.internal -Name owui-sidecars          # must be "not found"
Get-DnsServerResourceRecord -ZoneName 202.168.192.in-addr.arpa -Name 44                  # PTR ollama-1: keep it
Add-DnsServerResourceRecordA -ZoneName int.example.internal -Name owui-sidecars -IPv4Address 10.1.0.44 -TimeToLive 01:00:00
Get-DnsServerResourceRecord -ZoneName int.example.internal -Name owui-sidecars
"""],
     check='Verified: A 10.1.0.44, TTL 01:00:00, Timestamp empty (static, never scavenged); <code>getent hosts owui-sidecars.int.example.internal</code> returns 10.1.0.44 on .44, owui-a and owui-b.',
     nv=False)
end()

# ------------------------------------------------------------------ 6
section('s6', '6', 'Packages and version pins')
table(['VM', 'Package / image', 'Why', 'Pin'], [
    ['A, B, DB', '<code>docker.io</code>, <code>docker-compose-v2</code>', 'Container runtime and the <code>docker compose</code> plugin used by the systemd units', 'Ubuntu 24.04 archive version; record it and <code>apt-mark hold</code> (runtime upgrades go through the upgrade procedure). Old host ran Docker 29.1.3 without the compose plugin.'],
    ['A, B', '<code>nginx</code>', 'TLS termination, both server blocks', 'Ubuntu 24.04 archive (1.24.0 on the old host); patched monthly one node at a time'],
    ['A, B', '<code>haproxy</code>', 'Health-checked, sticky load balancing', 'Ubuntu 24.04 archive; record version'],
    ['A, B', '<code>keepalived</code>', 'VRRP VIP', 'Ubuntu 24.04 archive; record version'],
    ['A, B', '<code>nfs-common</code>', 'NFS client for uploads', 'Ubuntu 24.04 archive'],
    ['A, B', '<code>curl</code>, <code>jq</code>', 'Health checks (keepalived script, manual checks)', 'Ubuntu archive'],
    ['DB', '<code>nfs-kernel-server</code>', 'NFS export of uploads (host service, not a container)', 'Ubuntu 24.04 archive'],
    ['DB', '<code>python3-psycopg</code>, <code>zstd</code>, <code>gnupg</code>, <code>rsync</code>', 'Migration script (psycopg 3), backup script', 'Ubuntu archive'],
    ['A, B', 'Open WebUI image', 'The application', '<code>ghcr.io/open-webui/open-webui:v0.13.4@sha256:d5168bfbc28609eff5bea1b438dd864cf64d185cf6582c02244865e18385b901</code> (same digest as the old install)'],
    ['DB', 'Postgres + pgvector image', 'Database and vectors', '<code>pgvector/pgvector:0.8.6-pg16-bookworm@sha256:ccc6e83d6e35e931dc7c5def2022729d5a6c370318d099181995567ff1fb4d6b</code> (tag pushed 2026-08-13)'],
    ['DB', 'Redis image', 'Shared state', '<code>redis:7.4.11-bookworm@sha256:44960b3100c48159a66d28c18b0588c193492e25f7551d60e51dd464fc3eca5b</code> (tag pushed 2026-10-21)'],
])
p('Image rule: pin by digest, and pick a tag that was last pushed at least two weeks ago.')
step('6.1', 'Install packages on the app nodes (A and B)', 'Install only; nginx, haproxy and keepalived must <b>not</b> start until they are configured in section 9. A temporary <code>policy-rc.d</code> stops Debian from starting them during install.',
     [('as run (pkgs.sh frontend), as root on A and on B', r"""
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
apt-get update -qq
apt-get install -y -qq prometheus-node-exporter docker.io docker-compose-v2
ufw allow from 10.1.0.80 to any port 9100 proto tcp comment 'Prometheus node exporter'
printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d; chmod 0755 /usr/sbin/policy-rc.d
apt-get install -y -qq nginx haproxy keepalived nfs-common
rm -f /usr/sbin/policy-rc.d
systemctl disable --now nginx haproxy keepalived
dpkg-query -W prometheus-node-exporter docker.io docker-compose-v2 nginx haproxy keepalived nfs-common
systemctl is-enabled nginx haproxy keepalived; systemctl is-active nginx haproxy keepalived
docker compose version
""")],
     check='Verified 2026-11-24, same on A and B: prometheus-node-exporter 1.7.0-1ubuntu0.3, docker.io 29.1.3-0ubuntu3~24.04.2, docker-compose-v2 2.40.3+ds1-0ubuntu1~24.04.1, nginx 1.24.0-2ubuntu7.21, haproxy 2.8.30-0ubuntu0.24.04.2, keepalived 1:2.2.8-1build2, nfs-common 1:2.6.4-3ubuntu5.1. nginx/haproxy/keepalived are <code>disabled</code> + <code>inactive</code>; docker and node_exporter are <code>enabled</code> + <code>active</code>; <code>Docker Compose version 2.40.3+ds1-0ubuntu1~24.04.1</code>.',
     nv=False)
step('6.2', 'Install packages on the DB VM', 'Container runtime and the NFS server. The backup tools (zstd, gpg, rsync, flock) were already present in the template.',
     [('as run (pkgs.sh db), as root on the DB VM', r"""
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
apt-get update -qq
apt-get install -y -qq prometheus-node-exporter docker.io docker-compose-v2 nfs-kernel-server
ufw allow from 10.1.0.80 to any port 9100 proto tcp comment 'Prometheus node exporter'
for p in prometheus-node-exporter docker.io docker-compose-v2 nfs-kernel-server; do dpkg-query -W -f='${Package} ${db:Status-Status} ${Version}\n' "$p"; done
for t in zstd gpg gpgconf rsync flock; do command -v $t; done
""")],
     check='Verified: prometheus-node-exporter 1.7.0-1ubuntu0.3, docker.io 29.1.3-0ubuntu3~24.04.2, docker-compose-v2 2.40.3, nfs-kernel-server 1:2.6.4-3ubuntu5.1, all <code>installed</code>. nfs-server is <code>enabled active</code> per the package default with <b>0 exports</b> until 7.8. All five backup tools are found.',
     nv=False,
     note='<b>Gotcha:</b> a report loop that runs <code>dpkg-query</code> on a package that is not installed (e.g. nginx on the DB VM) under <code>set -e</code> aborts the script after the installs already succeeded; use <code>dpkg-query ... || echo not-installed</code>.')
step('6.3', 'Freeze the container runtime, add tools, record versions (run as part of 5.6 step 3)', 'Runtime upgrades go through the upgrade procedure (section 17), never through unattended-upgrades: an upgrade of docker.io/containerd/runc restarts every container on the node.',
     [r"""
sudo apt-mark hold docker.io docker-compose-v2 containerd runc
sudo apt-get install -y curl jq                       # app nodes and DB VM
sudo apt-get install -y python3-psycopg               # DB VM only (migration script)
{ dpkg-query -W docker.io docker-compose-v2 containerd runc nginx haproxy keepalived nfs-common nfs-kernel-server python3-psycopg curl jq linux-image-generic 2>/dev/null || true; } \
  | sudo tee /root/owui-ha-package-versions.txt
apt-mark showhold
"""],
     check='Verified on all three: <code>apt-mark showhold</code> = containerd, docker-compose-v2, docker.io, runc, salt-common, salt-minion. Versions recorded: docker.io 29.1.3-0ubuntu3~24.04.2, docker-compose-v2 2.40.3, containerd 2.2.1-0ubuntu1~24.04.4, runc 1.3.4-0ubuntu1~24.04.1, curl 8.5.0, jq 1.7.1, linux-image-generic 6.8.0-151.151 (A/B: nginx 1.24.0-2ubuntu7.21, haproxy 2.8.30, keepalived 2.2.8, nfs-common 2.6.4; DB: nfs-kernel-server 2.6.4, python3-psycopg 3.1.17-2).',
     nv=False,
     note='containerd and runc are held too, not only docker.io and docker-compose-v2: either one would restart all containers when upgraded.')
end()
