# Part 3: sections 13-20, page assembly
from gen2 import *  # noqa
from gen1 import OUT, TOC, NV_COUNT

# Sections 13-15: rewritten from the P4 rehearsal + P5 cutover (seat t1y, 2026-11-24); old text kept in gen3.py.pre-p5-t1y
import os as _os
exec(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), 's13_15_p5.py'), encoding='utf-8').read())

# ------------------------------------------------------------------ 16
section('s16', '16', 'Backups and restore')
w('<!-- 2026-11-24 t1y: backup scripts rev 2 (docker exec pg_dump + NFS uploads job) installed and proven on owui-db; MinIO/WAL notes from the drafts no longer apply. -->')
p('What needs backing up: the Postgres database (all users, chats, settings, vectors), the NFS upload files, and the secrets (already in the secret manager). Redis is rebuildable state (AOF is on for convenience). App nodes are rebuildable from this guide plus their secrets; the model cache is re-downloadable. Lab: all three VMs also go into the nightly VM-image backup job (Veeam), which can snapshot them because they have no PCI passthrough.')
step('16.1', 'Install the nightly Postgres and uploads backups on the DB VM',
     '<code>pg_dump -Fc</code> of database openwebui (via <code>docker exec</code> into <code>owui-postgres</code>) plus roles, a row-count manifest and checksums. The NFS upload export gets a second job with the same pattern. Both are encrypted with GPG (AES256), kept 14 days locally, pushed off-host with a write-only rrsync key and read back with a read-only key to prove the copy. The passphrase and off-host keys are the existing ones from the old install (Vault <code>creds/apps/openwebui/backup</code> and <code>backup-offhost</code>); the off-host keys carry no source-IP restriction, so they work from the new DB VM unchanged.',
     [('1. Directories, then each secret file from the secret manager on stdin (one file per call)', r"""
ssh claude_admin@10.1.0.168 'sudo -n install -d -m 0700 -o root -g root /etc/open-webui-backup /var/backups/open-webui /var/backups/open-webui/pg /var/backups/open-webui/uploads'
python vaultkv.py get apps/openwebui/backup passphrase \
  | ssh claude_admin@10.1.0.168 "sudo -n install -m 0400 -o root -g root /dev/stdin /etc/open-webui-backup/passphrase"
python vaultkv.py get apps/openwebui/backup-offhost private_key_writeonly \
  | ssh claude_admin@10.1.0.168 "sudo -n install -m 0400 -o root -g root /dev/stdin /etc/open-webui-backup/offhost_ed25519"
python vaultkv.py get apps/openwebui/backup-offhost private_key_readonly \
  | ssh claude_admin@10.1.0.168 "sudo -n install -m 0400 -o root -g root /dev/stdin /etc/open-webui-backup/offhost_ro_ed25519"
python vaultkv.py get apps/openwebui/backup-offhost known_hosts \
  | ssh claude_admin@10.1.0.168 "sudo -n install -m 0644 -o root -g root /dev/stdin /etc/open-webui-backup/known_hosts"
"""), ('2. Prove the secret files (on the DB VM, as root)', r"""
cd /etc/open-webui-backup
for f in passphrase offhost_ed25519 offhost_ro_ed25519 known_hosts; do printf "%s cr=%s\n" $f $(tr -cd "\r" < $f | wc -c); done
for k in offhost_ed25519 offhost_ro_ed25519; do ssh-keygen -y -f $k | ssh-keygen -lf -; done   # compare with the public keys in the secret manager
ssh-keygen -lf known_hosts
"""), ('3. Scripts, units, timers; run both once', r"""
# from configs/backup/ (copied to the DB VM)
install -m 0750 -o root -g root owui-pg-backup.sh owui-uploads-backup.sh /usr/local/sbin/
install -m 0644 -o root -g root owui-pg-backup.service owui-pg-backup.timer owui-uploads-backup.service owui-uploads-backup.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now owui-pg-backup.timer owui-uploads-backup.timer
systemctl start owui-pg-backup.service; systemctl start owui-uploads-backup.service
cat /var/backups/open-webui/{pg,uploads}/LAST_STATUS /var/backups/open-webui/{pg,uploads}/LAST_OFFHOST_STATUS
systemctl list-timers 'owui-*' --no-pager
""")],
     check='Verified 2026-11-24. <b>Secret files:</b> passphrase 0400 64 bytes; both keys 0400 432 bytes; known_hosts 0644; every file <code>cr=0</code>. Key fingerprints <code>SHA256:X6mKX/tSLLNA…</code> (wo) and <code>SHA256:7XSp6+CjPFPt…</code> (ro) equal the Vault public keys; known_hosts is <code>SHA256:ctFrqcMtVMre…</code> (TrueNAS2, as recorded in Vault). <b>Both runs</b> rc=0 with <code>status=ok</code>: pg <code>owui-pg-20261124T032812Z</code> (2131 B, entries=6) and uploads <code>owui-uploads-20261124T032817Z</code> (415 B, files=0). Both off-host files show <code>verified=size+sha256 read back with read-only key</code>. Timers are next due at 02:15 and 02:45 America/Denver (09:19 / 09:49 UTC with the random delay).',
     nv=False,
     note='<b>Gotcha:</b> the first pass of step 1 came from a Windows admin box whose helper wrote text-mode stdout. Both private keys got <code>\\r\\n</code> line ends, and <code>ssh-keygen</code> said <code>not a key file</code>. The helper was switched to raw bytes and all four files were reinstalled; always run the <code>cr=</code> check. The service units have <code>ProtectSystem=full</code>; the scripts only write under <code>/var/backups</code> and <code>/run</code>, so that is fine.')
