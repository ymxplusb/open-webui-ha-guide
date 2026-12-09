# Sections 13-15, rewritten from the P4 rehearsal + P5 cutover (2026-11-24, seat t1y). Exec'd by gen3.py.
# Every command below was run in the lab; nv=False only where it was proven. Evidence: out/p4-rehearsal.md, out/p5-cutover.md.

# ------------------------------------------------------------------ 13
section('s13', '13', 'Migrating an existing single-container SQLite install (only if you have one)',
        '<b>Optional path H2: only if an existing SQLite install must be carried over.</b> A new site with no old install skips this section and section 14.1-14.8 and uses <b>39</b> (fresh install on the empty Postgres) instead. '
        'There is no vendor one-step SQLite-to-Postgres or Chroma-to-pgvector converter. Method: let the pinned version create an empty schema on Postgres (node A alone), copy the data from a consistent SQLite snapshot with a verifying script, copy upload files to the NFS share, rewrite stored loopback URLs, then rebuild vectors. <b>Rehearse the whole section on the new VMs while the old install keeps serving users</b>, then repeat it for real in the cutover window (section 14). Scripts: <code>C:/Users/labadmin/Scripts/owui-ha/configs/migrate_sqlite_to_pg.py</code> and <code>configs/rehearse/00-07</code>. Lab timings (78 files, 386 chats, 183 MB SQLite): snapshot 4 s, transfer 15 s, reset 5 s, bootstrap 45 s, dry run 10 s, apply 18-26 s, uploads 15 s, start A 28 s, start B 32 s, URL update 1 s, knowledge reindex 9 s; per-file vector rebuild 633 s on one node (runs after users are back in).')
step('13.1', 'Inventory the old install (read-only)',
     'The new image must be the <b>same version and digest</b> as the old one, or the data will not fit the schema. Record counts and an API baseline to diff after migration.',
     [r"""
# on the old host
sudo docker inspect open-webui --format '{{.Image}} {{.Config.Image}}'
sudo du -sh /var/lib/open-webui/{webui.db,uploads,vector_db,cache} 2>/dev/null
sudo find /var/lib/open-webui/uploads -type f | wc -l
# API baseline (workstation; break-glass token in memory only): version, users, admin-visible models, model rows,
# tool servers (url, type, auth_type, sha256 of key, config.access_grants), terminals, Ollama URLs, functions, tools,
# knowledge, files, chats, groups, config-export keys  ->  baseline-pre.json   (lab script: scratch/t1y/p4_baseline.py)
"""],
     check='Digest equals OWUI_IMAGE (lab <code>sha256:d5168bfb…</code>). Lab: users 3, chat 386, chat_message 2108, file 78, model 300, model_history 349, access_grant 298, config 409, knowledge 1; admin-visible models 316; Chroma 78 collections (76 per-file, 1 knowledge base, 1 metadata), 12,930 vectors.',
     nv=False)
step('13.2', 'Prerequisites on the DB VM and the app nodes',
     'The migrator needs psycopg 3; the DSN lives in a root-only file and is never printed; a marker file declares the target database disposable (the reset script refuses without it).',
     [r"""
# DB VM
sudo apt-get install -y python3-psycopg                      # Ubuntu 24.04: psycopg 3.1.17
sudo install -d -m 750 /etc/open-webui
# /etc/open-webui/migration.env (root 0600), written from Vault creds/apps/openwebui/ha-db via stdin, never typed on a command line:
#   PG_DSN=postgresql://openwebui:<pg_password, URL-encoded>@127.0.0.1:5432/openwebui
sudo docker exec -u postgres owui-postgres psql -X -At -d openwebui -c "select count(*) from pg_tables where schemaname='public'"   # must be 0
echo "rehearsal-only: verified empty" | sudo tee /etc/open-webui/rehearsal-only
# both app nodes: preflight (checks NFS mount, env + node.env precedence, compose binds)
bash ~/owui-rehearsal/00-preflight-on-app.sh a      # on A ;  ... b on B
"""],
     check='psycopg imports; the DSN connects as <code>openwebui</code>, <code>superuser False</code>, 0 public tables; preflight prints "passed" on both nodes.',
     note='Scripts that run as the admin user must use <code>sudo test -f</code> for anything under <code>/etc/open-webui</code> (mode 0750 root): a plain <code>test -f</code> fails silently under <code>set -e</code>. Fixed in 00 and 02.',
     nv=False)
