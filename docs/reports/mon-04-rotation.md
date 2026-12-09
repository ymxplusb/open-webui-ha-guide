# mon-04: exposed-credential fixes, OP #1067, 2026-11-24 08:07-08:25 UTC (agent-rotate, coordinator labadmin-7e)

James approved all three items (OP #1067). No secret value was printed, logged or written anywhere except where it belongs. Secrets
travelled Vault -> local process -> ssh STDIN (alone, binary), into scripts already copied to the host as files. Value checks use
12-character sha256 fingerprints or `grep -F -f <root-only tmpfs file>`, and report paths only.

## 1. GitLab PAT embedded in `C:\Users\labadmin\example-monitoring` origin

**Token identified** (`GET /api/v4/personal_access_tokens/self`, token sent as a `PRIVATE-TOKEN` header read from the URL inside a script):

| field | value |
|---|---|
| id | 3 |
| name | `api-automation-1777671913` |
| owner | `claude_admin` (user id 6) |
| scopes | `api` |
| created / expires | 2026-05-01 / 2027-05-01 |
| last used | 2026-11-24 08:08 UTC (the identification call itself; GitLab throttles this field) |
| sha256 fp | ad9fd4784ae6 |

The remote host is `git.int.example.internal` (= .202.81, GitLab 19.5.8).

**Consumers checked before revoking (nothing else depended on it):**
- Vault `creds/apps/gitlab/*` (8 entries: devnet, devnet-root, devnet-sonar-runner, entra-sso, james-personal, root-claude-automation, runner-tokens, sonarqube-integration): no field held this value.
- GitLab CI variables (root token from Vault, admin API): instance level, all 4 groups and all 52 projects: no hits.
- User 6 had only this one PAT.
- Local files: every `.git/config` plus `.git-credentials`, `.netrc`, `.env`, `gitconfig` and `config.toml` under `C:\Users\labadmin` (os.walk, excluding AppData/node_modules/venvs/OneDrive). Also `grep -rlF` over the memory dir, `~/.claude/tools`, `~/.claude/*.json` and `~/Scripts`. The only hit was the example-monitoring config.
- Git Credential Manager's stored credential for the host is a **different** token, compared in-process.
- Not swept: Vault mounts other than `creds/apps/gitlab` (`secret/`, `kv/`).

**Remote switched + helper wired (repo-local, the pattern from reference-gitlab-push-from-admin-ws-new-projects):**
```
git remote set-url origin https://git.int.example.internal/claude_admin/grafana-prom-setup.git
git config credential.helper ""
git config --add credential.helper "!python3 C:/Users/labadmin/.claude/tools/example-tools/gl_api.py"   # Vault creds/apps/gitlab/devnet api_key (token id 27)
```
Proof: `git ls-remote origin` returned HEAD/main/tags. The project is **Public**, so ls-remote passes without credentials too. The
authentication proof is therefore `GIT_TRACE=1 git push --dry-run origin HEAD:refs/heads/authprobe-1067`: git ran `gl_api.py get`,
receive-pack accepted it (`* [new branch] ... (dry run)`), and git ran `gl_api.py store`, which it does only after a successful auth.
Nothing was pushed (no `authprobe` ref exists on the remote).

**Second repo found by the scan (a different token):** `C:\Users\labadmin\Scripts\tak-jfft-emulator\.git\config` embedded a `root` `glpat-`
token (fp 472198fe5513) that **was already revoked** (`/personal_access_tokens/self` -> 401 "Token was revoked"). It was dead, but the remote
was cleaned the same way (`https://git.int.example.internal/tak-operations/tak-jfft-emulator.git` + gl_api helper). A dry-run push
authenticated through the helper. Now **0** `glpat-` strings remain in either config.

**Revoked:**
- `POST /api/v4/personal_access_tokens/self/revoke` returned **404** on this GitLab, and the token stayed valid.
- Revoked with the admin API instead: `DELETE /api/v4/personal_access_tokens/3` (root automation token from Vault) -> **204**.
- Read-back: id 3 `active=false, revoked=true`. Active PATs for user 6 = **0**.
- **Deviation:** the brief asked for a 401 proof using the old token itself. My stash file of the old value was shredded by the same
  command chain that ran the failed self-revoke, so that last call could not be made with the value. The evidence of revocation is
  GitLab's own record (`revoked=true`). GitLab refuses revoked tokens with 401, as seen for the tak-jfft-emulator token above.

## 2. svc-kafka-exporter SCRAM-SHA-512 rotation (KSEC, Kafka 4.4.0)

Vault path (already existed): **`secret/kafka-sasl/svc-kafka-exporter`** (KV v2, field `password`). Pre-check: Vault v2 fp
194ab14d4d3a == the live `/etc/kafka-exporter/sasl.args` fp, so the starting value was known. The new password is 40 characters,
`[A-Za-z0-9]`, from Python `secrets`.

| UTC | step | result |
|---|---|---|
| 08:17 | control: auth test with the CURRENT password (v2), to prove the test harness | rc 0, 7 topics listed |
| 08:19:26 | Vault write FIRST (`options.cas=2`; all fields kept, `rotated=2026-11-24`, `kafka_version=4.4.0`, reason OP #1067) | v3, read-back fp 8d22460e74a4 == generated |
| 08:19:31 | SCRAM alter on ksec1 (admin client rendered from Vault `secret/kafka-sasl/kafka-admin` into `/run/rot-1067/admin.properties`, root 0600, tmpfs) | `--add-config-file` failed again on 4.4.0 (stderr kept root-only, shredded) -> `--add-config` fallback rc 0, "Completed updating config", describe = `SCRAM-SHA-512=iterations=8192` |
| 08:19:55 | ksec2: `/etc/kafka-exporter/sasl.args` rewritten atomically (mktemp in the same dir, root:root 0600, the same one line `--sasl.password=<value>`), `systemctl restart kafka-exporter` (this unit only) | active/running, NRestarts 0, fp 8d22460e74a4, `ps` shows 0 `sasl.password`, local `kafka_brokers 3`, 68 offset series |
| 08:20 | OLD password (Vault v2), ONE attempt with a throwaway client file | **refused**: `SaslAuthenticationException: Authentication failed ... invalid credentials with SASL mechanism SCRAM-SHA-512` |
| 08:20 | NEW password (Vault v3) | rc 0, 7 topics listed |
| 08:21 | Prometheus .202.80 (queried inside the container) | `up{job="kafka-ksec-exporter"}`=1, `kafka_brokers`=3, `count(kafka_topic_partition_current_offset)`=68, sample age 28 s (scraped after the restart) |

No broker restart and no broker or config change. The only service restarted was `kafka-exporter` on ksec2.

Commands as run (scripts copied to `/tmp` first; secret alone on stdin):
```
scp r1067-ksec1.sh ksec1:/tmp/ ; scp r1067-ksec2.sh ksec2:/tmp/           # ProxyCommand via .202.80
<kafka-admin pw from Vault>  | ssh ksec1 sudo -n bash /tmp/r1067-ksec1.sh admin
<new pw from Vault v3>       | ssh ksec1 sudo -n bash /tmp/r1067-ksec1.sh alter svc-kafka-exporter
<new pw from Vault v3>       | ssh ksec2 sudo -n bash /tmp/r1067-ksec2.sh      # write sasl.args + restart kafka-exporter
<old pw from Vault v2>       | ssh ksec1 sudo -n bash /tmp/r1067-ksec1.sh authtest svc-kafka-exporter   # expect SaslAuthenticationException
<new pw from Vault v3>       | ssh ksec1 sudo -n bash /tmp/r1067-ksec1.sh authtest svc-kafka-exporter
ssh ksec1 sudo -n bash /tmp/r1067-ksec1.sh clean                          # shred /run/rot-1067
```
Gotcha: on Windows, Python's text-mode stdin turns `\n` into `\r\n`. The first render put a trailing CR inside the JAAS line ("JAAS config
entry not terminated by semi-colon"). The control test caught it **before** anything changed. The fix was binary stdin, plus `${PW%$'\r'}` in the scripts.

New-value leak sweep (paths only): **ksec1: none**. **ksec2:** only `/etc/kafka-exporter/sasl.args` and `/run/credentials/kafka-exporter.service/sasl-args` (expected).
The `--add-config` argv window on ksec1 was not captured by Wazuh syscollector or the journal.

## 3. `/etc/default/kafka-exporter.pre-1067-tune` on ksec2

- Before: root:root 0600, 489 bytes, contained the old value (1 match).
- Ran `shred -u`. After: `ls` -> "No such file or directory". `/etc/default/kafka-exporter` (586 B, no credential) is the only file left.

**Other files on ksec2 that still contain the OLD (now dead) value** (`grep -rlsF -f`, over /etc /opt /root /home /var /usr/local /srv /tmp /run):
- `/home/claude_admin/kafka-deploy/cluster.secrets` (claude_admin 0600, 2026-09-06). This is the cluster build's secrets file. Its keys are
  KEYSTORE_PASSWORD, TRUSTSTORE_PASSWORD, SCRAM_ADMIN_PASSWORD and SCRAM_PW_{svc_broker,svc_nifi_kafka,svc_topic_manager,svc_kafka_exporter}.
  **It still holds the CURRENT kafka-admin password** (verified by match count) and presumably the other live values. Out of scope here;
  recommend moving it to Vault-only and shredding it (needs a decision).
- `/var/ossec/queue/syscollector/db/local.db`: the Wazuh agent's process inventory captured the exporter's old command line. The
  Wazuh **manager/indexer therefore also holds the old value**.
- `/var/log/journal/*/system*.journal` (29 files, 2 machine-ids): the old command line and sudo records. Graylog may hold copies if this journal is forwarded.

None of these give access any more (the old password is refused by KSEC), so I did not edit them. Vault `secret/kafka-sasl/svc-kafka-exporter`
**version 2** also keeps the old value as history; destroy v2 if you want it gone (`DELETE secret/destroy/kafka-sasl/svc-kafka-exporter {"versions":[2]}`).

## Cleanup
- ksec1: `/run/rot-1067` shredded, `/tmp/r1067-*` removed.
- ksec2: `/tmp/r1067-*` removed, no `/run/*1067*` left.
- Every Vault LDAP token was revoked after use (revoke-self).
- Local scratch `C:\Users\labadmin\Scripts\owui-ha\scratch\agent-rotate\` was shredded and removed after this report was written.

## Follow-ups for the coordinator
1. `ksec2:/home/claude_admin/kafka-deploy/cluster.secrets` holds the live KSEC admin/broker/service passwords and store passwords. Decide whether to delete it (and check ksec1/ksec3 for the same file).
2. Wazuh syscollector stores process argv. Any secret ever passed on a command line on an agent host is in the Wazuh indexer.
3. Optionally destroy Vault `secret/kafka-sasl/svc-kafka-exporter` v2.
4. `gl_api.py` reads `~/.config/codex-vault/int-EXAMPLE-CA.crt`, which exists on this box, so the helper works here.