step('16.2', 'Uploads backup: what it covers', 'Installed and run in 16.1 (<code>owui-uploads-backup.sh</code> + timer). It copies <code>/srv/owui-uploads</code> (and <code>/srv/owui-samples</code> if present) with rsync, writes a MANIFEST and SHA256SUMS, encrypts with the same passphrase, and uses the same off-host push and read-back.',
     [r"""
sudo cat /var/backups/open-webui/uploads/LAST_STATUS
sudo cat /var/backups/open-webui/uploads/LAST_OFFHOST_STATUS
"""],
     check='Verified: <code>status=ok files=0 samples_included=no archive_bytes=415</code> and off-host <code>verified=size+sha256 read back with read-only key</code>. The export was empty at build time; the file-level restore is exercised at the migration rehearsal.',
     nv=False)
step('16.3', 'Test restore into a scratch database (monthly and after every upgrade)',
     'Proves a backup is usable without touching production. On an empty new install a <b>temporary canary</b> gives the test real data: rows plus a pgvector column and an HNSW index, removed again afterwards.',
     [('restore-test.sh, as root on the DB VM', r"""
set -euo pipefail
PSQL=(docker exec -i -u postgres owui-postgres psql -X -v ON_ERROR_STOP=1 -q)
# 1. temporary canary (skip on a live install that already has data)
"${PSQL[@]}" -d openwebui <<'SQL'
CREATE SCHEMA restore_canary_1055;
CREATE TABLE restore_canary_1055.t (id int PRIMARY KEY, note text, emb vector(3));
INSERT INTO restore_canary_1055.t SELECT g, 'row '||g, ARRAY[g, g*2, g*3]::real[]::vector FROM generate_series(1,500) g;
CREATE INDEX ON restore_canary_1055.t USING hnsw (emb vector_l2_ops);
SQL
LIVE=$("${PSQL[@]}" -d openwebui -tA -c "select count(*)||':'||md5(string_agg(id||note||emb::text, ',' order by id)) from restore_canary_1055.t")
# 2. backup
systemctl start owui-pg-backup.service
DEST=/var/backups/open-webui/pg; ARCHIVE=$(find "$DEST" -maxdepth 1 -type f -name 'owui-pg-*.tar.zst.gpg' | sort | tail -n1)
# 3. checksum, decrypt, bundle checksums
(cd "$DEST" && sha256sum -c "$(basename "$ARCHIVE").sha256")
WORK=$(mktemp -d /var/backups/open-webui/.restore-test.XXXXXX); GHOME=$(mktemp -d "$WORK/.gnupg.XXXXXX"); chmod 0700 "$WORK" "$GHOME"
gpg --homedir "$GHOME" --batch --quiet --no-tty --pinentry-mode loopback --passphrase-file /etc/open-webui-backup/passphrase \
    --no-symkey-cache --decrypt "$ARCHIVE" | zstd -dq | tar -C "$WORK" -xf -
gpgconf --homedir "$GHOME" --kill all >/dev/null 2>&1 || true; rm -rf "$GHOME"
B=$(find "$WORK" -mindepth 1 -maxdepth 1 -type d | head -n1)
(cd "$B" && sha256sum --quiet -c SHA256SUMS); grep -E '^(time|image|mode)=' "$B/MANIFEST"
# 4. restore into a scratch DB
"${PSQL[@]}" -d postgres <<'SQL'
DROP DATABASE IF EXISTS openwebui_restore_test;
CREATE DATABASE openwebui_restore_test OWNER openwebui ENCODING 'UTF8' TEMPLATE template0;
\connect openwebui_restore_test
CREATE EXTENSION IF NOT EXISTS vector;
SQL
cat "$B/openwebui.dump" | docker exec -i -u postgres owui-postgres pg_restore --no-owner --no-privileges --exit-on-error -d openwebui_restore_test
REST=$("${PSQL[@]}" -d openwebui_restore_test -tA -c "select count(*)||':'||md5(string_agg(id||note||emb::text, ',' order by id)) from restore_canary_1055.t")
"${PSQL[@]}" -d openwebui_restore_test -tA -c "select indexname from pg_indexes where schemaname='restore_canary_1055'" \
  -c "select id from restore_canary_1055.t order by emb <-> '[10,20,30]' limit 1"
[ "$LIVE" = "$REST" ] && echo "RESTORE VERIFIED" || { echo "RESTORE MISMATCH"; exit 1; }
# on a live install also compare rows.* in $B/MANIFEST with counts in the scratch DB (user, chat, file, config)
# 5. control: a one-byte change must be detected
cp "$B/openwebui.dump" "$WORK/bad.dump"; printf X | dd of="$WORK/bad.dump" bs=1 seek=100 conv=notrunc status=none
[ "$(sha256sum < "$WORK/bad.dump")" != "$(sha256sum < "$B/openwebui.dump")" ] && echo "control: corruption detected"
# 6. cleanup, then a clean backup without the canary
"${PSQL[@]}" -d postgres -c "DROP DATABASE openwebui_restore_test;"
"${PSQL[@]}" -d openwebui -c "DROP SCHEMA restore_canary_1055 CASCADE;"
rm -rf "$WORK"; systemctl start owui-pg-backup.service
""")],
     check='Verified 2026-11-24: live <code>500:<CF_ID_2></code>, archive <code>owui-pg-20261124T032857Z...: OK</code>, bundle SHA256SUMS OK, MANIFEST image = pinned digest; restored <code>500:<CF_ID_2></code> &rarr; <b>RESTORE VERIFIED</b>; HNSW index <code>t_emb_idx</code> present; nearest neighbour of [10,20,30] = id 10 (correct); corruption control detected. After cleanup the live DB has only schema <code>public</code> with 0 tables, the databases are openwebui/postgres/template0/template1, and the clean backup <code>owui-pg-20261124T032903Z</code> was off-host verified.',
     nv=False,
     note='The archive taken during the test (<code>owui-pg-20261124T032857Z</code>) holds only the throwaway canary. The write-only rrsync key cannot delete it on TrueNAS2, so it ages out with the retention. On a live install skip step 1 and compare the MANIFEST row counts instead.')