step('13.3', 'Stop both new app nodes', 'Nothing may write to the target database during reset and load.',
     [r"""
# on B, then A
sudo systemctl stop open-webui
sudo docker ps -q | wc -l          # 0
"""],
     check='Both inactive, no containers. (The unit has <code>SuccessExitStatus=130 143</code>; without it every planned stop shows the unit as failed, because <code>docker compose up --abort-on-container-exit</code> exits 130.)',
     nv=False)
step('13.4', 'Consistent SQLite snapshot from inside the running container',
     'The live database is in WAL mode: an outside sqlite3/Python process attached to it can damage it, and a file copy while it is written is inconsistent. SQLite\'s backup API run by Python <i>inside</i> the container reads it safely. (Lab: <code>rehearse/01-snapshot-on-ollama1.sh</code>, 4 s.)',
     [r"""
# on the old host, as the admin user
bash ~/owui-rehearsal/01-snapshot-on-ollama1.sh          # -> ~/owui-rehearsal/webui-snapshot.db (0600)
sha256sum ~/owui-rehearsal/webui-snapshot.db
"""],
     check='One file, no <code>-wal</code>/<code>-shm</code> beside it. Never open the staged copy with a normal <code>mode=ro</code> connection: the backup keeps WAL mode, so a read creates sidecars and the migrator (correctly) refuses it. Use <code>?mode=ro&amp;immutable=1</code> for any inspection.',
     nv=False)
step('13.5', 'Copy the snapshot to the DB VM (host to host through the workstation)', 'No SSH agent forwarding into the old host: anyone with root there could use the forwarded key.',
     [r"""
scp -3 -i ~/.ssh/claude_admin claude_admin@OLD:/home/claude_admin/owui-rehearsal/webui-snapshot.db \
                            claude_admin@DB:/home/claude_admin/owui-rehearsal/webui-snapshot.db
ssh DB 'chmod 600 ~/owui-rehearsal/webui-snapshot.db; sha256sum ~/owui-rehearsal/webui-snapshot.db'
ssh OLD 'rm ~/owui-rehearsal/webui-snapshot.db'           # after the hashes match
"""], check='SHA-256 identical on both hosts (lab rehearsal <code>3fbce047…</code>, cutover <code>0be8f7c6…</code>).', nv=False)
step('13.6', 'Reset the target database', 'Drops and recreates only the <code>openwebui</code> database and the vector extension. Postgres, Redis and NFS are untouched. (<code>rehearse/02-reset-postgres-on-db.sh --confirm-rehearsal-reset</code>; it refuses without the marker and the staged snapshot.)',
     [r"""
bash ~/owui-rehearsal/02-reset-postgres-on-db.sh --confirm-rehearsal-reset
"""], check='"Reset disposable openwebui database and created vector extension"; 0 public tables; <code>vector 0.8.6</code>.', nv=False)
step('13.7', 'Bootstrap the schema with A alone, then stop A',
     'The pinned version creates the exact schema and <code>alembic_version</code> the data must fit. On first start each node also downloads the embedding model into its local cache.',
     [r"""
# on A only (B stays stopped)
sudo systemctl start open-webui
until [ "$(curl -s -o /dev/null -w %{http_code} http://127.0.0.1:8080/health)" = 200 ]; do sleep 3; done
sudo systemctl stop open-webui
"""],
     check='Lab: 36-45 s. Postgres <code>alembic_version</code> equals the snapshot\'s (<code>9f6c2a8d1b43</code>); 54 public tables (53 from the source plus one app table); one auto-created admin from the env, which the migrator replaces.',
     nv=False)
