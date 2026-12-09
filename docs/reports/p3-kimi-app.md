# OP #1055 Phase 3: owui-a / owui-b prepared (seat t1y, session labadmin-6c)

2026-11-24 ~03:00-03:45 UTC. Brief `briefs/p3-kimi-app-nodes.md`. Changes only on owui-a .166 / owui-b .167, Vault writes under
`creds/apps/openwebui/*`, read-only on .44. **Open WebUI NOT started** (unit installed, disabled, inactive; 0 containers).
Chat DNS, the UDM record, Cloudflare and the .44 ops-broker socket were not touched.
Labels: **[V]** verified by command output · **[I]** inference.

## State at hand-off [V]

| | owui-a 10.1.0.166 | owui-b 10.1.0.167 |
|---|---|---|
| OS / NIC | Ubuntu 24.04.5, kernel 6.8.0-149, **ens33** | same |
| certs `/etc/nginx/ssl/chat.int…` (req 198) + `chat.example.com…` (req 238) | key 0600 root; files byte-identical to .44; key pub == cert pub | same |
| int-EXAMPLE-CA in system trust | `/usr/local/share/ca-certificates/clrootca.crt` (sha256 6b9be3b6… = .44) | same |
| `/etc/open-webui/open-webui.env` 0600 | 78 vars; 59 values identical to .44, `HOST` + `OLLAMA_BASE_URLS` changed, 17 new | **identical to owui-a** |
| `/etc/open-webui/node.env` 0600 | `ENABLE_DB_MIGRATIONS=true` | `ENABLE_DB_MIGRATIONS=false` |
| CA bundle mounts | `int-EXAMPLE-CA.crt`, `oidc-ca-bundle.crt` = .44 (sha256 6b9be3b6… / 629f280e…) | same |
| compose `/etc/open-webui/compose/compose.yaml`, unit `open-webui.service` | `config -q` OK; unit **disabled / inactive** | same |
| image `open-webui@sha256:d5168bfb…` | pulled, Id/size = .44 (1,645,066,701 B) | same |
| NFS `/srv/owui-uploads` | `10.1.0.168:/srv/owui-uploads` nfs4 vers=4.2 hard, from fstab | same; cross-node file test OK |
| jar `/srv/owui-samples/jar-samples/graylog-plugin-enterprise-7.2.2.jar` | 0444 root, sha256 9da2e703… = .44 | same |
| nginx (chat + chat-public), haproxy, keepalived | active + enabled; `nginx -t`, `haproxy -c`, `keepalived --config-test` OK | same |
| VIP 10.1.0.169 | **MASTER (holds VIP)**, effective prio 90 (150-60: Open WebUI down) | BACKUP, prio 40 |
| ufw | 443 .84/.85; 80,443 10.1.0.0/16 + 10/8; 8080 .166/.167; VRRP from peer; (22, 9100 pre-existing) | same (VRRP from .166) |
| owui-db reachability | 5432 / 6379 / 2049 OPEN | same |

## Results per brief item

1. **Certs** [V]: copied .44 -> node via an ssh pipe, with no file on this box and no output. Proof: `openssl pkey -pubout | sha256` == `openssl x509 -pubkey | sha256`
   on every host (chat.int `cbdb441a…`, public `2aa72218…`), and file hashes are identical to .44. The .44 cert files hold the **leaf only** (no chain),
   so I mirrored them exactly. Clients already trust int-EXAMPLE-CA (GPO / cloudflared caPool). Added int-EXAMPLE-CA to the node trust stores for the curl checks.
2. **Env / compose** [V]: rendered in memory from .44's env (KEEP), the template (CHANGED/NEW) and Vault `creds/apps/openwebui/ha-db`
   (`pg_password`, `redis_password`, URL-quoted). It was pushed via stdin and checked by whole-file sha256 and by per-variable hash vs .44
   (59/61 identical; the 2 differences are the intended `HOST`, `OLLAMA_BASE_URLS`). `pg_superuser_password` is **not** on the app nodes.
   `docker compose config` shows `ENABLE_DB_MIGRATIONS` "true"/"false", `PGVECTOR_CREATE_EXTENSION` "false", `FORWARDED_ALLOW_IPS`
   127.0.0.1,.166,.167, `HOST` 0.0.0.0, `VECTOR_DB` pgvector, `WEBSOCKET_MANAGER` redis, `STORAGE_PROVIDER` local.