step('16.4', 'Full restore (disaster recovery, in a window)',
     'Rebuild the DB VM from this guide if needed, then restore data, then start A before B.',
     [r"""
# 1. on A and B:   sudo systemctl stop open-webui
# 2. decrypt the chosen archive as in 16.3
sudo docker exec -i -u postgres owui-postgres psql -X -d postgres -c "DROP DATABASE IF EXISTS openwebui" -c "CREATE DATABASE openwebui OWNER openwebui"
sudo docker exec -i -u postgres owui-postgres psql -X -d openwebui -c "CREATE EXTENSION IF NOT EXISTS vector"
sudo cat $B/openwebui.dump | sudo docker exec -i -u postgres owui-postgres pg_restore --exit-on-error -d openwebui
# 3. restore /srv/owui-uploads from its archive, then: sudo chown -R 10055:10055 /srv/owui-uploads
# 4. optional: flush Redis (ephemeral state only)
# 5. start A, wait for /ready, then start B
"""], check='Counts match the manifest; sign-in, history and file downloads work on both nodes; <code>WEBUI_SECRET_KEY</code> on both nodes equals the secret-manager value (otherwise stored secrets cannot be decrypted).')
end()

# ------------------------------------------------------------------ 17
section('s17', '17', 'Upgrade procedure',
        'An Open WebUI version change is a short full outage (rule 3). OS, nginx, haproxy and keepalived patches can go one node at a time.')
step('17.1', 'Prepare', 'Pick the new image and prove you can go back.',
     [r"""
# choose a release tag pushed at least 2 weeks ago; read its release notes for migration warnings
sudo docker pull ghcr.io/open-webui/open-webui:<new tag>        # on A and B, ahead of the window
sudo docker image inspect --format '{{index .RepoDigests 0}}' ghcr.io/open-webui/open-webui:<new tag>
# on the DB VM, immediately before the window:
sudo systemctl start owui-pg-backup.service && sudo cat /var/backups/open-webui/pg/LAST_STATUS
df -h / /srv
"""], check='The new digest is recorded; a fresh backup shows <code>status=ok</code> and was pushed off-host; disk has room.')
step('17.2', 'Upgrade: stop B, upgrade A, /ready, then B',
     'B must be down before A migrates, and must not start until A is ready on the new version.',
     [r"""
# B:  sudo systemctl stop open-webui
# A and B: set OWUI_IMAGE in /root/owui-ha.vars to the new digest, re-render compose (9.5)
# A:
sudo systemctl restart open-webui
until curl -fsS -o /dev/null http://127.0.0.1:8080/ready; do sleep 5; done; curl -s http://127.0.0.1:8080/api/version
# B (only now):
sudo systemctl start open-webui
until curl -fsS -o /dev/null http://127.0.0.1:8080/ready; do sleep 5; done; curl -s http://127.0.0.1:8080/api/version
"""], check='Both report the new version; <code>alembic_version</code> moved forward once; no IntegrityError in B\'s log; run 15.1-15.3.')
step('17.3', 'OS and proxy patching (rolling)', 'Same procedure as 5.6 (it was proven there on the live system): needrestart list-only and staggered, non-persistent upgrade timers on all three, a VIP watcher on an observer host, then <b>B, then A, then the DB VM last</b> in a quiet window.',
     [r"""
# per node, as root (5.6 step 3: patch-node.sh app|db)
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
apt-get update -qq && apt-get -y -qq -o Dpkg::Options::=--force-confold full-upgrade    # docker.io/compose/containerd/runc stay held (6.3)
systemctl reboot
# app node, after the reboot (5.6 step 4):
until curl -fsS -o /dev/null http://127.0.0.1:8080/ready; do sleep 5; done
systemctl is-active open-webui nginx haproxy keepalived owui-ops-relay.socket; findmnt -no SOURCE,FSTYPE /srv/owui-uploads
curl -s "http://127.0.0.1:8404/stats;csv" | awk -F, '/^owui_back,owui-/{print $2, $18}'      # both UP before the next node
# DB VM: docker inspect -f {{.State.Health.Status}} owui-postgres owui-redis ; then on A and B check NFS (no stale handle)
"""], check='Lab 2026-11-24 (live system, after cutover): <b>owui-b</b> 06:05-06:07:31, <code>/ready</code> 200 and back in haproxy, no failed probes. <b>owui-a</b> 06:15-06:18:18: VIP to B at 06:17:12 and back at 06:18:16 (preempt); <b>2 of 878</b> probes failed (handover and handback). <b>owui-db</b> 06:25-06:27:26: <b>~24 s outage</b>, 45 of 1111 probes failed, both nodes ready within 6 s of the DB (see 15.7). All three ended on kernel 6.8.0-151, 0 upgradable.',
     nv=False,
     note='An Open WebUI image change is not a rolling patch: use 17.2. Never patch A and B at the same time; the staggered timers in 5.6 keep unattended upgrades apart.')
