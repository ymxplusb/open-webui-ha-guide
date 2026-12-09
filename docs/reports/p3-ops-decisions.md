# OP #1055 — P3 ops: Grafana alert email, UniFi reservations, Registry VIP

Seat: agent-ops (coordinator labadmin-7e). Date: 2026-11-24 (UTC). Every item below was VERIFIED by reading it back unless it says otherwise. No secret values were printed or written.

## 1. Grafana alert notification (DevNet Grafana .202.80)

**Instance confirmed:** the grafana MCP points at `https://graph.example.com/` (= nginx -> grafana:3000 on 10.1.0.80), Grafana 13.3.1. Rule `eg588shhm251cc` is there: "owui-db disk write latency > 20 ms (vSAN, esxi-7 components)", folder example Systems, group `owui-ha-1055`, labels `host=owui-db, op=1055, severity=warning`, state Normal.

**State before:** 0 contact points. The root policy sent everything to the built-in `empty` receiver (no integrations), with no child routes. So no other rule was notifying anyone.

**SMTP was NOT configured** (grafana.ini had no `[smtp]`, no GF_SMTP_* env). Changes:
- `/opt/monitoring/grafana/grafana.ini`: appended an `[smtp]` block: enabled, `host = smtp.int.example.internal:587`, user/password blank (the relay authorizes by source IP and offers no AUTH), `skip_verify = false`, `startTLS_policy = MandatoryStartTLS`, `from_address = DoNotReply@example.com` (the sender the relay already uses for other services), `from_name = Grafana DevNet`, `ehlo_identity = graph.int.example.internal`.
- `/opt/monitoring/docker-compose.yml` (grafana service `environment`): added `SSL_CERT_FILE=/etc/grafana/oidc-ca-bundle.crt`. The relay's certificate is issued by int-EXAMPLE-CA, which is not in the container's trust store, and Grafana's `[smtp]` has no CA-file setting. I checked the existing mounted bundle (from OP1052) before using it: it holds all 118 roots of the container's system store plus int-EXAMPLE-CA (119 in total; 0 system roots missing). Outbound trust therefore only grows, and TLS verification stays on.
- Backups: `grafana/grafana.ini.before-smtp-op1055-20261124T033534Z`, `docker-compose.yml.before-smtp-op1055-20261124T033534Z`.
- **RESTART: yes.** I recreated only the Grafana container, with `docker compose up -d --no-deps grafana` at 2026-11-24T03:35:42Z (the env change requires a recreate). It was down for about 10 s. After the recreate, `/api/health` returned database ok, v13.3.1, and `https://graph.int.example.internal/api/health` returned 200. The only error lines in the logs were about the missing provisioning/plugins and provisioning/alerting directories. Both are "no such file or directory" for those folders. They are unrelated to SMTP. I did not check whether these lines also appeared before this change.

**Contact point:** "James email", uid `fg58aukm8kpvke`, type email, addresses `labadmin@example.com`.

**Policy:** the root stays `empty` (unchanged). I added ONE child route with matchers `op="1055"` AND `host="owui-db"`, sent to "James email". Read back from `/api/alertmanager/grafana/config/api/v1/alerts`: the route and the receiver are present. Only this rule currently carries these labels.

**Test notification:** `POST /apis/notifications.alerting.grafana.app/v1beta1/namespaces/default/receivers/SmFtZXMgZW1haWw/test` returned `{"status":"success"}` (the old v1 receivers/test endpoint has been removed in 13.x). The relay log on .202.75 shows it was accepted and relayed:
```
20:37:10 submission/smtpd: 15B8ABB722: client=grafana.int.example.internal[10.1.0.80]
20:37:10 qmgr: 15B8ABB722: from=<DoNotReply@example.com>, size=31135, nrcpt=1
20:37:10 disconnect ... ehlo=2 starttls=1 mail=1 rcpt=1 data=1 quit=1
20:37:11 smtp: 15B8ABB722: to=<labadmin@example.com>, relay=smtp.azurecomm.net:587, dsn=2.6.0, status=sent (250 2.6.0 ... Queued mail for delivery)
```
(Times are MST, 03:37Z.) I did not check inbox delivery. Azure accepting the message (250) is not the same as inbox delivery, so James should check Junk.
Note: the relay's own header rewrite changes the From display name to "CORTEX <DoNotReply@example.com>". That is existing relay policy, and I did not change it.
The two "lost connection after STARTTLS" lines from .202.80 at 20:34 were my openssl certificate probes, not Grafana.