3. **NFS** [V]: fstab line from `configs/compose/owui-app/fstab.owui-uploads` (IP filled in). A file written as root on owui-a landed as 10055:10055
   (all_squash), was readable on owui-b and deleted from owui-b; the share is empty again.
4. **jar** [V]: streamed .44 -> each node (~14 s each), sha256 `9da2e703e8d8de1497e1e3b8fc65eda7c8ff52954660e41b04e94f590feae301` on all three, 327,351,082 B, 0444 root.
5. **LB/VIP** [V]: .169 checked free first (no ping, ARP INCOMPLETE, no DNS on DC1, and a 6 s `tcpdump ip proto 112` saw **no VRRP on the VLAN**).
   VRRP password: new, 8 chars (keepalived PASS auth only uses 8), Vault **`creds/apps/openwebui/keepalived#vrrp_pass`** (create-only),
   rendered on each node from stdin. Verified: the `auth_pass` line hash == Vault, and the password appears on exactly 1 line.
   **Failover test**, observed from .44 (ARP + HTTPS via the VIP):

   | Step | VIP holder | MAC .44 sees for .169 | HTTPS via VIP, both names |
   |---|---|---|---|
   | start | owui-a | 02:00:00:81:c4:0d (owui-a) | 503, ssl_verify 0 |
   | `systemctl stop keepalived` on owui-a | **owui-b** | 02:00:00:81:35:14 (owui-b) | 503, ssl_verify 0 |
   | `systemctl start keepalived` on owui-a | **owui-a** (preempt, 03:25:02 MASTER / b BACKUP same second) | 02:00:00:81:c4:0d | 503, ssl_verify 0 |

   503 = haproxy has no live backend (Open WebUI not running): **expected**. TLS verified against int-EXAMPLE-CA for chat.int AND chat.example.com through the VIP.
   I didn't get a precise failover time (`bc` is missing on this box). Use the keepalived journal timestamps at rehearsal.
6. **Sidecars from the nodes** [V]: owui-a (owui-b identical unless noted). TLS `Verify return code: 0`; `owui-sidecars` -> 10.1.0.44.

   | Request | Code | Meaning |
   |---|---|---|
   | `GET /` | 404 | catch-all |
   | `GET /ollama/api/version` | **200** `{"version":"0.40.16"}`, `/api/tags` = 3 models | full path works (no auth upstream) |
   | `GET /burp/openapi.json` no key | 401 | reached mcpo (strict-auth); nginx allowlist passed |
   | `GET /kali/openapi.json` no key | 401 | reached Kali mcpo |
   | `GET /wazuh/openapi.json` no key | **200** | reached the bridge with loopback Host and no Origin (403 would mean the rewrite failed); the spec is public on loopback too, tool calls need the key |
   | `POST /ghidra/mcp` initialize, no key | 401 | reached Ghidra MCP (Host allowlist passed) |
   | `POST /veeam/mcp` initialize, no key | 401 | reached vbr_mcp |
   | `POST /jadx/mcp` no key / bogus key | 401 / 401 | nginx bearer gate |
   | `POST /jadx/mcp` + Vault `jadx_bearer` (header on stdin) | **200** (owui-a) | full path incl. bearer. owui-b got 401 because that run sent **no** key (no stdin), not a failure |
   | `GET /term/coding/openapi.json`, `/term/antigravity/openapi.json` | 200 / 200 | reached both terminals |
   | TCP / HTTP `10.1.2.220:11434` | OPEN / 200 | GB10-1 reachable from DevNet nodes |
   | TCP / HTTP `10.1.2.221:11434` | OPEN / 200 | GB10-2 reachable |
   | TCP `10.1.2.20:11434` (Luna) | CLOSED/timeout | **same from .44** (no ping either): Luna is asleep (wakes only by magic packet, memory `project-luna-gpu`). Not a node or firewall issue; not woken |
   | TCP `10.1.0.44:11434` | OPEN | direct Ollama also reachable (not used: config uses :8443/ollama) |

   Not done here (needs Open WebUI running): authenticated calls for burp/wazuh/ghidra/veeam/kali/terminals with their stored keys.
   That's the rehearsal's in-app tool test.

## Changes to repo files (configs/) made in this phase