end()

# ------------------------------------------------------------------ 18
section('s18', '18', 'Rollback')
step('18.1', 'Roll back the cutover (to the old install)',
     'Possible while the old host is untouched (lab: old <code>webui.db</code> intact, v0.13.4 image kept, chat vhosts unlinked but kept in <code>sites-available</code>, <code>open-webui</code> disabled). <b>Anything created on the new stack after cutover is lost</b> unless copied back. Steps as written in the cutover report; documented, not executed.',
     [r"""
# 1. app nodes A and B: stop the new stack
sudo systemctl stop open-webui ; sudo systemctl disable --now owui-ops-relay.socket
# 2. DNS back to the old host (lab: python -I p5_dns_flip.py 10.1.0.44 = DC1 A record + UDM chat.example.com, then cache clears)
#    DC1: chat A record -> OLD_HOST_IP ; Clear-DnsServerCache on DC1 and DC2 (DC2 converges by AD replication, ~1 min)
#    UDM: chat.example.com static record -> OLD_HOST_IP
# 3. tunnel connectors: flush the resolver cache, then a rolling restart (tunnel1, then tunnel2)
sudo resolvectl flush-caches ; sudo systemctl restart cloudflared
# 4. old host: broker socket back (C3 rollback), chat vhosts back, old app on
sudo rm /etc/systemd/system/openwebui-ops-broker.socket.d/10-relay.conf ; sudo systemctl daemon-reload
sudo systemctl stop openwebui-ops-broker.service openwebui-ops-broker.socket ; sudo systemctl start openwebui-ops-broker.socket
sudo ln -s /etc/nginx/sites-available/chat /etc/nginx/sites-enabled/ ; sudo ln -s /etc/nginx/sites-available/chat-public /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo systemctl enable --now open-webui
# 5. verify
curl -s -o /dev/null -w '%{http_code}\n' https://chat.int.example.internal/health ; # + one interactive sign-in on each name
"""],
     check='Both names resolve to the old host; <code>chat.int</code> <code>/health</code> 200; a sign-in works on both names; the new nodes\' nginx logs stop receiving traffic. <b>Not run in the lab</b> (no blocker was found after cutover).',
     note='If the old image was pruned, the rollback needs the pinned digest pulled again first; the lab kept <code>open-webui:v0.13.4</code> <code>d5168bfbc286</code> on the old host for this reason.',
     comment='Source conflict: out/kimi-testplan.md section 7.3 says to repoint the Cloudflare tunnel ingress during rollback; out/kimi-edge.md and BUILD-PLAN say the tunnel ingress is hostname-based and never changes (rollback = DNS + cloudflared restart). Guide follows BUILD-PLAN and p5-cutover.md.')
step('18.2', 'Roll back an upgrade', 'Reverting the image alone does not undo a schema migration; restore the pre-upgrade dump.',
     [r"""
# stop B, stop A; restore the dump taken in 17.1 (16.4 steps 2-3); set OWUI_IMAGE back to the old digest on both; re-render compose
# start A, wait for /ready, then B
"""], check='Both nodes report the old version and data matches the pre-upgrade manifest.')
end()

# ------------------------------------------------------------------ 19
section('s19', '19', 'Sign-off checklist')
items = [
    'Addresses reserved; inventory rows, DNS A/PTR for all three VMs; DRS anti-affinity rule present',
    'Fleet baseline on all three: admin access, directory join, Prometheus UP, logs arriving in Graylog, Wazuh active, scanner access',
    'Certificates: both front-end certs identical on A and B; sidecar cert on the MCP VM; expiry dates in monitoring',
    'DB VM: Postgres and Redis healthy, bound to DB_IP + 127.0.0.1 only; vector extension present; NFS v4.2-only export to the two app IPs',
    'Firewalls match the PPSM table; a non-app host cannot reach 5432, 6379, 2049, 8080 or 8443',
    'ENABLE_DB_MIGRATIONS true on A, false on B; env files otherwise identical (hash compare); WEBUI_SECRET_KEY equals the old value',
    'haproxy checks /ready and shows both servers UP; keepalived holds the VIP on exactly one node',
    'Migration: every table count matches; upload manifest hashes match; stored URLs rewritten; vectors rebuilt (knowledge and per-file)',
    'Pre-flight from both tunnel connectors returned 200 for both Host headers before the DNS change',
    'Both DNS records (AD CHAT_FQDN, UDM PUBLIC_FQDN) point at the VIP; cloudflared restarted on both connectors',
    'Sign-in: SSO on both names, LDAP, break-glass admin; same user IDs and history',
    'Every Ollama backend, tool server, terminal and RAG query works from both nodes; upload on A readable on B',
    'Drills A-D passed with times recorded; user stayed signed in',
    'Nightly database backup OK with off-host read-back; uploads backup in place; one scratch restore done',
    'Rollback path still possible (old host untouched) until the soak ends; then decommission the old app and archive its data',
    'TTL restored to 1 h; open items (Postgres/Redis TLS, NFS Kerberos, Home Assistant plain HTTP, Kali /kali details) accepted or ticketed',
]
w('<ul class="checklist">' + ''.join(f'<li><label><input type="checkbox"> {i}</label></li>' for i in items) + '</ul>')
end()

