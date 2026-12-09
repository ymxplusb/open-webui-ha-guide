# OP #1055 Phase 2: sidecar TLS ingress on ollama-1 (:8443)

Seat t1y (session labadmin-6c), 2026-11-24 ~02:38-02:45 UTC. Brief: `briefs/p2-kimi-ollama1-ingress.md`.
Authority: James approved Phase 2 (#1055 comment 2956, "Phase 2 build starting"); coordinator labadmin-7e.
Labels: **[V]** verified by command output, **[I]** inference / not yet provable.

## Result

| # | Item | State |
|---|---|---|
| 1 | DNS A `owui-sidecars.int.example.internal` -> 10.1.0.44 (DC1, static, TTL 1 h, AD-integrated so it replicates to DC2) | **done [V]**; resolves from .44 |
| 1b | PTR for owui-sidecars | **deliberately NOT created**: see Deviations D1 |
| 2 | Cert from int-EXAMPLE-CA, **RequestId 239**, CN/SAN `owui-sidecars.int.example.internal`, serial `7D000000EF742239B62E2F3B4F0000000000EF`, expires **2027-11-24 02:39 GMT** | **done [V]**; key on .44 `/etc/nginx/ssl/owui-sidecars.int.example.internal.key` root:root 0600; cert `.crt` 0644; key/cert pubkey match; `openssl verify` against int-EXAMPLE-CA OK |
| 3 | JADX bearer: random 48-byte `token_urlsafe`, Vault **`creds/apps/openwebui/sidecars`** field **`jadx_bearer`** (KV v2, version 1, create-only cas=0). First written to `kv/openwebui/sidecars/jadx-bearer`, then moved per coordinator ruling D3; old path deleted (metadata, all versions) | **done [V]**; rendered to `/etc/nginx/owui-sidecars/jadx-bearer.map` root:root 0600 (dir 0750); file sha256 == hash of the line built from the Vault value; value never printed |
| 4 | nginx site `/etc/nginx/sites-available/owui-sidecars` + symlink in `sites-enabled`; `nginx -t`; **reload only** (master PID 827738 unchanged) | **done [V]**; listener `10.1.0.44:8443`; chat.int `/health` 200 before and after both reloads; chat.example.com via local nginx 200 after |
| 5 | ufw: 8443/tcp from 10.1.0.166 (rule [9]) and .167 (rule [10]) only | **done [V]** |
| 6 | Verification from .44 | **done [V]** (below); full functional verification has to run from owui-a/b: curl list below |

No existing service was restarted, rebound or reconfigured: Ollama, the open-webui container, the `chat` and `chat-public`
vhosts, the sidecars. The ops-broker relay/chroot change was **not** done (out of scope; it happens at cutover).

## Deviations from the brief / plan (and fixes)

- **D1. No PTR.** 44.202.168.192.in-addr.arpa already has PTR `ollama-1.int.example.internal`. A second PTR on the same IP
  makes reverse lookups return two names unpredictably. ollama-1 stays the host's identity (Phase 1 edge finding).
  owui-sidecars is a service alias. Forward A only.
- **D2. TLS key not stored in Vault.** The plan listed `kv/openwebui/sidecars/tls` as *proposed*; the brief only requires the key
  0600 root on .44. The key was generated on .44 and never left it. If it's lost, re-issue from int-EXAMPLE-CA (about 2 min).
- **D3. Vault path convention: RESOLVED.** The plan's `kv/openwebui/sidecars/jadx-bearer` broke the convention, because every Open WebUI
  secret lives under `creds/apps/openwebui/*`. Coordinator ruled: move it. Now **`creds/apps/openwebui/sidecars#jadx_bearer`**.
  The new value == old value == the map file on .44 (hash checks), then the old path was metadata-deleted, and `kv/openwebui/` is empty again.
  The map file content did not change, so no reload was needed. References updated in `configs/ollama1/nginx-owui-sidecars.conf`,
  `configs/rehearse/README.md` (JADX_BEARER source) and `out/henry-sidecars-plan.md` §1/§3.
  Other seats still reference **proposed** `kv/openwebui/ops-relay/*` (`configs/ollama1/ops-relay-ollama1.md`,
  `configs/owui-node/owui-ops-relay.service`): not mine and not created. They should follow the same convention when created.
- **F1 (fixed). `nginx -t` failed on the first try**: `could not build map_hash, you should increase map_hash_bucket_size: 64`.
  The map key `"Bearer <64 chars>"` exceeds the default bucket. Nothing was reloaded, so live nginx was untouched.
  Fix: `map_hash_bucket_size 128;` at the top of the site file. It's http-level, sizes map hash tables only, and nginx.conf
  did not set it.
- **F2 (fixed, security). JADX bearer checked before the IP allowlist.** Phase 1 draft: `/jadx/` returned **401** to
  .44, which allow/deny should refuse. nginx runs `if`/`return` in the rewrite phase, before allow/deny (access phase), so
  the bearer check acted as an oracle for any host ufw lets through. Fix: `geo $owui_sidecar_client` (same two IPs) and an
  `if ($owui_sidecar_client = 0) { return 403; }` placed **before** the bearer `if` in `/jadx/`. Re-verified:
  403 with no bearer and with a bogus one. The v1 file is kept at `/root/owui-sidecars-1055/owui-sidecars.v1`.
- **N1 (left as is).** `location / { return 404; }` returns 404 (not 403) to non-allowlisted clients, for the same phase reason.
  An unknown path discloses nothing, so it was left.
- **K1. `/kali/` location added and DEPLOYED** (OP #1053, session labadmin-fc). Kali mcpo OpenAPI on `127.0.0.1:8791`, spec
  `/openapi.json`, bearer checked by mcpo `--strict-auth` (401 without a key, verified on loopback). Same pattern as `/burp/`
  (Host rewrite, server-level allow/deny, no nginx bearer). nginx -t ok, reload (same master PID), chat 200 before and after on both names,
  `/kali/openapi.json` from .44 = 403. Then (coordinator) `proxy_read_timeout 330s` + `proxy_send_timeout 330s` on `/kali/` only:
  Kali scans run up to 300 s. NOTE: the location already inherited the server-level **900 s**, so 330 s *tightens* it (fails sooner);
  it was never at nginx's 60 s default. **The repo copy now == the deployed file** (sha256 `83b2bb2d…`). Backups:
  `/root/owui-sidecars-1055/owui-sidecars.v2` (before Kali), `.v3` (before the timeouts).
- Observed, not mine: `/etc/nginx/sites-enabled/chat-public` and `/etc/nginx/ssl/chat.example.com.{crt,key}` appeared on .44
  at 02:17-02:20 UTC today (another seat). They are untouched and kept serving 200 through both reloads.

## Verification done from .44 [V]

```
openssl s_client -connect 10.1.0.44:8443 -servername owui-sidecars.int.example.internal -CAfile clrootca.crt
  -> s:CN = owui-sidecars.int.example.internal, Verify return code: 0 (ok)
From .44 (NOT on the allowlist), after F2:
  /                     404   (N1)
  /ollama/api/version   403
  /burp/openapi.json    403      /wazuh/openapi.json 403      /ghidra/mcp 403
  /jadx/mcp             403   (and 403 with a bogus bearer)
  /veeam/mcp            403      /term/coding/openapi.json 403  /term/antigravity/openapi.json 403
error.log: "access forbidden by rule, client: 10.1.0.44" for each
Upstreams on loopback (unchanged): 11434 200, 8790 401 (mcpo strict-auth, expected), 8765 200, 8128 200, 8129 200
```
Not provable from .44 [I]: that each location proxies correctly, because the allowlist refuses .44 by design. A loopback
`--resolve` test still arrives from 10.1.0.44, since the listener binds the .44 address, so it is also refused.

## Verification to run from owui-a (.166), then owui-b (.167), once built

Assumes int-EXAMPLE-CA is in the trust file the test uses (`--cacert /usr/local/share/ca-certificates/int-EXAMPLE-CA.crt`).
`<...>` = the key stored on that Open WebUI connection (Admin > Settings), or Vault where noted. Never echo keys into logs.

```
B=https://owui-sidecars.int.example.internal:8443; CA=--cacert /usr/local/share/ca-certificates/int-EXAMPLE-CA.crt
getent hosts owui-sidecars.int.example.internal                      # -> 10.1.0.44
curl -s $CA -o /dev/null -w '%{http_code}\n' $B/                     # 404
curl -s $CA $B/ollama/api/version                                    # 200 {"version":...}
curl -s $CA $B/ollama/api/tags | head -c 200                         # 200, model list
curl -s $CA -o /dev/null -w '%{http_code}\n' $B/burp/openapi.json    # 401 without key (mcpo strict-auth)
curl -s $CA -H "Authorization: Bearer <burp key>" -o /dev/null -w '%{http_code}\n' $B/burp/openapi.json   # 200
curl -s $CA -H "Authorization: Bearer <wazuh key>" -o /dev/null -w '%{http_code}\n' $B/wazuh/openapi.json # 200 (403 = Host/Origin rewrite broken)
curl -s $CA -o /dev/null -w '%{http_code}\n' $B/jadx/mcp             # 401 + WWW-Authenticate: Bearer
curl -s $CA -o /dev/null -w '%{http_code}\n' $B/kali/openapi.json    # 401 without key (mcpo strict-auth)
curl -s $CA -H "Authorization: Bearer <kali mcpo key>" -o /dev/null -w '%{http_code}\n' $B/kali/openapi.json     # 200
curl -s $CA -X POST $B/jadx/mcp -H "Authorization: Bearer <Vault creds/apps/openwebui/sidecars#jadx_bearer>" \
     -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
     -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"t","version":"0"}}}' \
     -o /dev/null -w '%{http_code}\n'                                # 200 (SSE or JSON)
curl -s $CA -X POST $B/ghidra/mcp -H "Authorization: Bearer <GHMCP key>" <same initialize body/headers>  # 200 (421/403 = Host allowlist)
curl -s $CA -X POST $B/veeam/mcp  -H "Authorization: Bearer <veeam MCP_TOKENS entry>" <same>            # 200
curl -s $CA -H "Authorization: Bearer <coding terminal key>" -o /dev/null -w '%{http_code}\n' $B/term/coding/openapi.json        # 200
curl -s $CA -H "Authorization: Bearer <antigravity terminal key>" -o /dev/null -w '%{http_code}\n' $B/term/antigravity/openapi.json # 200
# from a host that is NOT .166/.167 (e.g. tunnel1 .84): connection times out (ufw); from .44 itself: 403
```
Then one real call per tool server and per terminal from the Open WebUI UI on each node, including a terminal session (WebSocket).

## Rollback (reverse order; each step stands alone)

```
# on .44
sudo ufw delete allow from 10.1.0.167 to any port 8443 proto tcp
sudo ufw delete allow from 10.1.0.166 to any port 8443 proto tcp
sudo rm /etc/nginx/sites-enabled/owui-sidecars
sudo nginx -t && sudo systemctl reload nginx          # chat untouched; check curl -sk https://chat.int.example.internal/health -> 200
sudo rm /etc/nginx/sites-available/owui-sidecars /etc/nginx/owui-sidecars/jadx-bearer.map
sudo rmdir /etc/nginx/owui-sidecars
sudo rm /etc/nginx/ssl/owui-sidecars.int.example.internal.{crt,key}
# full nginx restore if ever needed: /root/owui-sidecars-1055/etc-nginx-before.tgz (taken before any change; ufw-before.txt alongside)
# on DC1 (PowerShell)
Remove-DnsServerResourceRecord -ZoneName int.example.internal -Name owui-sidecars -RRType A -Force
# on the CA (optional): certutil -revoke 7D000000EF742239B62E2F3B4F0000000000EF 4   (4 = superseded)
# Vault: remove field jadx_bearer from creds/apps/openwebui/sidecars (or metadata-delete the secret if nothing else is stored there)
# Kali only: remove the `location /kali/` block, nginx -t, reload (or restore /root/owui-sidecars-1055/owui-sidecars.v2)
```

## Commands as run (in order; secrets = `<placeholders>`)

Hosts: `.44` = `ssh -i ~/.ssh/claude_admin claude_admin@10.1.0.44`, DC1 = `...@10.1.0.5`, CA = `...@10.1.0.6`.
All remote commands used `sudo -n`.

**0. Prechecks on .44**: proved the starting state.
```
curl -sk -o /dev/null -w "%{http_code}" https://chat.int.example.internal/health      -> 200
sudo nginx -t                                                                          -> syntax ok / test successful
nginx -v                                                                               -> nginx/1.24.0 (Ubuntu)
grep -n include /etc/nginx/nginx.conf                                                  -> sites-enabled/* included
sudo ss -ltnp | grep -E ':(8443|11434|8790|8765|1351|8650|8794|8128|8129)\b'           -> 8443 FREE; 8 upstreams listening (127.0.0.1, ollama *)
sudo ufw status numbered                                                               -> 8 rules, no 8443
```
**1. DNS (DC1, PowerShell)**
```
Get-DnsServerResourceRecord -ZoneName int.example.internal -Name owui-sidecars        -> not found (FREE)
Get-DnsServerResourceRecord -ZoneName 202.168.192.in-addr.arpa -Name 44                -> PTR ollama-1 (kept; D1)
Add-DnsServerResourceRecordA -ZoneName int.example.internal -Name owui-sidecars -IPv4Address 10.1.0.44 -TimeToLive 01:00:00
Get-DnsServerResourceRecord ... -Name owui-sidecars                                    -> A 10.1.0.44, TTL 01:00:00, Timestamp empty (static)
(.44) getent hosts owui-sidecars.int.example.internal                                  -> 10.1.0.44
```
**2. Certificate**
```
(.44) test ! -e /etc/nginx/ssl/owui-sidecars.int.example.internal.key
(.44) sudo install -d -m 700 -o root -g root /root/owui-sidecars-1055
(.44) umask 077; sudo openssl req -new -newkey rsa:2048 -nodes \
        -keyout /etc/nginx/ssl/owui-sidecars.int.example.internal.key \
        -out /root/owui-sidecars-1055/owui-sidecars.csr \
        -subj "/CN=owui-sidecars.int.example.internal" -addext "subjectAltName=DNS:owui-sidecars.int.example.internal"
(.44) sudo chmod 600 <key>; sudo chown root:root <key>                                -> -rw------- root root
(workstation) pull CSR (cat over ssh); openssl req -in owui-sidecars.csr -noout -text    -> CN + DNS SAN present
scp owui-sidecars.csr          CA:C:/Temp/owui-sidecars-1055.csr
scp sign-owui-sidecars.ps1     CA:C:/Temp/sign-owui-sidecars-1055.ps1     # ASCII only
(CA) powershell -NoProfile -ExecutionPolicy Bypass -File C:\Temp\sign-owui-sidecars-1055.ps1
     # script: certutil -getreg "policy\EditFlags" must contain EDITF_ATTRIBUTESUBJECTALTNAME2, else stop
     #         certreq -submit -f -config 'CA\int-EXAMPLE-CA' -attrib "SAN:dns=owui-sidecars.int.example.internal" <csr> <cer>
     #         certutil -resubmit <ReqId>;  certreq -f -config 'CA\int-EXAMPLE-CA' -retrieve <ReqId> <cer>
     -> "SAN2 flag present", RequestId 239, "Certificate issued", "Certificate retrieved(Issued)"
scp CA:C:/Temp/owui-sidecars-1055.cer .  (PEM)
openssl x509 -in owui-sidecars.crt -noout -subject -issuer -enddate -serial -ext subjectAltName
     -> CN/SAN owui-sidecars.int..., issuer int-EXAMPLE-CA, notAfter 2027-11-24
openssl x509 -pubkey | sha256  ==  openssl req -pubkey | sha256                        -> identical (0f027168...)
scp owui-sidecars.crt .44:/tmp/owui-sidecars-1055.crt
(.44) sudo install -m 644 -o root -g root /tmp/owui-sidecars-1055.crt /etc/nginx/ssl/owui-sidecars.int.example.internal.crt; rm /tmp/...
(.44) compare sha256 of `openssl x509 -pubkey` and `openssl pkey -pubout`              -> KEY-CERT MATCH
(.44) openssl verify -CAfile /usr/local/share/ca-certificates/clrootca.crt <crt>       -> OK
```
**3. JADX bearer** (Python script `scratch/t1y/jadx_bearer.py`, run with `python -I`; the secret is never printed or put in argv)
```
Vault login: POST https://vault.int.example.internal:8200/v1/auth/ldap/login/claude.admin {"password":"<claude.admin AD password>"}
             -> 200, policies [default, vault-admin]
(probe, earlier run) GET /v1/sys/mounts -> kv/ is KV v2; POST /v1/sys/capabilities-self -> create/update on the path; GET path -> 404 (empty)
(.44) sudo install -d -m 750 -o root -g root /etc/nginx/owui-sidecars
token = secrets.token_urlsafe(48)
POST /v1/kv/data/openwebui/sidecars/jadx-bearer {"options":{"cas":0},"data":{"value":"<token>","purpose":...,"consumer_file":...,"created":...}}
     -> 200, version 1      (cas=0 = create only; refuses to overwrite)
GET the same path; compare to the local value                                          -> readback matches: True
ssh .44 'sudo sh -c "umask 077; cat > /etc/nginx/owui-sidecars/jadx-bearer.map"'  with stdin = ONLY the line  "Bearer <token>" 1;
ssh .44 'sudo sha256sum <map>; sudo stat -c "%U:%G %a %s" <map>'                       -> hash == local hash of the line; root:root 600 77
POST /v1/auth/token/revoke-self                                                        -> token revoked
```
**4. nginx site**
```
(workstation) sed OWUI_A_IP->10.1.0.166, OWUI_B_IP->10.1.0.167 on configs/ollama1/nginx-owui-sidecars.conf -> owui-sidecars.site
scp owui-sidecars.site .44:/tmp/owui-sidecars-1055.site
(.44) sudo tar -czf /root/owui-sidecars-1055/etc-nginx-before.tgz -C /etc nginx
(.44) sudo sh -c "ufw status numbered > /root/owui-sidecars-1055/ufw-before.txt"
(.44) test ! -e /etc/nginx/sites-available/owui-sidecars
(.44) sudo install -m 644 -o root -g root /tmp/owui-sidecars-1055.site /etc/nginx/sites-available/owui-sidecars
(.44) sudo ln -s /etc/nginx/sites-available/owui-sidecars /etc/nginx/sites-enabled/owui-sidecars
(.44) sudo nginx -t   -> FAILED: [emerg] could not build map_hash, you should increase map_hash_bucket_size: 64   (F1; nothing reloaded)
  FIX: add `map_hash_bucket_size 128;` above the maps in the site file; re-scp; sudo install ... (same path)
(.44) sudo nginx -t   -> syntax ok / test successful
(.44) curl chat.int /health -> 200 ; cat /run/nginx.pid -> 827738
(.44) sudo systemctl reload nginx
(.44) cat /run/nginx.pid -> 827738 (same master = reload, not restart); systemctl is-active nginx -> active
(.44) curl chat.int /health -> 200 ; curl --resolve chat.example.com:443:127.0.0.1 https://chat.example.com/health -> 200
(.44) sudo ss -ltnp | grep :8443 -> LISTEN 10.1.0.44:8443 nginx
(.44) tail error.log | grep emerg -> none
```
**5. ufw**
```
sudo ufw allow from 10.1.0.166 to any port 8443 proto tcp comment "owui-a -> sidecar ingress (#1055)"   -> Rule added
sudo ufw allow from 10.1.0.167 to any port 8443 proto tcp comment "owui-b -> sidecar ingress (#1055)"   -> Rule added
sudo ufw status numbered -> [9] 8443/tcp ALLOW IN 10.1.0.166, [10] 8443/tcp ALLOW IN 10.1.0.167
```
**6. Verify from .44, the fix, re-verify**
```
openssl s_client ... -CAfile clrootca.crt -> Verify return code: 0 (ok)
for p in / /ollama/api/version /burp/... /jadx/mcp ...: curl --cacert clrootca.crt https://owui-sidecars.int.example.internal:8443$p
  -> all 403 EXCEPT / 404 (N1) and /jadx/mcp 401  (F2: bearer checked before allowlist)
  FIX: add `geo $owui_sidecar_client { default 0; 10.1.0.166 1; 10.1.0.167 1; }` and, first in /jadx/,
       `if ($owui_sidecar_client = 0) { return 403; }`
(.44) sudo cp -p /etc/nginx/sites-available/owui-sidecars /root/owui-sidecars-1055/owui-sidecars.v1
(.44) sudo install ... new file; sudo nginx -t -> ok; chat.int /health 200; sudo systemctl reload nginx; chat.int /health 200; active
(.44) /jadx/mcp -> 403 ; /jadx/mcp with "Authorization: Bearer x" -> 403 ; /ollama/api/version -> 403 ; / -> 404
(workstation) sha256 configs copy == sha256 /etc/nginx/sites-available/owui-sidecars on .44 (4c8b4ffe...)
```
**7. Vault move (coordinator ruling D3)** (`scratch/t1y/jadx_move.py`, `python -I`, nothing printed)
```
LDAP login as above -> 200
GET  /v1/kv/data/openwebui/sidecars/jadx-bearer            -> 200 (old value read into memory)
GET  /v1/creds/data/apps/openwebui/sidecars                -> 404 (free)
POST /v1/creds/data/apps/openwebui/sidecars {"options":{"cas":0},"data":{"jadx_bearer":"<token>",...}}   -> 200, version 1
GET  new path; compare to old                              -> new == old: True
ssh .44 'sudo sha256sum /etc/nginx/owui-sidecars/jadx-bearer.map' vs sha256 of "Bearer <new value>" 1;\n   -> match: True
DELETE /v1/kv/metadata/openwebui/sidecars/jadx-bearer      -> 204 (only after both matches; script asserts first)
GET old path -> 404 ;  LIST /v1/kv/metadata/openwebui -> 404 (empty) ; token revoke-self
```
**8. Kali location (OP #1053)**
```
(.44) sudo ss -ltnp | grep :8791                     -> LISTEN 127.0.0.1:8791 python
(.44) curl http://127.0.0.1:8791/openapi.json        -> 401 {"detail":"Missing or invalid Authorization header"} (mcpo strict-auth)
(workstation) replace the placeholder with: location /kali/ { proxy_set_header Host 127.0.0.1:8791; proxy_pass http://127.0.0.1:8791/; }
(workstation) diff deployed vs configs copy          -> only the Vault-path comment + the Kali block
scp configs/ollama1/nginx-owui-sidecars.conf .44:/tmp/owui-sidecars-1055.site
(.44) sudo cp -p /etc/nginx/sites-available/owui-sidecars /root/owui-sidecars-1055/owui-sidecars.v2
(.44) sudo install -m 644 -o root -g root /tmp/owui-sidecars-1055.site /etc/nginx/sites-available/owui-sidecars; rm /tmp/...
(.44) sudo nginx -t                                  -> ok
(.44) chat.int /health 200, chat.example.com (--resolve 127.0.0.1) /health 200
(.44) sudo systemctl reload nginx                    -> master PID 827738 unchanged, active
(.44) chat.int 200, chat.example.com 200
(.44) /kali/openapi.json 403, /burp/openapi.json 403, /jadx/mcp 403, / 404 (from .44 = not allowlisted)
sha256 deployed == sha256 configs copy               -> 20a1a37c...
```
**9. Kali timeouts (coordinator)**
```
(workstation) add to location /kali/: proxy_read_timeout 330s; proxy_send_timeout 330s;  diff vs deployed -> only those 2 lines + 1 comment
(.44) sudo cp -p <site> /root/owui-sidecars-1055/owui-sidecars.v3 ; sudo install ... ; sudo nginx -t -> ok
(.44) BEFORE chat.int 200 chat.example.com 200 ; sudo systemctl reload nginx -> PID 827738 unchanged, active ; AFTER 200 / 200
(.44) sudo nginx -T | grep -A5 'location /kali/' -> proxy_read_timeout 330s; proxy_send_timeout 330s;
(.44) /kali/openapi.json from .44 -> 403 ; sha256 deployed == configs copy -> 83b2bb2d...
```

## Files

| Where | What |
|---|---|
| `configs/ollama1/nginx-owui-sidecars.conf` | == deployed site (sha256 `83b2bb2d…`), includes `/kali/` with 330 s timeouts |
| `configs/ollama1/ufw-owui-sidecars.txt` | marked APPLIED, real IPs |
| `scratch/t1y/*.phase1-draft` | the Phase 1 drafts as they were |
| `scratch/t1y/` | CSR, issued cert (public), `sign-owui-sidecars.ps1`, `vault_probe.py`, `jadx_bearer.py` (no secrets in any) |
| .44 `/root/owui-sidecars-1055/` (0700) | `etc-nginx-before.tgz`, `ufw-before.txt`, `owui-sidecars.v1`, the CSR: rollback material, kept on purpose |
| CA `C:\Temp\owui-sidecars-1055.{csr,cer}`, `sign-owui-sidecars-1055.ps1` | kept per the CA's audit convention (memory internal-ca-int-EXAMPLE-CA) |

## Still to do (not this seat, or later)

- From owui-a/b: the curl list above, plus real tool calls. They need int-EXAMPLE-CA in the trust file the container uses (`SSL_CERT_FILE`).
- Open WebUI URL changes (old -> new): see `out/henry-sidecars-plan.md` §3. JADX connection: key from `creds/apps/openwebui/sidecars#jadx_bearer`.
  The Kali connection is new: `tool_server.connections` now has **18** entries; Kali = `info.id=kali`, **admin-only**
  (`access_grants=[]`, keep it that way). Its URL becomes `https://owui-sidecars.int.example.internal:8443/kali` (`openapi.json`), same key. Add it to the stored-URL mapping and to the
  rehearse `05-update-stored-urls.py` list, which says "eight changed URLs" and doesn't know Kali (owner: that script's seat).