step('13.8', 'Migrator: dry run, then apply',
     'The script orders tables by foreign keys, converts types, copies row by row in one transaction, verifies per-table row count and full-row checksum, resets sequences, and commits only if every table matches.',
     [r"""
sudo bash ~/owui-rehearsal/03-migrate-on-db.sh dry-run > dryrun.txt      # table / count / hash only, no row data
sudo bash ~/owui-rehearsal/03-migrate-on-db.sh apply   > apply.txt
grep -c 'match=True' apply.txt ; grep -c 'match=False' apply.txt         # 52 and 0
diff <(grep -o '^[a-z_]*: source=[0-9]* .*planned_hash=[0-9a-f]*' dryrun.txt | sed 's/ target_before=[0-9]*//') \
     <(grep -o '^[a-z_]*: source=[0-9]* .*planned_hash=[0-9a-f]*' apply.txt  | sed 's/ target_before=[0-9]*//')   # empty
sudo rm /etc/open-webui/rehearsal-only        # CUTOVER: right after the final apply succeeds
"""],
     check='"Committed verified target", 52 tables <code>match=True</code>, dry-run and apply hashes identical. Lab 18-26 s.',
     note='Do <b>not</b> use <code>cursor.executemany</code>: psycopg 3.1.17 runs it in pipeline mode and deadlocked on multi-MB chat rows (largest 13.4 MB). The server sat "idle in transaction" until <code>idle_in_transaction_session_timeout=5min</code> killed it (rolled back, 0 rows). The migrator now executes one row at a time in the same transaction.',
     nv=False)
step('13.9', 'Copy upload files to the NFS export',
     'Stream them read-only from the old host straight into the export directory on the DB VM, give them to the squash account, compare a SHA-256 manifest.',
     [r"""
# workstation
ssh OLD 'sudo tar -C /var/lib/open-webui/uploads -cf - .' | ssh DB 'sudo tar -C /srv/owui-uploads --no-same-owner -xf - && sudo chown -R 10055:10055 /srv/owui-uploads'
ssh OLD "sudo sh -c 'cd /var/lib/open-webui/uploads && find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum'"
ssh DB  "sudo sh -c 'cd /srv/owui-uploads && find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum'"
"""],
     check='Identical manifests (lab <code>96452556…</code>, 78 files, 16.5 MB, 3 s); <code>find /srv/owui-uploads -type f | wc -l</code> on A and B prints 78.',
     nv=False)
step('13.10', 'Start A, then B', 'B must not start until A is ready (only A runs schema migrations).',
     [r"""
sudo systemctl start open-webui; until [ "$(curl -s -o /dev/null -w %{http_code} http://127.0.0.1:8080/ready)" = 200 ]; do sleep 2; done   # A, then B
"""], check='Lab: A 28-30 s, B 32-54 s. Only startup errors allowed: "Cannot connect 127.0.0.1:87xx/81xx" until 13.11 rewrites the stored URLs.', nv=False)
step('13.11', 'Rewrite stored loopback URLs',
     'Run <code>rehearse/05-update-stored-urls.py</code> on A against 127.0.0.1:8080, with the admin token and the JADX bearer only in a root-only env file. It validates all 18 connections, rewrites 9 URLs (6 tools incl. Kali by <code>info.id</code>, 2 terminals, Ollama slot 0), sets the JADX key, and on readback verifies every URL, the key, and that <b>every</b> connection\'s <code>config.access_grants</code> is unchanged.',
     [r"""
# /root/owui-p4/admin.env (0600): OWUI_ADMIN_TOKEN=<break-glass session token>  JADX_BEARER=<Vault creds/apps/openwebui/sidecars#jadx_bearer>
sudo bash -c 'set -a; . /root/owui-p4/admin.env; set +a; python3 -I 05-update-stored-urls.py'           # dry run
sudo bash -c 'set -a; . /root/owui-p4/admin.env; set +a; python3 -I 05-update-stored-urls.py --apply'
"""],
     check='Dry run: "tool slots: [7, 12, 13, 14, 16] Kali slot: 17 … terminal slots: [0, 1] Ollama slot 0 updated: True"; apply: "Admin API readback verified". Connection grants live in <code>config.access_grants</code> (missing or empty = admin-only), not in a top-level field.',
     nv=False)