# Sections 21-36: data lake part (OP #1065, coordinator labadmin-7e); placed before the appendix so the appendix stays last
exec(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), 's22_datalake.py'), encoding='utf-8').read())

# Sections 40-49 (Open WebUI configuration by hand), 50-59 (MCP VM ollama-1), 60-67 (operations after cutover); OP #1074 integration
for _mod in ('s40_owui_config.py', 's41_toolhost.py', 's42_ops.py'):
    exec(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), _mod), encoding='utf-8').read())

# ------------------------------------------------------------------ 20
section('s20', '68', 'Appendix: file index',
        'Every file the build puts on a host. Sources are under <code>C:/Users/labadmin/Scripts/owui-ha/configs/</code> unless noted; this guide\'s templates are the generic versions. Covers parts 0-19; files of the data lake (21-36), Open WebUI configuration exports (40-49, <code>configs/owui-config/</code>), MCP VM (50-59) and operations (60-67) are listed with path, owner and mode in the step that installs them.')
table(['Host', 'Path', 'Owner / mode', 'Source', 'Section'], [
    ['all', '/root/owui-ha.vars', 'root 0600', 'this guide', '0.1'],
    ['all', '/usr/local/sbin/owui-render', 'root 0755', 'this guide', '0.2'],
    ['DB', '/srv/owui-db/compose.yaml', 'root 0640', 'compose/owui-db/compose.yaml', '7.5'],
    ['DB', '/srv/owui-db/secrets.env', 'root 0600', 'compose/owui-db/secrets.env.template', '7.3'],
    ['DB', '/srv/owui-db/redis-users.acl.conf', '999:999 0600', 'compose/owui-db/redis-users.acl.conf.template', '7.5 + 61.3'],
    ['DB', '/srv/owui-db/initdb/01-openwebui.sh', 'root 0755', 'compose/owui-db/initdb/01-openwebui.sh', '7.4'],
    ['DB', '/etc/exports.d/owui-uploads.exports', 'root 0644', 'compose/owui-db/exports', '7.8'],
    ['DB', '/etc/nfs.conf.d/50-owui-v4.2-only.conf', 'root 0644', 'compose/owui-db/nfs-notes.md', '7.8'],
    ['DB', '/srv/postgres/data, /srv/redis/data', '999:999 0700', 'compose header', '7.2'],
    ['DB', '/srv/owui-uploads', 'owui-uploads 0750', 'nfs-notes.md', '7.8'],
    ['DB', '/usr/local/sbin/owui-pg-backup.sh + .service + .timer', 'root 0750 / 0644', 'backup/', '16.1'],
    ['DB', '/etc/open-webui-backup/{passphrase,offhost_*,known_hosts}', 'root 0400/0600/0644', 'secret manager', '16.1'],
    ['DB', '/etc/open-webui/migration.env (temporary)', 'root 0600', 'rehearse/README.md', '13.7'],
    ['A, B', '/etc/open-webui/open-webui.env', 'root 0600', 'compose/owui-app/open-webui.env.template', '9.4'],
    ['A, B', '/etc/open-webui/node.env', 'root 0600', 'compose/owui-app/node-owui-a.env / node-owui-b.env', '9.4'],
    ['A, B', '/etc/open-webui/compose/compose.yaml', 'root 0644', 'compose/owui-app/compose.yaml', '9.5'],
    ['A, B', '/etc/open-webui/{int-EXAMPLE-CA.crt,oidc-ca-bundle.crt}', 'root 0644', 'copied from the old host', '4.4'],
    ['A, B', '/etc/systemd/system/open-webui.service', 'root 0644', 'compose/owui-app/open-webui.service', '9.7'],
    ['A, B', '/etc/fstab (uploads line)', 'root 0644', 'compose/owui-app/fstab.owui-uploads', '9.2'],
    ['A, B', '/etc/nginx/ssl/chat.int.example.internal.{crt,key}, chat.example.com.{crt,key}', 'root 0644 / 0600', 'internal CA (copied from the old host)', '4.3'],
    ['A, B', '/etc/nginx/sites-available/chat', 'root 0644', 'nginx-chat.conf (split into two server blocks)', '9.8'],
    ['A, B', '/etc/haproxy/haproxy.cfg', 'root 0644', 'haproxy.cfg (/ready check)', '9.10 + 63.1'],
    ['A / B', '/etc/keepalived/keepalived.conf', 'root 0600', 'keepalived-owui-a.conf / -b.conf', '9.11'],
    ['A, B', '/etc/sysctl.d/99-owui-vip.conf', 'root 0644', '99-owui-vip-sysctl.conf', '9.11'],
    ['A, B', '/etc/ufw/before.rules (VRRP line)', 'root 0640', 'nginx-chat.conf header', '10.2'],
    ['A, B', '/etc/systemd/system/owui-ops-relay.socket + owui-ops-relay@.service', 'root 0644', 'owui-node/owui-ops-relay.socket, owui-ops-relay@.service', '9.9'],
    ['A, B', '/var/lib/owui-ops-relay/.ssh/{id_ecdsa,known_hosts}', 'owui-ops-relay 0600 / 0644', 'generated on the node (key never leaves it)', '9.9'],
    ['MCP VM', '/etc/nginx/sites-available/owui-sidecars', 'root 0644', 'ollama1/nginx-owui-sidecars.conf', '8.1'],
    ['MCP VM', '/etc/nginx/owui-sidecars/jadx-bearer.map', 'root 0600', 'secret manager', '8.1'],
    ['MCP VM', '/etc/nginx/ssl/owui-sidecars.int.example.internal.{crt,key}', 'root 0644 / 0600', 'internal CA', '4.5'],
    ['MCP VM', '/etc/systemd/system/openwebui-ops-broker.socket.d/10-relay.conf', 'root 0644', 'ollama1/ops-relay-ollama1.md', '8.3'],
    ['MCP VM', '/etc/ssh/sshd_config.d/61-owui-ops-relay.conf, /etc/ssh/authorized_keys.d/owui-ops-relay', 'root 0644', 'ollama1/ops-relay-ollama1.md', '8.3'],
])
end()