## 2. UniFi fixed IPs (DevNet, VLAN 55)

I used the UniFi API method from memory: local Network API key from Vault `creds/network/unifi` (LDAP login, token revoked afterwards), UDM cert pin 862c32d5. I recorded the client fields before and after each write (feedback-read-unifi-client-network-before-and-after-a-write).

DevNet network id `916bffb7-453b-4a80-a808-fd4a1b0dc576` (vlan 55, 10.1.0.1/24). The MACs from `ip -br link` match vCenter (`govc device.info`). The rest/user records already existed. Each was updated with use_fixedip, fixed_ip, network_id, and a name (all names were blank before; convention `VM-<vCenter name>`):

| VM | MAC | rest/user _id | fixed_ip | name |
|---|---|---|---|---|
| owui-a | 02:00:00:81:c4:0d | 0988b9e1-6bac-471c-91ea-0086a50b129f | 10.1.0.166 | VM-owui-a |
| owui-b | 02:00:00:81:35:14 | 0b8a6002-5840-4900-9e31-f5f0f6e9f2b4 | 10.1.0.167 | VM-owui-b |
| owui-db | 02:00:00:81:45:b5 | 101799ec-015c-4c83-8306-4ff84e216cae | 10.1.0.168 | VM-owui-db |

Read-back of rest/user: `use_fixedip=True`, correct fixed_ip, network_id = DevNet. `virtual_network_override_enabled` is still False, the override id is still None, and blocked is still False (all unchanged). Read-back of live stat/sta: all three on DevNet at their IPs, showing the new name and fixed IP. No other client held .166–.169 as a fixed IP.

**VIP .169:** I created no fake client. As the supported way, I added a client **note** to the real holders. owui-a: "OP #1055: keepalived VRRP MASTER for Chat VIP 10.1.0.169 ...". owui-b: the same text with BACKUP. Read back OK, and the fixed-IP and network fields were unchanged by the note write.
Observation, not changed: UniFi shows owui-a's DHCP hostname as `kali` (a stale learned hostname on that client record). This is cosmetic.

## 3. Codex Registry — Chat VIP

The Registry has no VIP or service-address entity. I followed the existing precedent, systems row 437 `nifiprod` (kind other, role "...VIP (keepalived...)", hosted_on = the LB).

Created **systems id 447**: hostname `chat-vip`, kind `other`, category `VIP`, ip `10.1.0.169`, network_id 36 (DevNet), hosted_on_id 444 (owui-a, MASTER), lifecycle active, role "Chat VIP - keepalived VRRP virtual IP for chat.int.example.internal / chat.example.com; held by owui-a .166 (MASTER) / owui-b .167 (BACKUP) (OP #1055)". The `notes` field records the name "Chat VIP", the failover to owui-b (system 445), and OP #1055. `attributes` was not touched.
- `fqdn` is deliberately left empty: chat.int.example.internal still resolves to 10.1.0.44 (ollama-1) on DC1 today. Set it at DNS cutover.
- Path: `codex_registry.py upsert systems --skill deploy-vm --run-id op1055-chat-vip-20261124` returned 202 queued (queue 2263, change 18146; `notes` is a queued field for this skill). I approved it with the admin CLI on .202.62 as claude_admin: `registry.cli queue decide 2263 --approve --note "OP #1055 ... James approved 2026-11-24"`, which returned "applied; change 18147".
- Read-back `get systems hostname=chat-vip`: id 447, version 1, created_by cli:claude_admin, all fields as above.

## Not done / follow-ups
- Inbox delivery of the test email is not confirmed. James should check Outlook, including Junk.
- Registry 447 `fqdn` should be set after the chat.int / chat DNS cutover to .169.
- Cleanup: the local scratch script was deleted, and the remote /tmp temp dir on .202.80 was removed. The backups on .202.80 (listed above) are kept on purpose.
