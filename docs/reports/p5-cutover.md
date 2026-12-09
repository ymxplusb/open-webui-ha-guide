# OP #1055 Phase 5: CUTOVER, Open WebUI moved from ollama-1 to the HA pair (lead: seat t1y, session labadmin-6c)

2026-11-24. Approval: James "lets get it done!!" (ticket #1055 comment 2973); rehearsal accepted by coordinator labadmin-7e (`out/p4-rehearsal.md`).
Support: Henry (labadmin-14) P1 TTL, P2/C3 ops-broker relay v2. Raw timestamped log: `scratch/t1y/p5-timeline.log`.

## Result

**CUTOVER COMPLETE. User-visible outage 05:10:47Z -> 05:20:43Z = 9 min 56 s.** No rollback.
`chat.int.example.internal` and `chat.example.com` (LAN split DNS and public via Cloudflare tunnel) are now served by
owui-a .166 / owui-b .167 behind VIP 10.1.0.169 (keepalived), data on owui-db .168 (Postgres 16 + pgvector, Redis, NFS uploads).
ollama-1 keeps Ollama, the 8 sidecars and the ops-broker (reached via `owui-sidecars.int…:8443` and the v2 relay).

## Timeline (UTC)

| Time | Step | Evidence |
|---|---|---|
| 05:10:19-05:10:37 | C1 stop owui-b, owui-a; clear rehearsal uploads | both inactive, 0 containers; 78 rehearsal entries removed from `/srv/owui-uploads` (explicit path); `.44` still serving (chat.int 200) |
| **05:10:47** | **C2 OUTAGE STARTS**: revised 07 on .44 | chat + chat-public unlinked, nginx reloaded, :8443 still listening; in-container final snapshot 183,721,984 B sha256 `0be8f7c6…`; old open-webui stopped (rc 0, 12 s) |
| 05:11:17-05:11:34 | C3 (Henry) ops-broker relay v2 | broker socket -> `/srv/owui-ops-relay/run/broker.sock`; `owui-ops-relay.socket` enabled on a and b; real diagnostic OK through each node |
| 05:11:23 | C4 transfer | rehearsal snapshot removed (sha-checked); final snapshot on owui-db sha `0be8f7c6…` = .44 |
| 05:11:38 | C4 reset | "Reset disposable openwebui database…" |
| 05:11:43-05:12:28 | C4 bootstrap owui-a alone | `/health` 200 in 36 s, stopped |
| 05:12:28-05:13:04 | C4 dry run + apply | "Committed verified target", **52/52 `match=True`** (`scratch/t1y/p5-migrate-*.txt`) |
| 05:13:2x | rehearsal-only marker removed from owui-db | the reset script now refuses (coordinator instruction) |
| 05:13:25 | C4 uploads | 78 files; manifest `96452556…` identical .44 / owui-db |
| 05:13:40 / 05:14:13 | start owui-a / owui-b | `/ready` 200 in 28 s / 32 s; ops-socket present in both containers |
| 05:14:51 | new admin session + 05 URL update | 9 URLs + JADX key, "Admin API readback verified" (all grants unchanged, Kali admin-only) |
| 05:15:07-05:15:16 | 06 KB reindex | true / metadata 1 base |
| 05:16:13 | **C5 DNS flip** (after the 05:16 cache gate) | DC1 A chat.int .44 -> **.169** (+4 s), cache cleared; UDM `<CF_DNS_RECORD_ID>` chat.example.com .44 -> **.169** (+6 s), readback .169 |
| 05:16-05:17 | DC2 convergence | DC2 kept .44 ~1 min. `repadmin /syncall` = access denied (UAC-filtered SSH token); normal AD replication delivered .169. My direct DC2 write then failed with 9711 "already exists" (no change). Final: one A record .169 on both DCs |
| 05:17:2x | tunnel hosts' resolver cache | `resolvectl flush-caches` on .84/.85 -> chat.int = .169 |
| 05:17:38 / 05:17:44 | cloudflared rolling restart tunnel1 then tunnel2 | 4/4 HA connections each |
| 05:18:08-**05:20:43** | **C6 smoke PASS: OUTAGE ENDS** | see below |
| 05:21:08 | C7 file reprocess split a (0/2) and b (1/2), background | |
| 05:21 | C7 enable for boot | `open-webui` enabled on a and b (WantedBy multi-user); relay socket, nginx, haproxy, keepalived enabled; NFS in fstab |

## C6 smoke (real DNS, no overrides)

| Check | Result |
|---|---|
| DNS | DC1/DC2/UDM: chat.int and chat.example.com -> 10.1.0.169; tunnel1/2 resolve chat.int -> .169 |
| LAN chat.int `/health`; `/oauth/oidc/login` | 200; 302 -> public host (OP1041) |
| LAN chat.example.com `/health`; login | 200; 302 -> Keycloak `devnet` |
| **Public via Cloudflare edge 172.67.193.100** | `/api/version` 200 `0.13.4`; login 302 -> Keycloak; owui-a nginx log shows those requests from **tunnel2 .85** |
| Chat ollama-1 `llama3.2:3b` (via :8443/ollama) | 200 SSE `PONG-OLLAMA1` |
| Chat .220 `nemotron-3.5-lightning:30b` | 200 SSE `PONG-220` |
| Tool servers from both containers | ghidra, jadx, veeam, wazuh, burp, kali, 2 terminals, grafana, sonarqube: all OK on a and b |
| Systems Admin SSH (broker socket inside each container) | exit_code 0, live ollama-1 uptime, 1.8 s (a) / 1.1 s (b) |
| Upload on b -> read on a | 200, sha identical; historical file 200; test file deleted |
| **Interactive Keycloak sign-in as labadmin** | **PASS: James confirmed both links work with his own Keycloak sign-in** (relayed by the coordinator). Redirect chain also verified on all three paths |

## Issues / findings

1. **Script 07 would have taken down :8443** (stopped nginx entirely). Fixed before the window (approved): unlink the chat vhosts + reload, assert :8443 is still listening. Worked as designed.
2. **DC2 lagged ~1 min**: `repadmin` is not usable from a UAC-filtered SSH session (memory: Windows SSH = UAC-filtered). For next time run `repadmin /syncall` via schtasks SYSTEM, or simply wait for intra-site replication.
3. **Tunnel hosts cache DNS** (systemd-resolved, TTL 300 since P1): flush `resolvectl` on .84/.85 before the cloudflared restart. Added to the procedure.
4. **IPv6 AAAA for chat.example.com**: the UDM split record is A-only, so LAN clients preferring IPv6 get Cloudflare's AAAA and go via the tunnel (which also lands on the VIP). Pre-existing since OP1052, not blocking. Optional: add an AAAA override or a blocking rule.
5. **.44 `open-webui.service` is stopped but still ENABLED.** A reboot of .44 would start the old app against the old SQLite (not served: chat vhosts unlinked). Recommend `systemctl disable open-webui` on .44 until James signs off (not done: brief C8 says leave intact).
6. .221 Ollama issue (rehearsal) is unrelated and unchanged; Luna asleep.

## State left

- New: owui-a/b running and **enabled**; VIP on owui-a; both haproxy backends UP; owui-db live (marker removed).
- **.44 (C8): old open-webui STOPPED (still enabled, see 5), chat + chat-public vhosts UNLINKED (files intact in sites-available), nginx running for :8443, `webui.db` intact, broker socket on `/srv/owui-ops-relay/run/broker.sock`.** Nothing deleted.
- Sensitive staging to delete after James signs off: `.44:~/owui-rehearsal/webui-final-snapshot.db`, `owui-db:~/owui-rehearsal/webui-snapshot.db`,
  `/root/owui-p4/admin.env` on a and b (sign-out/expire the break-glass token).

## Rollback (if James finds a blocker before sign-off)

```
a, b:  systemctl stop open-webui ; systemctl disable --now owui-ops-relay.socket   # data created since 05:20Z on the new stack is NOT carried back
DNS:   python -I scratch/t1y/p5_dns_flip.py 10.1.0.44   (DC1 + UDM, cache clears); flush resolvectl on .84/.85; rolling cloudflared restart
.44:   Henry C3 rollback (remove 10-relay.conf drop-in, restart broker socket) ; ln -s sites-available/chat{,-public} sites-enabled/ ; nginx -t && systemctl reload nginx ; systemctl start open-webui
verify chat.int 200 + a sign-in
```

## C7: after the outage

| Item | Result |
|---|---|
| Enable for boot (both nodes) | `open-webui` **enabled** + active (WantedBy multi-user.target); `owui-ops-relay.socket`, nginx, haproxy, keepalived enabled; NFS line in fstab |
| Per-file vector rebuild, split a (shard 0/2) + b (1/2), started 05:21:08 | a 39/39 HTTP 200 in 537 s; b 38/38 HTTP 200 in 103 s (77/77) |
| Gap check | 3 small `application/octet-stream` files (`109d0749`, `161418ec`, `169490b3`) got 200 but **no chunks**; nothing in either log. Re-run one at a time from b: fixed (1/2/16 chunks). **Final 17,706 chunks / 78 file collections = rehearsal exactly.** Likely cause: the parallel split (the only difference from the single-node rehearsal). Not proven. Guide 13.12 now requires the gap query |
| My background watcher | stuck: its `pgrep -fc` matched its own ssh command line; stopped. Cosmetic, no system effect |

## Drill C: hard power-off of the VIP holder (coordinator GO), 2026-11-24

| | |
|---|---|
| Setup | probe loops on `chat.int` and `chat.example.com` every 0.25 s + an authenticated `GET /api/v1/auths/` every 1 s (one session token), real DNS |
| 05:58:51Z | `govc vm.power -off -force /example/vm/Applications/owui-a` (vm-15535) |
| Failover | VIP on owui-b within 30 s check; **chat.int 5/54 probes failed (span ~12.9 s), public 6/59 (~13.9 s), authenticated 4/23 (~14.2 s)**, all `000` timeouts. After that every probe 200 and **the same token kept working (still signed in)** |
| Why ~13 s, not ~3.6 s VRRP | [I] VRRP takeover ~3-4 s, plus haproxy on owui-b still routing some requests to the dead owui-a backend until it is marked DOWN (inter 3 s x fall 3 = ~9 s). Tightening haproxy `fall 2` / `inter 2s` would cut it toward ~5 s (not changed) |
| 05:59:27Z | `govc vm.power -on …owui-a`; `/ready` 200 after **54 s** |
| Rejoin | **0 failed probes** on all three loops. **VIP returned to owui-a (preempt; owui-a prio 150 > 100)**, i.e. not nopreempt |
| End state | both haproxy: `owui-a=UP owui-b=UP`; on both: open-webui, nginx, haproxy, keepalived, owui-ops-relay.socket active; NFS `nfs4` mounted |

## Guide

`guide-src/s13_15_p5.py` (exec'd by `gen3.py`; old text kept in `gen3.py.pre-p5-t1y`) rewrites sections 13-15 from the commands actually run.
30 steps; all `nv=False` except **15.2b LDAP member sign-in** (transport proven only) and **15.7 Drill D** (not run).
Regenerated `C:/Users/labadmin/Scripts/html-guides/openwebui-ha-install-guide.html` (238 KB, 21 sections, 20 NV steps in the whole guide).

## Still open (coordinator / James)

- James sign-off, then: delete `.44:~/owui-rehearsal/webui-final-snapshot.db`, `owui-db:~/owui-rehearsal/webui-snapshot.db`, `/root/owui-p4/admin.env` on a and b.
- Decide: `systemctl disable open-webui` on .44 (finding 5) until decommission.
- Optional tuning: haproxy `fall`/`inter` for faster node-crash failover (Drill C ~13 s).
- Coordinator list: Registry 447 fqdn, Registry ollama-1 role, tell labadmin-2d (OP1051/1052), memory, ticket close-out.

## Close-out (coordinator decisions, 2026-11-24 ~06:15Z)

| Item | Done | Evidence |
|---|---|---|
| .44 old app cannot auto-start | `systemctl disable open-webui` | enabled=**disabled**, active=inactive; no `open-webui` container in any state (unit runs `docker run --rm`); the only container with a restart policy is `veeam-vbr-mcp` (unless-stopped), a live sidecar, intentionally untouched. Old `webui.db` intact (183,721,984 B). **Rollback = `systemctl enable --now open-webui` + re-link the two chat vhosts + reload nginx** |
| Admin session in admin.env | `POST /api/v1/auths/signout` | first attempt used GET, which hit the SPA fallback (200, no effect); the route is **POST**. After POST: token 401 on a and b |
| All other break-glass sessions I opened after cutover (C6 chat, Drill C, in-memory only) | `POST /api/v1/users/c6b3f143…/sessions/revoke` (admin API, v0.13.4 `routers/users.py:890`) | 200; the token that called it then 401. Only the break-glass account; James's sessions untouched |
| Staged secrets/data | shredded (path + sha256 checks first) | `/root/owui-p4/admin.env` on a and b; `.44:~/owui-rehearsal/webui-final-snapshot.db`; `owui-db:~/owui-rehearsal/webui-snapshot.db`; `owui-db:/etc/open-webui/migration.env` (contained the DB DSN). `find / -name 'webui*snapshot*.db*'` on owui-db: none |
| haproxy fall/inter tuning | **on hold for James** | Drill C ~13 s node-crash failover with current `inter 3s fall 3` |

Kept (no secrets): `/root/owui-p3-1055/` on a and b (configs, backups, `keepalived.conf.tpl` placeholder only), `.44:/root/owui-sidecars-1055/` (nginx backups),
`.44:~/owui-rehearsal/` (scripts 01, 07), `.80`/`.76` nginx backups `*.bak-20261124-1055`, the rehearsal scripts on owui-db/nodes.

## Old image cleanup on ollama-1 (James approved, via coordinator), 2026-11-24

| Image (ID) | Containers referencing (any state) | Action |
|---|---|---|
| open-webui:v0.13.0 `2272b0fb7c87` | 0 | removed (`docker rmi <id>`) |
| open-webui:v0.12.4 `a5b9e403d191` | 0 | removed |
| open-webui `<none>` `a537bbe1e6b4` | 0 | removed |
| open-webui:v0.12.2 `10e6a78ba2d1` | 0 | removed |
| open-webui:v0.11.4 `9591b13f1384` | 0 | removed |
| **open-webui:v0.13.4 `d5168bfbc286`** | - | **KEPT** (rollback; = the unit's pinned digest `sha256:d5168bfb…`) |

`df -h /var/lib/docker` (root LV): **96G used / 374G free -> 67G used / 403G free** (29 GB freed; layers were partly shared).
Not touched: any other image, `/var/lib/open-webui`, `/etc/open-webui`, `open-webui.service`, nginx files.