# Section 0 fill-ins (open findings + rebuild order), built from the final TOC; OP #1074 integration
exec(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), 's00_order.py'), encoding='utf-8').read())
# Runbook tab (OP #1079): commands in rebuild order with variable substitution
exec(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), 's99_runbook.py'), encoding='utf-8').read())

# ------------------------------------------------------------------ page
CSS = r"""
:root{--bg:#fbfbf9;--fg:#1d1f21;--muted:#5d6166;--panel:#ffffff;--border:#d9dbd6;--accent:#1f5fa8;--accent-soft:#e7eef8;
--code-bg:#f2f3f0;--code-fg:#1d1f21;--nv-bg:#fff1d6;--nv-fg:#7a4a00;--nv-bd:#e8c27a;--bad-bg:#fde8e6;--bad-fg:#9b1c12;--ok-fg:#1d6b35;--check-bd:#2e7d4f;--row-alt:#f6f6f3}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--bg:#16181a;--fg:#e4e6e8;--muted:#a3a8ae;--panel:#1d2023;--border:#33383d;--accent:#7fb0ef;--accent-soft:#1d2c3f;
--code-bg:#202326;--code-fg:#e4e6e8;--nv-bg:#3a2c10;--nv-fg:#f3c873;--nv-bd:#6d5420;--bad-bg:#3b1a17;--bad-fg:#ff9d92;--ok-fg:#7fd49a;--check-bd:#4caf74;--row-alt:#1a1d20}}
:root[data-theme="dark"]{color-scheme:dark;--bg:#16181a;--fg:#e4e6e8;--muted:#a3a8ae;--panel:#1d2023;--border:#33383d;--accent:#7fb0ef;--accent-soft:#1d2c3f;
--code-bg:#202326;--code-fg:#e4e6e8;--nv-bg:#3a2c10;--nv-fg:#f3c873;--nv-bd:#6d5420;--bad-bg:#3b1a17;--bad-fg:#ff9d92;--ok-fg:#7fd49a;--check-bd:#4caf74;--row-alt:#1a1d20}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font-family:"IBM Plex Sans",-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;font-size:15px;line-height:1.55}
code,pre{font-family:"IBM Plex Mono",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:13px}
p code,li code,td code,h3 code{background:var(--code-bg);padding:1px 4px;border-radius:3px;overflow-wrap:anywhere}
a{color:var(--accent)}
.wrap{max-width:1380px;margin:0 auto;padding-block:0 64px;padding-inline:16px;display:grid;grid-template-columns:1fr;gap:28px}
header.top{padding:28px 0 8px;border-bottom:2px solid var(--fg);margin-bottom:8px;display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end;justify-content:space-between}
header.top h1{margin:0;font-size:28px;letter-spacing:-.01em}
header.top .meta{color:var(--muted);font-size:13px}
.themebtn{font:inherit;font-size:12px;border:1px solid var(--border);background:var(--panel);color:var(--fg);border-radius:4px;padding:4px 10px;cursor:pointer}
nav.toc{font-size:13.5px}
nav.toc details{border:1px solid var(--border);background:var(--panel);border-radius:6px;padding:8px 12px}
nav.toc summary{font-weight:600;cursor:pointer}
nav.toc ol{list-style:none;margin:8px 0 0;padding:0}
nav.toc li a{display:flex;gap:8px;padding:3px 4px;text-decoration:none;color:var(--fg);border-radius:3px}
nav.toc li a:hover,nav.toc li a.on{background:var(--accent-soft);color:var(--accent)}
nav.toc .n{color:var(--muted);min-width:22px;text-align:right;font-variant-numeric:tabular-nums}
nav.toc .count{margin-top:10px;color:var(--muted);font-size:12px}
@media (min-width:1000px){.wrap{grid-template-columns:270px minmax(0,1fr)}nav.toc{position:sticky;top:16px;align-self:start;max-height:calc(100vh - 32px);overflow:auto}header.top{grid-column:1/-1}}
main{min-width:0}
section.phase{border-top:1px solid var(--border);padding-top:18px;margin-top:30px}
section.phase h2{font-size:22px;margin:0 0 10px;display:flex;gap:10px;align-items:baseline}
.pn{display:inline-block;min-width:34px;text-align:center;background:var(--fg);color:var(--bg);border-radius:4px;font-size:15px;padding:2px 6px}
h3.sub{font-size:16px;margin:22px 0 8px}
.intro{color:var(--fg);max-width:80ch}
p{max-width:90ch}
.step{background:var(--panel);border:1px solid var(--border);border-radius:6px;padding:12px 16px;margin:14px 0}
.step h3{margin:0 0 6px;font-size:16px;display:flex;flex-wrap:wrap;gap:8px;align-items:baseline}
.sn{font-family:"IBM Plex Mono",ui-monospace,monospace;color:var(--accent);font-size:14px}
.nv{font-size:11px;font-weight:600;background:var(--nv-bg);color:var(--nv-fg);border:1px solid var(--nv-bd);border-radius:10px;padding:1px 8px;white-space:nowrap;font-family:"IBM Plex Sans",sans-serif}
.why{margin:4px 0 8px;color:var(--muted)}
.check{margin:10px 0 2px;padding:6px 10px;border-left:3px solid var(--check-bd);background:var(--row-alt)}
.check b{color:var(--ok-fg)}
.note{font-size:13.5px;color:var(--muted)}
.cb{position:relative;margin:8px 0}
.cl{font-family:"IBM Plex Mono",ui-monospace,monospace;font-size:12px;color:var(--muted);padding:2px 0 4px}
.cb pre{margin:0;background:var(--code-bg);color:var(--code-fg);border:1px solid var(--border);border-radius:5px;padding:12px 14px;overflow-x:auto;line-height:1.45}
.copy{position:absolute;top:6px;right:6px;font:12px "IBM Plex Sans",sans-serif;border:1px solid var(--border);background:var(--panel);color:var(--fg);border-radius:4px;padding:2px 8px;cursor:pointer;opacity:.85}
.cb .cl + pre + .copy,.cb .cl ~ .copy{top:26px}
.copy:hover{opacity:1}
pre.diagram{background:var(--code-bg);border:1px solid var(--border);border-radius:5px;padding:12px 14px;overflow-x:auto;font-size:12px;line-height:1.35}
.callout{border:1px solid var(--nv-bd);background:var(--nv-bg);color:var(--fg);border-radius:6px;padding:10px 14px;margin:12px 0;max-width:90ch}
.tw{overflow-x:auto;margin:10px 0}
table{border-collapse:collapse;width:100%;font-size:13.5px;background:var(--panel)}
th,td{border:1px solid var(--border);padding:6px 8px;text-align:left;vertical-align:top}
th{background:var(--row-alt);font-weight:600}
tbody tr:nth-child(even){background:var(--row-alt)}
table.ppsm{min-width:1100px}
.plain{color:var(--bad-fg);background:var(--bad-bg);font-weight:700;padding:0 5px;border-radius:3px}
.enc{color:var(--ok-fg);font-weight:600}
tr.plainrow td:first-child{box-shadow:inset 3px 0 0 var(--bad-fg)}
ol.rules li{margin:6px 0;max-width:90ch}
ul.checklist{list-style:none;padding:0}
ul.checklist li{padding:6px 8px;border-bottom:1px solid var(--border)}
ul.checklist input{margin-right:8px}
footer{color:var(--muted);font-size:12.5px;border-top:1px solid var(--border);margin-top:40px;padding-top:12px}
"""