| File | Change |
|---|---|
| `configs/keepalived-owui-{a,b}.conf` | `OWUI_A_IP/B` -> .166/.167, `VIP` -> 10.1.0.169/24, **`interface ens192` -> `ens33`** (verified), header notes; `VRRP_PASS_ENV` is still the only placeholder and appears ONCE (see F-P3-1) |
| `configs/haproxy.cfg` | `OWUI_A_IP/B` -> real IPs |
| `configs/compose/owui-app/fstab.owui-uploads` | `OWUI_DB_IP` -> 10.1.0.168 |
| `configs/compose/owui-app/open-webui.env.template` | `OWUI_DB_IP` -> .168; Vault refs `…/postgres#openwebui_password` -> **`…/ha-db#pg_password`**, `…/redis#password` -> **`…/ha-db#redis_password`** (Henry: ha-db replaces both) |
| `configs/compose/owui-app/compose.yaml` | `env_file` entries now long form with **`format: raw`**, see F-P3-2 |

## Findings / deviations

- **F-P3-1 (fixed).** The keepalived template had the token `VRRP_PASS_ENV` in its **header comment** too, so the first render wrote the password into a
  comment line as well (file root 0600, nothing printed). I reworded the header and re-rendered from the **same** Vault value (no new secret). Verified: the password is on exactly 1 line.
  Lesson for the guide: a render token must appear only where the value goes.
- **F-P3-2 (prevented).** Compose `env_file` (default format) strips quotes and interpolates `$VAR`, while today's `docker run --env-file` on .44 is literal.
  Today no .44 value contains `$ " ' \ #` or a backtick (counted, not printed), so nothing would have broken yet. Set `format: raw` so a future secret can't be silently altered.
  Compose 2.40.3 on the nodes accepts it (`config -q` OK).
- **F-P3-3 (note).** The template's KEEP lines name **proposed** Vault paths `creds/apps/openwebui/{app,ldap,oidc}` that do **not exist** (404).
  Today's real locations per memory: OIDC client secret `creds/apps/keycloak/clients/openwebui-devnet`, local admin `creds/apps/openwebui/devnet`.
  The node env takes these values from .44's file (correct). Only the template's documentation is wrong; whoever owns the template should fix the references.
- **F-P3-4 (note).** `secrets.env.template` / `RESTORE.md` still name `creds/apps/openwebui/postgres|redis` (Henry flagged it; his files).
- **F-P3-5 (expected).** Keepalived health check fails on both nodes until Open WebUI runs (exit 7 = curl connection refused), so priorities are 90/40. owui-a is
  still MASTER. Once Open WebUI is up on both, priorities return to 150/100.
- Ubuntu's `/etc/nginx/sites-enabled/default` was removed (E1); `sites-enabled` = `chat` only.
- `/run/owui-ops-relay` was created empty (compose bind source). The relay itself is the cutover seat's job.

## Rollback (per node; nothing here touches production)

```
sudo systemctl disable --now keepalived nginx haproxy        # VIP disappears; no DNS points at it yet
sudo umount /srv/owui-uploads && sudo cp /root/owui-p3-1055/fstab.before /etc/fstab
sudo tar -xzf /root/owui-p3-1055/before/etc-before.tgz -C /etc   # nginx, haproxy, keepalived, sysctl.d as before
sudo rm /etc/sysctl.d/99-owui-vip.conf; sudo sysctl --system
sudo ufw status numbered   # delete rules 3-9 (#1055 comments); before: /root/owui-p3-1055/before/ufw-before.txt
sudo rm -rf /etc/open-webui /etc/systemd/system/open-webui.service /srv/owui-samples /etc/nginx/ssl/chat*.{crt,key}
sudo docker image rm ghcr.io/open-webui/open-webui@sha256:d5168bfb…
Vault: creds/apps/openwebui/keepalived (new in this phase)
```

## Commands as run (in order; secrets = `<placeholders>`)

`A` = `ssh -i ~/.ssh/claude_admin claude_admin@10.1.0.166`, `B` = `…@.167`, `S` = `…@.44`. All remote commands use `sudo -n`.
Helper files in `scratch/t1y/` (no secrets in any): `render_secret.py`, `vrrp_secret.py`, `vrrp_verify.py`, `p3_edge_install.sh`, `p3_sidecar_curls.sh`,
`p3_jadx_header.py`, `p3_env_render.py`, `envhash.py`.

**0. Probe** → both Ubuntu 24.04.5, NIC ens33, sudo OK, nginx 1.24 / haproxy 2.8.30 / keepalived 2.2.8 / nfs-common / compose 2.40.3 installed, docker active, ufw only 22 + 9100.