step('13.12', 'Rebuild vectors in pgvector',
     'Chroma vectors cannot be copied; they are rebuilt with the same embedding model and chunk settings (config table, copied by the migrator). The knowledge reindex covers knowledge bases; every other file needs a per-file reprocess. The per-file part is CPU-bound and <b>can run after users are let in</b>: attachments download meanwhile, only RAG over an old attachment is empty until its file is done.',
     [r"""
sudo bash -c 'set -a; . /root/owui-p4/admin.env; set +a; python3 -I 06-reindex-knowledge.py --apply'      # KB + metadata, before opening
# per-file (lab script scratch/t1y/p4_reprocess.py): POST /api/v1/retrieval/process/file {"file_id": id} for every file not already indexed
# then verify EVERY file has a collection and re-run the gaps one at a time:
sudo docker exec -u postgres owui-postgres psql -X -At -d openwebui -c \
 "select f.id from file f where not exists (select 1 from document_chunk c where c.collection_name='file-'||f.id)"
"""],
     check='Lab final: 17,706 chunks, 80 collections (78 per-file). Every collection that existed in the old Chroma has the <b>same chunk count</b>; the 2 extra were files that never had vectors in the old install.',
     note='Splitting the reprocess across A and B left 3 small files with HTTP 200 but no chunks; one-at-a-time re-run fixed them. Always run the gap query after a parallel reprocess.',
     nv=False)
step('13.13', 'Diff against the baseline, check remote allowlists, clean up',
     'The API diff must show only the intended URL/key changes. Any remote service that allowlists the old host by IP must also allow the new nodes.',
     [r"""
python -I p4_baseline.py post 10.1.0.169       # then diff baseline-pre.json baseline-post.json
grep -rn 10.1.0.44 /etc/nginx /opt/*/nginx* 2>/dev/null       # on every service the tools call (lab: Grafana .80, SonarQube .76)
# in-container list_tools for EVERY tool server from BOTH nodes, sending each connection's custom headers too
"""],
     check='Lab diff: only the 9 URLs and the JADX key differ; users, 316 models, chats, files, functions, tools, knowledge, groups, 462 config keys, every key hash and every grant identical. Lab found Grafana and SonarQube MCP allowing only the old host (403 from the nodes): added the two node IPs beside it, nginx -t, reload.',
     nv=False)
end()

# ------------------------------------------------------------------ 14
section('s14', '14', 'Go-live: names on the VIP (fresh site: 14.0 only; 14.1-14.8 = cutover from an old host)',
        '<b>Fresh site (no old install): do 14.0 only.</b> <b>Migration from an old host: skip 14.0 and do 14.1-14.8.</b> '
        'The tunnel reaches the origin by name, so the cutover is DNS only: the AD A record for CHAT_FQDN and the UDM static record for PUBLIC_FQDN both move to the VIP. Cloudflare ingress, CNAME, Access, WAF, the OIDC client and <code>WEBUI_URL</code> do not change. Lab outage 2026-11-24: <b>05:10:47 to 05:20:43 UTC = 9 min 56 s</b>, including a 5 min smoke test.')