JS = r"""
(function(){
  document.querySelectorAll('.cb').forEach(function(cb){
    var pre=cb.querySelector('pre'); if(!pre) return;
    var b=document.createElement('button'); b.className='copy'; b.type='button'; b.textContent='copy';
    if(cb.querySelector('.cl')) b.style.top='26px';
    b.addEventListener('click',function(){
      var t=pre.innerText;
      try{
        navigator.clipboard.writeText(t).then(function(){b.textContent='copied';setTimeout(function(){b.textContent='copy';},1400);},
          function(){b.textContent='copy failed';setTimeout(function(){b.textContent='copy';},1800);});
      }catch(e){b.textContent='copy failed';setTimeout(function(){b.textContent='copy';},1800);}
    });
    cb.appendChild(b);
  });
  var d=document.querySelector('nav.toc details');
  var mq=window.matchMedia('(min-width:1000px)');
  function sync(){ if(d){ d.open = mq.matches; } }
  sync(); try{ mq.addEventListener('change',sync); }catch(e){ mq.addListener(sync); }
  document.querySelectorAll('nav.toc a').forEach(function(a){ a.addEventListener('click',function(){ if(!mq.matches && d) d.open=false; }); });
  var links={}; document.querySelectorAll('nav.toc a').forEach(function(a){ links[a.getAttribute('href').slice(1)]=a; });
  if('IntersectionObserver' in window){
    var io=new IntersectionObserver(function(es){ es.forEach(function(e){ if(e.isIntersecting){ Object.values(links).forEach(function(l){l.classList.remove('on');}); var l=links[e.target.id]; if(l) l.classList.add('on'); } }); },{rootMargin:'-10% 0px -80% 0px'});
    document.querySelectorAll('section.phase').forEach(function(s){ io.observe(s); });
  }
  var root=document.documentElement, btn=document.getElementById('themebtn'), modes=['system','light','dark'];
  function label(m){ btn.textContent='Theme: '+m; }
  var cur='system'; try{ cur=localStorage.getItem('owui-guide-theme')||'system'; }catch(e){}
  function apply(m){ if(m==='system') root.removeAttribute('data-theme'); else root.setAttribute('data-theme',m); label(m); }
  apply(cur);
  btn.addEventListener('click',function(){ cur=modes[(modes.indexOf(cur)+1)%3]; apply(cur); try{ localStorage.setItem('owui-guide-theme',cur); }catch(e){} });
})();
"""