**1. Certs** (per node, per name `chat.int.example.internal`, `chat.example.com`)
```
A: install -d -m 755 -o root -g root /etc/nginx/ssl
S 'sudo cat /etc/nginx/ssl/<name>.key' | A "sudo sh -c 'umask 077; cat > /etc/nginx/ssl/<name>.key'; chown root:root; chmod 600"
S 'sudo cat /etc/nginx/ssl/<name>.crt' | A "sudo sh -c 'umask 022; cat > /etc/nginx/ssl/<name>.crt'; chmod 644"
each host: openssl pkey -in <key> -pubout | sha256sum  ==  openssl x509 -in <crt> -pubkey -noout | sha256sum ; sha256sum <key> <crt>
  -> identical on .44/.166/.167 (cbdb441a… / 2aa72218…), key 600 root
S 'cat /usr/local/share/ca-certificates/clrootca.crt' | A 'sudo tee <same path> >/dev/null; update-ca-certificates'   -> "done.", sha 6b9be3b6…
```
**4. jar**
```
A: install -d -m 755 /srv/owui-samples/jar-samples
S 'cat /srv/reverse-engineering/samples/graylog-plugin-enterprise-7.2.2.jar' | A 'sudo sh -c "cat > …/.graylog-plugin-enterprise-7.2.2.jar.part"; mv to final name; chmod 444; chown root:root; sha256sum'
  -> 9da2e703… (= .44 sha256 of both its copies), 327351082 444 root, ~14 s
```
**5. VIP / LB**
```
A: ping .169 (no reply); ip neigh .169 -> INCOMPLETE; DC1 Get-DnsServerResourceRecord: nothing on .169
A: timeout 6 tcpdump -i ens33 -nn "ip proto 112" -> 0 packets (no VRRP on the VLAN)
(workstation) sed in configs: OWUI_A_IP/B, VIP, ens192->ens33 ; scp keepalived-owui-<x>.conf + render_secret.py -> /root/owui-p3-1055/ (0700)
vrrp_secret.py: Vault LDAP login; GET creds/data/apps/openwebui/keepalived -> 404; v = 8 random [A-Za-z0-9];
  POST {options:{cas:0}, data:{vrrp_pass:<v>,...}} -> 200 v1
  per node: ssh '<node>' 'sudo python3 -I render_secret.py keepalived.conf.tpl /etc/keepalived/keepalived.conf VRRP_PASS_ENV' <<< <v>
  -> "replaced 2"  (F-P3-1: one was the header comment)
  FIX: header reworded; template re-staged; re-render from the SAME Vault value -> "replaced 1"
vrrp_verify.py: sha256(auth_pass line) == sha256 from Vault -> True both; grep -cF -f /dev/stdin <<< <v> -> 1 line both; 600 root
p3_edge_install.sh (each node, root): tar /etc/{nginx,haproxy,keepalived,sysctl.d} + ufw status -> /root/owui-p3-1055/before/
  install 99-owui-vip.conf; sysctl -p -> ip_nonlocal_bind=1
  install nginx-chat.conf -> sites-available/chat; ln sites-enabled/chat; rm sites-enabled/default; nginx -t -> ok
  install haproxy.cfg; haproxy -c -> "Configuration file is valid"
  keepalived --config-test -> rc 0
  ufw allow from .84 / .85 to any port 443 proto tcp; ufw allow from 10.1.5.0/16 and 10.0.0.0/8 to any port 80,443 proto tcp;
  ufw allow from .166 / .167 to any port 8080 proto tcp; ufw allow proto vrrp from <peer> to any   -> 7x "Rule added"
A then B: systemctl enable --now haproxy nginx; systemctl enable --now keepalived -> active active active
  journal A: chk_owui_stack exit 7, prio 150->90, "Entering MASTER STATE"; B: prio 100->40, BACKUP; .169 on A
failover (observer = .44: ip neigh flush .169; ping; ip neigh; curl --cacert clrootca --resolve <name>:443:10.1.0.169 https://<name>/health)
  A: systemctl stop keepalived -> .169 on B, MAC 02:00:00:81:35:14, 503/verify 0 both names
  A: systemctl start keepalived -> 03:25:02 A MASTER, B BACKUP; MAC 02:00:00:81:c4:0d; 503/verify 0
```
**6. Sidecars** (`p3_sidecar_curls.sh` on A with the JADX header on stdin via `p3_jadx_header.py`, plus on B without it) → table above.
Luna cross-check from .44: TCP .50.20:11434 CLOSED, ping no reply.