step('14.0', 'Fresh site only: publish both names on the VIP (DNS, LAN record, tunnel route)',
     'With no old host there is nothing to freeze, migrate or move, and no TTL to lower: create the records pointing at the VIP from the start. '
     'Do it only after 11.5 passed through the VIP with <code>--resolve</code>, 39.3 closed sign-up, and 49 proved the configuration, because creating the records opens the site to users. '
     'The public name reaches the origin through the Cloudflare tunnel by name (<code>https://CHAT_FQDN</code>, SNI CHAT_FQDN, verified against the internal CA; 1, 9.8); the tunnel connectors are already allowed to the VIP on 443 by 10.2.',
     [('1. internal DNS: CHAT_FQDN -> VIP (PowerShell on a DC)', r"""
Add-DnsServerResourceRecordA -ZoneName int.example.internal -Name chat -IPv4Address 10.1.0.169 -TimeToLive 01:00:00
Clear-DnsServerCache -Force          # on each DC
Resolve-DnsName chat.int.example.internal -Server 10.1.0.5 ; Resolve-DnsName chat.int.example.internal -Server 10.1.0.16
"""), ('2. LAN resolver static record: PUBLIC_FQDN -> VIP (lab: UDM static DNS), so LAN users do not go out through Cloudflare', r"""
# UDM: Settings > Routing > DNS > Create Entry: chat.example.com  A  10.1.0.169
#   (API: POST /proxy/network/v2/api/site/default/static-dns  {"key":"chat.example.com","record_type":"A","value":"10.1.0.169","enabled":true})
"""), ('3. public name: Cloudflare tunnel route + Access (dashboard)', r"""
# Zero Trust > Networks > Tunnels > <your tunnel> > Public hostname > Add:
#   hostname chat.example.com  ->  service https://chat.int.example.internal
#   TLS: Origin Server Name chat.int.example.internal ; CA pool = the internal CA file on each connector (do NOT turn on No TLS Verify)
# Access > Applications: self-hosted app for chat.example.com with your policy; the OIDC redirect https://chat.example.com/oauth/oidc/callback must be reachable
# on each connector: the name must resolve to the VIP
getent hosts chat.int.example.internal            # -> 10.1.0.169
curl -s --cacert <internal CA file> -o /dev/null -w "%{http_code} verify=%{ssl_verify_result}\n" https://chat.int.example.internal/health
"""), ('4. smoke with real DNS, then (if not done in 11.5) enable for boot on A and B', r"""
for n in chat.int.example.internal chat.example.com; do curl -s --cacert int-EXAMPLE-CA.pem -o /dev/null -w "$n %{http_code}\n" https://$n/health; done
# browser: sign in on both names (SSO, LDAP, break-glass), one chat per model connection, one tool call; upload on one node, read on the other
sudo systemctl enable open-webui owui-ops-relay.socket nginx haproxy keepalived
""")],
     check='Both DCs answer the VIP for CHAT_FQDN; the LAN resolver answers the VIP for PUBLIC_FQDN; each connector resolves CHAT_FQDN to the VIP and gets <code>200 verify=0</code>; both names return 200 with real DNS; sign-in works on both names. Then 15 and 16.',
     nv=True,
     note='Not run in the lab: the lab names existed before the HA build and were moved (14.1-14.8); in the lab the chat route is not in either connector\'s local <code>/etc/cloudflared/config.yml</code> (checked read-only 2026-11-24), so take the route settings from your Cloudflare tunnel configuration. '
          'Keep the TTL at 1 h; the 5-minute TTL of 14.1 is only needed to move an existing record quickly.')