CONFLICTS = """
Source conflicts found while writing (BUILD-PLAN.md and coordinator facts win; each is also noted inline):
 1. configs/haproxy.cfg health-checks /health; BUILD-PLAN + tars-multiinstance say /ready -> guide uses /ready.
 2. open-webui.env.template sets ENABLE_DB_MIGRATIONS=true identically on both nodes; BUILD-PLAN: true on A, false on B -> guide splits.
 3. initdb comment treats PGVECTOR_CREATE_EXTENSION=true as harmless and the env template omits it; BUILD-PLAN: false -> guide sets false.
 4. rick-capacity puts owui-db on Host_3_Local; BUILD-PLAN D1 = vSAN -> guide follows D1.
 5. backup/* and RESTORE.md still assume MinIO; D2 = NFS -> MinIO mirror dropped, uploads backup step added (undrafted).
 6. owui-pg-backup.sh WAL bundling expects a host wal_archive dir and archive_command; Postgres is containerized with no archive_command -> only pg_dump is wired; PITR not available.
 7. RESTORE.md uses host "sudo -u postgres psql"; Postgres runs in Docker -> guide uses docker exec.
 8. kimi-testplan rollback 7.3 repoints the Cloudflare tunnel; kimi-edge/BUILD-PLAN: tunnel never changes -> DNS-only rollback.
 9. kimi-testplan and kimi-backup describe MinIO uploads; NFS now.
10. Secret paths differ between drafts (creds/apps/openwebui/{app,postgres,redis,...} vs verified .../devnet etc. vs proposed .../ha-db vs kv/openwebui/*).
11. rehearse/04 extracts uploads as root (keeps root ownership); nfs-notes says chown 10055 -> guide adds chown -R 10055:10055.
12. CORS_ALLOW_ORIGIN appears only in tars-multiinstance [U]; left as a commented optional line.
13. BUILD-PLAN "stop .44 Open WebUI, final snapshot" vs snapshot method needing a running container -> guide stops old nginx (write freeze), snapshots inside the container, then stops it.
14. configs/nginx-chat.conf has one server block / one cert for both names; coordinator late fact: two server blocks, two certs -> guide follows the coordinator.
15. henry-sidecars.md option A (socket /run/openwebui-ops/broker.sock, 'restrict' keys, ingress name owui-tools) superseded; the chrooted -L forward drafted next (v1) could not work and was replaced before cutover by relay v2 (ForceCommand bridge, 'restrict' keys, DisableForwarding; configs/ollama1/ops-relay-v2-C3-runbook.md).
"""


def build():
    nav = ''.join(f'<li><a href="#{sid}"><span class="n">{num}</span><span>{esc(t)}</span></a></li>' for sid, num, t in TOC)
    head = f"""<title>Open WebUI HA Install Guide</title>
<meta name="description" content="Repeatable manual for Open WebUI in HA Option A: two app VMs behind a keepalived VIP plus one Postgres/Redis/NFS DB VM, with SQLite migration and cutover.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@400;600;700&display=swap" rel="stylesheet">
<style>{CSS}{RB_CSS}</style>
<!--{CONFLICTS}-->
"""
    body = f"""<div class="wrap">
<header class="top"><div><h1>Open WebUI HA Install Guide</h1>
<div class="meta">Option A: 2 app VMs + 1 DB VM, migration from single-container SQLite, same URL. OpenProject #1055. Built and cut over 2026-11-24. <b>{NV_COUNT[0]}</b> steps not yet verified in lab.</div></div>
<div class="tabs" role="tablist"><button class="tab" data-tab="guide" role="tab" aria-selected="true" type="button">Guide</button><button class="tab" data-tab="rb" role="tab" aria-selected="false" type="button">Runbook (copy-paste)</button><button class="themebtn" id="themebtn" type="button">Theme: system</button></div></header>
<nav class="toc" aria-label="Contents"><details open><summary>Contents</summary><ol>{nav}</ol>
<div class="count">{NV_COUNT[0]} steps tagged "Not yet verified in lab"</div></details></nav>
<main id="view-guide">
{''.join(OUT)}
<footer>Sources: C:/Users/labadmin/Scripts/owui-ha/BUILD-PLAN.md, out/*.md, configs/**. No secret values appear in this document. Generated for coordinator session labadmin-7e.</footer>
</main>
{RUNBOOK_HTML}</div>
<script>{JS}{RB_JS}</script>
"""
    return head + body


if __name__ == '__main__':
    html_doc = build()
    path = _os.environ.get('GUIDE_OUT') or r'C:/Users/labadmin/Scripts/html-guides/openwebui-ha-install-guide.html'
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(html_doc)
    print('wrote', path, len(html_doc), 'bytes;', NV_COUNT[0], 'NV steps;', len(TOC), 'sections')