**3. NFS**
```
(workstation) fstab.owui-uploads: OWUI_DB_IP -> 10.1.0.168
each node: cp -p /etc/fstab /root/owui-p3-1055/fstab.before; append the line (only if absent); install -d /srv/owui-uploads;
  systemctl daemon-reload; mount /srv/owui-uploads; findmnt -> 10.1.0.168:/srv/owui-uploads nfs4 vers=4.2,hard,…
A: echo written-on-owui-a | tee /srv/owui-uploads/p3-nfs-check-<ts>.txt -> owner 10055:10055 (all_squash)
B: cat <file> -> "written-on-owui-a"; rm <file> -> ok ; A: ls -A | wc -l -> 0
```
**2. Env / compose / image**
```
names only: template 78 names vs .44 61 -> every .44 name is in the template; 17 template-only = the NEW HA vars
  (first diff attempt was wrong: CRLF from Python on Windows; fixed with tr -d '\r')
(workstation) template: OWUI_DB_IP->.168; postgres/redis Vault refs -> ha-db#pg_password / ha-db#redis_password
(workstation) compose.yaml env_file -> long form, format: raw (F-P3-2)
p3_env_render.py: S 'sudo cat /etc/open-webui/open-webui.env' (in memory) ; count values with risky chars -> 0
  Vault GET creds/data/apps/openwebui/ha-db (pg_password, redis_password; URL-quoted into the URLs)
  first run: assertion stopped it BEFORE any push (it matched "${VAULT" in a template COMMENT); fixed to check value lines only
  render -> KEEP 59 / CHANGED 2 / NEW 17 = 78 names, no ENABLE_DB_MIGRATIONS in the common file
  per node: install -d -m 750 /etc/open-webui; stdin -> "umask 077; cat > /etc/open-webui/open-webui.env"; chmod 600
  sha256 on node == sha256 of render -> True both
envhash.py on .44/A/B (name + sha256(value) only): A and B 59/61 equal to .44; differ = HOST OLLAMA_BASE_URLS; A == B
each node: install node-owui-<x>.env -> /etc/open-webui/node.env 600; compose.yaml -> /etc/open-webui/compose/ ; open-webui.service -> /etc/systemd/system/
  S 'sudo cat /etc/open-webui/{int-EXAMPLE-CA.crt,oidc-ca-bundle.crt}' | node 'sudo sh -c "cat > same path"'  -> sha = .44
  install -d /var/lib/open-webui /var/log/open-webui /run/owui-ops-relay ; systemctl daemon-reload
  systemctl is-enabled open-webui -> disabled ; is-active -> inactive   (never enabled, never started)
  docker compose -f /etc/open-webui/compose/compose.yaml config -q -> OK   (first try failed: `cd` into the 0750 dir as non-root; used -f absolute path)
  docker compose -f … pull --quiet open-webui -> Pulled (~65 s)
  docker image inspect <repo>@sha256:d5168bfb… -> same Id + size as .44
final: TCP owui-db 5432/6379/2049 OPEN from both; nginx/haproxy/keepalived active; open-webui inactive/disabled; 0 containers; /tmp clean
```

## For the rehearsal (next seat)

- Start order: **owui-a first** (`systemctl start open-webui`, migrations=true), wait for `curl -s 127.0.0.1:8080/ready` -> 200, **then** owui-b.
  Enable the unit only after sign-off.
- After both are up, check: keepalived prio back to 150/100 (`journalctl -u keepalived`), haproxy both backends UP (`echo "show stat" | socat /run/haproxy/admin.sock -`
  or the stats page on 127.0.0.1:8404), then the full sidecar tool calls from inside the app.
- Sign-in paths reachable from both nodes [V]: `https://keycloak.example.com/realms/devnet/.well-known/openid-configuration` -> **200**
  with the container's own `oidc-ca-bundle.crt`, and `dc1.int.example.internal:636` LDAPS -> `Verify return code: 0 (ok)` against `int-EXAMPLE-CA.crt`
  (same results as .44). The first probe showed 000 / empty only because `/etc/open-webui` is 0750 root and the probe ran without sudo.
  `keycloak.example.com` resolves to Cloudflare over IPv6 on the nodes and on .44, as today.