step('14.1', 'T-1h or earlier: lower the TTL to 5 min', 'The start of the outage must come at least one old TTL after this change.',
     [r"""
$r = Get-DnsServerResourceRecord -ZoneName int.example.internal -Name chat -RRType A
$n = $r.Clone(); $n.TimeToLive = [TimeSpan]::FromMinutes(5)
Set-DnsServerResourceRecord -ZoneName int.example.internal -OldInputObject $r -NewInputObject $n
"""], check='DC1 and DC2 answer TTL 300. Lab: changed 04:15Z, outage start held until 05:10Z so the DNS flip landed after old 1 h caches expired (05:16Z). The UDM record is already TTL 0.', nv=False)
step('14.2', 'Pre-flight through the VIP from a tunnel connector and the LAN', 'Proves certificates and both Host headers before anything moves.',
     [r"""
curl -s --cacert /etc/cloudflared/wazuh-origin-ca.crt --resolve chat.int.example.internal:443:10.1.0.169 \
     -H "Host: chat.example.com" -o /dev/null -w "%{http_code} verify=%{ssl_verify_result}\n" https://chat.int.example.internal/health   # on tunnel1
for n in chat.int.example.internal chat.example.com; do curl -s --cacert int-EXAMPLE-CA.pem --resolve $n:443:10.1.0.169 -o /dev/null -w "$n %{http_code}\n" https://$n/health; done
"""], check='All <code>200</code>, verify 0.', nv=False)
step('14.3', 'Freeze ONLY the old chat ingress, snapshot inside the container, stop the old app',
     'The old host\'s nginx also serves the sidecar ingress (:8443) the new nodes use, so do <b>not</b> stop nginx: unlink the chat vhosts and reload. (<code>rehearse/07-final-snapshot-on-ollama1.sh --confirm-final-cutover</code>: it asserts chat.int no longer answers on :443 AND :8443 still listens, else restores and refuses.)',
     [r"""
bash ~/owui-rehearsal/07-final-snapshot-on-ollama1.sh --confirm-final-cutover      # OUTAGE STARTS
ls /etc/nginx/sites-enabled                     # owui-sidecars only
sudo ss -ltn | grep -E ':443 |:8443 '           # only 10.1.0.44:8443
"""], check='rc 0, "Final snapshot staged; old chat vhosts disabled and old Open WebUI stopped; nginx (:8443) still running". Lab 12 s.', nv=False)
step('14.4', 'Move the ops-broker socket into the relay (MCP VM) and enable the relay on both nodes', 'Runbook: <code>configs/ollama1/ops-relay-v2-C3-runbook.md</code> (v2: ForceCommand bridge, no SSH forwarding).',
     [r"""
# MCP VM: install the socket drop-in, restart only openwebui-ops-broker.socket -> /srv/owui-ops-relay/run/broker.sock
# A, then B:
sudo systemctl enable --now owui-ops-relay.socket
"""], check='A real diagnostic through each node\'s socket returns live uptime (lab 1.1-1.8 s); later <code>docker exec open-webui test -S /app/backend/data/ops-socket/broker.sock</code> on both.', nv=False)
step('14.5', 'Run section 13 for real with the final snapshot', '13.5 to 13.12 (KB reindex inside the outage; per-file reprocess after users are in). Remove the rehearsal marker right after the apply.',
     [r"""
# lab cutover: transfer 05:11:23, reset 05:11:38, bootstrap 05:11:43, dry run 05:12:28, apply 05:12:38-05:13:04 (52/52),
# uploads 05:13:25, start A 05:13:40, start B 05:14:13, URLs 05:14:51, KB reindex 05:15:07-05:15:16
"""], check='Same checks as section 13; a <code>/ready</code> 200 on both nodes.', nv=False)
step('14.6', 'Move both DNS records to the VIP in the same minute', 'Then clear the DNS caches on both DCs and on each tunnel connector.',
     [r"""
# DC1 (PowerShell)
$r = Get-DnsServerResourceRecord -ZoneName int.example.internal -Name chat -RRType A
$n = $r.Clone(); $n.RecordData.IPv4Address = [ipaddress]'10.1.0.169'
Set-DnsServerResourceRecord -ZoneName int.example.internal -OldInputObject $r -NewInputObject $n; Clear-DnsServerCache -Force
# UDM: PUT /proxy/network/v2/api/site/default/static-dns/<CF_DNS_RECORD_ID>  (same object, value 10.1.0.169)
# DC2: Clear-DnsServerCache -Force ; wait for AD replication (repadmin from a UAC-filtered SSH session is denied)
# tunnel1 and tunnel2:
sudo resolvectl flush-caches; getent hosts chat.int.example.internal          # -> .169
"""], check='DC1, DC2 and the UDM answer the VIP for both names; exactly one A record on each DC; both connectors resolve the VIP. Lab: DC1 +4 s, UDM +6 s, DC2 about 1 min (replication).', nv=False)
step('14.7', 'Rolling restart of the tunnel connectors', 'Drops keepalive/websocket origin connections still open to the old host.',
     [r"""
sudo systemctl restart cloudflared
curl -s http://127.0.0.1:2000/metrics | awk '/^cloudflared_tunnel_ha_connections /{print $2}'      # 4 before the next connector
"""], check='4 HA connections on each connector (lab tunnel1 05:17:38, tunnel2 05:17:44).', nv=False)
step('14.8', 'Smoke test, end of outage, enable for boot', 'Real DNS, no overrides.',
     [r"""
# both names /health and the OIDC chain; public via the Cloudflare edge; one chat per Ollama backend; every tool from both containers;
# Systems Admin SSH via the broker socket; upload on B -> read on A
sudo systemctl enable open-webui        # A and B, once the smoke passes
systemctl is-enabled open-webui owui-ops-relay.socket nginx haproxy keepalived; grep ' /srv/owui-uploads ' /etc/fstab
"""], check='Lab: all pass, public requests seen arriving from tunnel2 in the new node\'s nginx log; James signed in via Keycloak on both names. Leave the old app stopped and the vhosts unlinked (nothing deleted) until sign-off; consider <code>systemctl disable open-webui</code> on the old host so a reboot does not start it.', nv=False)
end()

# ------------------------------------------------------------------ 15
section('s15', '15', 'Tests and failover drills',
        'Run in the rehearsal (hosts-file pinning) and again after cutover. Full plan: <code>out/kimi-testplan.md</code>; lab results: <code>out/p4-rehearsal.md</code>, <code>out/p5-cutover.md</code>.')
step('15.1', 'Health of both nodes, haproxy and the VIP', 'Basic state before anything else.',
     [r"""
for ip in 10.1.0.166 10.1.0.167; do ssh $ip 'curl -s -o /dev/null -w "%{http_code} " http://127.0.0.1:8080/ready; curl -s "http://127.0.0.1:8404/stats;csv" | awk -F, '"'"'$1=="owui_back" && $2!="BACKEND" {printf "%s=%s ", $2, $18}'"'"'; ip -4 -br addr show ens33 | grep -c 10.1.0.169'; done
"""], check='Both 200; both haproxy instances show <code>owui-a=UP owui-b=UP</code>; the VIP on exactly one node.', nv=False)
step('15.2', 'Sign-in: SSO on both names and break-glass', 'Different config paths (OIDC env, local auth).',
     [r"""
# browser: chat.int -> bounces to the public name -> Keycloak -> existing account and chats; same on the public URL
curl -s -o /dev/null -w '%{redirect_url}\n' https://chat.example.com/oauth/oidc/login     # -> keycloak …/realms/devnet … code_challenge_method=S256
# break-glass: POST /api/v1/auths/signin with the JSON on stdin (never on the command line)
"""], check='Lab: James signed in via Keycloak on both names after cutover; break-glass returns id <code>c6b3f143…</code> role admin on both names; a wrong password returns 400.', nv=False)
step('15.2b', 'LDAP member sign-in', 'Only if LDAP stays enabled as a fallback.',
     [r"""
# LDAPS transport from each container:
sudo docker exec open-webui python3 -c "import ssl,socket; c=ssl.create_default_context(cafile='/etc/open-webui/int-EXAMPLE-CA.crt'); s=c.wrap_socket(socket.socket(),server_hostname='dc1.int.example.internal'); s.connect(('dc1.int.example.internal',636)); print(s.version())"
# then a member signs in with the LDAP form; a non-member is refused
"""], check='Transport proven in lab (TLSv1.3 from both containers). A real member sign-in was not performed (needs a user password; STIG lockout after 3 failures).')
step('15.3', 'Chat on every backend, every tool, RAG, uploads across nodes', 'Data and integrations on both nodes.',
     [r"""
# streaming chat per Ollama backend (never .220 models that evict production)
# tools: in-container MCP list_tools / OpenAPI spec with the stored keys AND custom headers, from A and from B
# RAG: POST /api/v1/retrieval/query/collection on the knowledge base and on one file collection, on each node
# upload via A (127.0.0.1:8080), read via B, compare sha256; download a migrated file from both; delete the test file
"""], check='Lab: ollama-1 and .220 PONG (.221 failed even directly, Luna asleep: both outside this system); ghidra 42, jadx 32, veeam 49, wazuh 14, burp 27, kali 12, grafana 89, sonarqube 29, gitlab 35, graylog 34 from both nodes; RAG 3 runbook chunks on both; cross-node file byte-identical.', nv=False)
step('15.4', 'Drill A: stop Open WebUI on the node serving you, mid-answer', 'haproxy drains it and the next request goes to the peer.',
     [r"""
sudo systemctl stop open-webui      # on the node in your OWUISRV cookie, while a long answer streams; then start it again
"""], check='Lab: the in-flight answer finished during the 30 s graceful stop (stop took about 70 s); the next prompt with the same token and the stale cookie returned 200 on the peer in 0.5 s; still signed in.', nv=False)
step('15.5', 'Drill B: stop keepalived (or nginx) on the VIP holder', 'keepalived moves the VIP to the peer.',
     [r"""
while true; do curl -s -m 2 -o /dev/null -w '%{http_code}\n' https://chat.int.example.internal/health; sleep 0.25; done     # workstation
sudo systemctl stop keepalived      # on the VIP holder; later start it again
"""], check='Lab: stopping keepalived moved the VIP with 0 of 36 probes failed both ways. Stopping nginx instead caused about 5.4 s of failures (track script detection 2 s x fall 3; kept by decision). VIP returns to A on restart (preempt).', nv=False)
step('15.6', 'Drill C: hard power-off of the VIP holder', 'Simulates a host or VM crash.',
     [r"""
govc vm.power -off -force /example/vm/Applications/owui-a        # during probe loops on both names + an authenticated check
# 30 s later:
govc vm.power -on /example/vm/Applications/owui-a
"""], check='Lab 2026-11-24 05:58:51Z: VIP moved to owui-b; about 13-14 s of failed probes on chat.int, the public name and the authenticated check (VRRP takeover plus haproxy on B marking the dead backend down, 3 x 3 s); the same session token kept working. owui-a <code>/ready</code> 200 54 s after power-on, took the VIP back (preempt, prio 150) with 0 failed probes; both haproxy show both backends UP; all services active, NFS mounted.', nv=False)
step('15.7', 'Drill D: database VM unavailable (expected outage)', 'Confirms the documented failure mode: the DB VM is a single point of failure, both nodes go not-ready together and recover on their own. Lab evidence is the owui-db patch <b>reboot</b> in 5.6 (planned, graceful), not a hard power-off.',
     [r"""
# lab: the planned owui-db reboot during OS patching (5.6), with vip-watch.sh (5.6 step 2) running on an observer host
sudo systemctl reboot                                                   # on the DB VM, in a quiet window
# watch from each app node
until curl -fsS -o /dev/null http://127.0.0.1:8080/ready; do sleep 1; done; date -u +%T
# after: NFS has no stale handle on A and B
timeout 10 sudo ls /srv/owui-uploads >/dev/null && echo nfs-ok
"""], check='Lab 2026-11-24: reboot 06:26:46Z; VIP watcher saw a <b>~24 s outage</b> (06:26:56-06:27:20Z, <b>45 of 1111</b> probes failed); Postgres + Redis healthy 06:27:20; A <code>/ready</code> 06:27:23 and B 06:27:26, i.e. both within 6 s of the DB being healthy, with no restart of Open WebUI. All app errors fall inside that window, 0 after. NFS on A and B: no stale handle, 78 files, writes still squashed to 10055:10055; data intact (3 users / 387 chats / 78 files).', nv=False,
     note='Not yet observed: a hard power-off or a longer DB outage. Expect the same shape (both <code>/ready</code> 503, haproxy marks both DOWN, the VIP does not move because keepalived tracks nginx, not <code>/ready</code>), but the NFS <code>hard</code> mount will block file I/O for the duration instead of failing.')
step('15.8', 'Cross-node websocket events', 'Proves Redis fan-out.',
     [r"""
# Socket.IO client inside the B container (connected to B, admin token), then on A: create a chat and run
# POST /api/chat/completions with that chat_id, a message id and session_id = the B client's sid
"""], check='Lab: 63 events received on B (response:completion 53, chat:completion 5, chat:active, chat:list, chat:outlet) for a completion processed on A; the chat then read and deleted via B.', nv=False)
end()
