# Sections 40-49: everything configured INSIDE Open WebUI (OP #1074, seat g40, 2026-11-24). Exec'd by gen3.py.
# Source of truth: a read-only dump of the live Postgres config (owui-db .168, psql with default_transaction_read_only=on)
# plus a break-glass admin API export run on owui-a (signin -> GET exports -> signout). Scrubbed exports live in
# C:/Users/labadmin/Scripts/owui-ha/configs/owui-config/ and the tables below are generated FROM those files, so the guide and
# the exports cannot drift apart. Secrets: <secret: vault-path#field> only; fill_secrets.py --check resolved every Vault
# reference on 2026-11-24 and the resolved values hash-equal the live ones.
import json as _json
import os as _os40

_CFG = _os40.path.join(_os40.path.dirname(_os40.path.abspath(globals().get('__file__', 'gen3.py'))), '..', 'configs', 'owui-config')  # exec'd by gen3 (same dir)


def _ld(rel):
    with open(_os40.path.join(_CFG, rel), encoding='utf-8') as f:
        return _json.load(f)


_JAMES = '<OWUI_OIDC_APP_ID>'
_BG = 'c6b3f143-0183-45cb-934f-4ae3814a0bdc'


def _who(grants):
    if not grants:
        return 'admins only (no grant)'
    out = []
    for g in grants:
        pid = g.get('principal_id')
        if pid == '*':
            out.append('all signed-in users')
        elif pid == _JAMES:
            out.append('James only (user grant)')
        else:
            out.append(f"{g.get('principal_type')} {pid[:8]}…")
    return ', '.join(out)


def _sec(v):
    v = v or ''
    if not v:
        return '(none)'
    return esc(v.replace('<secret: ', '').rstrip('>'))


_TS = _ld('connections/tool-servers.json')['TOOL_SERVER_CONNECTIONS']
_TM = _ld('connections/terminal-servers.json')['TERMINAL_SERVER_CONNECTIONS']
_OA = _ld('connections/openai.json')
_OL = _ld('connections/ollama.json')
_MODELS = _ld('models/models.json')['models']
_FLAT = _ld('config-export.scrubbed.json')

# ------------------------------------------------------------------ 39  (OP #1080)
section('s39', '39', 'Fresh install on an empty Postgres (no SQLite): first start and first admin',
        '<b>The default path at a new site.</b> There is no SQLite database anywhere: Open WebUI starts for the first time straight onto the empty Postgres database of the DB VM, '
        'its own migrations create the whole schema, and the env file creates the first admin. Prerequisites: sections 7 (DB VM), 8 and 50-59 (MCP VM), 9 and 10 (app nodes, '
        'Open WebUI <b>not started yet</b>). Then: 39.1-39.4 here, 11.4-11.5 (VIP, tests through the VIP, enable for boot), 41-48 by hand (or the 40.2 import shortcut), '
        '49 to prove, 12.3 (every tool from both containers), 14.0 (publish the names), 15, 16. '
        '<b>Skip 13 entirely</b>: nothing is migrated, no snapshot, no rehearsal marker, no <code>migration.env</code>, no URL rewrite and no vector rebuild '
        '(documents are embedded on upload, 45).')
w('<h3 class="sub">Fresh-site values for the 9.4 lines that say "same value as the old install"</h3>')
p('9.4 was written for a migration, so several env lines copy the old install. On a fresh site there is nothing to copy: set them from this table. '
  'Lab values were read from the live env file on owui-a (2026-11-24, names allow-listed, no secret printed). Most of them only <b>seed</b> the database on this first start '
  '(<code>ENABLE_PERSISTENT_CONFIG</code> default); after it you change them in the Admin Panel (41-45). OAuth lines stay authoritative on every start (42.2).')
table(['Env name', 'Lab value', 'At a new site'], [
    ['<code>ENABLE_SIGNUP</code>', '<code>false</code>', 'false (the env admin bootstrap also forces it off, 39.3)'],
    ['<code>DEFAULT_USER_ROLE</code>', '<code>user</code>', 'user, or pending if an admin must approve each new account'],
    ['<code>ENABLE_OPENAI_API</code>', '<code>false</code>', 'false; the OpenAI-compatible connections are added in 43 and the database value wins'],
    ['<code>ENABLE_LDAP</code>, <code>LDAP_SERVER_LABEL</code>', '<code>true</code>, <code>example AD</code>', 'true, your directory label'],
    ['<code>LDAP_SERVER_HOST</code> / <code>_PORT</code> / <code>LDAP_USE_TLS</code> / <code>LDAP_VALIDATE_CERT</code>', '<code>dc1.int.example.internal</code> / <code>636</code> / <code>true</code> / <code>true</code>', 'your DC (LDAP_HOST in 0), 636, true, true'],
    ['<code>LDAP_APP_DN</code>', '<code>CN=svc-openwebui-ldap,OU=EXAMPLE,DC=int,DC=example,DC=internal</code>', 'your bind account DN (password: <code>LDAP_APP_PASSWORD</code> from the secret manager)'],
    ['<code>LDAP_SEARCH_BASE</code>', '<code>DC=int,DC=example,DC=internal</code>', 'your domain DN'],
    ['<code>LDAP_ATTRIBUTE_FOR_USERNAME</code> / <code>_FOR_MAIL</code>', '<code>sAMAccountName</code> / <code>userPrincipalName</code>', 'same for Active Directory'],
    ['<code>LDAP_SEARCH_FILTERS</code>', '<code>(memberOf:1.2.840.113556.1.4.1941:=CN=OpenWebUI-Users,OU=EXAMPLE,DC=int,DC=example,DC=internal)</code>', 'nested-group filter on your OpenWebUI-Users group'],
    ['<code>ANONYMIZED_TELEMETRY</code> / <code>SCARF_NO_ANALYTICS</code> / <code>DO_NOT_TRACK</code>', '<code>false</code> / <code>true</code> / <code>true</code>', 'same'],
    ['<code>WEBUI_URL</code>', '<code>https://chat.example.com</code>', 'https://PUBLIC_FQDN'],
    ['<code>ENABLE_OAUTH</code>, <code>OAUTH_PROVIDER_NAME</code>', '<code>true</code>, <code>Keycloak</code>', 'true, your IdP label (or false if there is no SSO yet; LDAP and the break-glass admin still work)'],
    ['<code>OPENID_PROVIDER_URL</code>', '<code>https://keycloak.example.com/realms/devnet/.well-known/openid-configuration</code>', 'OIDC_PROVIDER_URL (0)'],
    ['<code>OAUTH_CLIENT_ID</code> / <code>OPENID_REDIRECT_URI</code>', '<code>openwebui-devnet</code> / <code>https://chat.example.com/oauth/oidc/callback</code>', 'your client id / https://PUBLIC_FQDN/oauth/oidc/callback (secret: <code>OAUTH_CLIENT_SECRET</code>)'],
    ['<code>OAUTH_SCOPES</code> / <code>OAUTH_CODE_CHALLENGE_METHOD</code> / <code>OAUTH_TOKEN_ENDPOINT_AUTH_METHOD</code>', '<code>openid email profile</code> / <code>S256</code> / <code>client_secret_basic</code>', 'same'],
    ['<code>OAUTH_EMAIL_CLAIM</code> / <code>OAUTH_MERGE_ACCOUNTS_BY_EMAIL</code>', '<code>upn</code> / <code>false</code>', 'upn for AD-backed IdPs / false'],
    ['<code>ENABLE_OAUTH_SIGNUP</code> / <code>_GROUP_MANAGEMENT</code> / <code>_GROUP_CREATION</code>', '<code>true</code> / <code>false</code> / <code>false</code>', 'same'],
])
step('39.1', 'Pre-flight for a fresh install: empty Postgres, no SQLite, admin bootstrap values present',
     'The database must be empty (only then do the migrations build the schema and the env admin get created) and the env must point at Postgres: if <code>DATABASE_URL</code> were missing, '
     'Open WebUI would silently create a SQLite file in its data directory instead. Never <code>cat</code> the env file: the greps below print names and prefixes only. Then run the normal 11.1 pre-flight.',
     [('1. DB VM: empty database, vector extension present (7.4 initdb created role, database and extension)', r"""
sudo docker exec -u postgres owui-postgres psql -X -At -d openwebui -c "select count(*) from pg_tables where schemaname='public'"      # 0
sudo docker exec -u postgres owui-postgres psql -X -At -d openwebui -c "select extversion from pg_extension where extname='vector'"   # 0.8.6
sudo docker exec -u postgres owui-postgres psql -X -At -d postgres -c "select rolsuper from pg_roles where rolname='openwebui'"        # f
"""), ('2. A and B: Postgres, pgvector, migration flag, admin bootstrap (names only)', r"""
sudo grep -oE '^DATABASE_URL=postgresql://' /etc/open-webui/open-webui.env              # must print the prefix: no SQLite
sudo grep -E '^(VECTOR_DB|ENABLE_SIGNUP|DEFAULT_USER_ROLE)=' /etc/open-webui/open-webui.env
sudo grep -cE '^WEBUI_ADMIN_(EMAIL|PASSWORD|NAME)=.+' /etc/open-webui/open-webui.env     # 3 (39.3)
sudo grep -E '^ENABLE_DB_MIGRATIONS=' /etc/open-webui/node.env                          # true on A, false on B
sudo test -e /etc/open-webui/rehearsal-only && echo "REMOVE: migration-only marker" || echo "no migration marker"
"""), ('3. A and B: the 11.1 pre-flight (NFS, rendered compose, DB ports, unit not yet started)', r"""
findmnt -n -o SOURCE,FSTYPE,OPTIONS /srv/owui-uploads
sudo docker compose -f /etc/open-webui/compose/compose.yaml config | grep -E 'ENABLE_DB_MIGRATIONS|PGVECTOR_CREATE_EXTENSION|VECTOR_DB|STORAGE_PROVIDER|WEBSOCKET_MANAGER'
for p in 5432 6379 2049; do timeout 4 bash -c "</dev/tcp/10.1.0.168/$p" && echo "$p OPEN"; done
systemctl is-enabled open-webui; systemctl is-active open-webui
""")],
     check='0 public tables; <code>vector</code> 0.8.6; <code>openwebui</code> not a superuser; <code>DATABASE_URL=postgresql://</code> on both nodes; <code>VECTOR_DB=pgvector</code>; 3 admin lines; migrations true on A and false on B; no migration marker; then the 11.1 results (NFS v4.2 hard, ports OPEN, <code>disabled</code> / <code>inactive</code>). Lab: the same state was measured before the 13.7 bootstrap (13.2, 11.1).',
     nv=True,
     note='The DB VM checks are the ones the lab ran in 13.2 before its own first start on the empty database; the env greps are new for the fresh path. If the database is <b>not</b> empty (a failed earlier try), stop both nodes and recreate it: on the DB VM <code>DROP DATABASE openwebui; CREATE DATABASE openwebui OWNER openwebui;</code> then <code>CREATE EXTENSION vector;</code> in it (the commands of 16.4 step 1).')
step('39.2', 'First start of A on the empty database (migrations create the schema), wait for /ready',
     'Only A runs migrations (<code>ENABLE_DB_MIGRATIONS=true</code>); B stays stopped. On this first start A creates every table, stamps <code>alembic_version</code>, creates the env admin, '
     'and downloads the embedding model into its local cache (pre-seed with 9.6 to skip that). Do not enable for boot yet (11.5 does that).',
     [('on APP A (B stays stopped)', r"""
sudo systemctl start open-webui
t0=$(date +%s); until curl -fsS -o /dev/null http://127.0.0.1:8080/ready; do sleep 3; done; echo "READY after $(( $(date +%s)-t0 )) s"
sudo journalctl -u open-webui --no-pager | grep -E 'Creating admin account from environment|Admin account created|Traceback|alembic' | tail -20
"""), ('then on the DB VM', r"""
PSQL='sudo docker exec -u postgres owui-postgres psql -X -At -d openwebui -c'
$PSQL "select version_num from alembic_version"                                   # one row: the head of the pinned version
$PSQL "select count(*) from pg_tables where schemaname='public'"
$PSQL "select role, count(*) from \"user\" group by role"                          # admin|1
""")],
     check='Lab evidence from the identical first start on the empty database (13.7, same pinned v0.13.4 image and env): ready in <b>36-45 s</b> (partly the embedding-model download), '
           '<code>alembic_version</code> <code>9f6c2a8d1b43</code> (the v0.13.4 head), 54 public tables, exactly one admin created from the env, no traceback. '
           'The log lines <code>Creating admin account from environment variables: …</code> / <code>Admin account created successfully</code> are the v0.13.4 source strings (<code>utils/auth.py</code>).',
     nv=False,
     note='The lab polled <code>/health</code> in 13.7 and <code>/ready</code> in 11.2; use <code>/ready</code> (it also waits for the database). A normal stop exits 130; the unit tolerates it (9.7).')
step('39.3', 'First admin account: from the env (recommended) or the first sign-up',
     'Checked in the v0.13.4 source on owui-a (read-only, 2026-11-24): <code>main.py</code> calls <code>create_admin_user(WEBUI_ADMIN_EMAIL, WEBUI_ADMIN_PASSWORD, WEBUI_ADMIN_NAME)</code> at start-up; '
     '<code>utils/auth.py</code> creates the account with role <b>admin</b> only when the user table is empty, and then sets <code>ui.enable_signup=false</code>. '
     'Without those env values, <code>routers/auths.py</code> makes <b>the first account created by any route</b> (sign-up form, first LDAP sign-in, first OIDC sign-in) the admin. '
     'So: <b>use the env values</b> (they are the break-glass admin of 42.3; lab Vault <code>creds/apps/openwebui/devnet</code> #admin_email #admin_password; 9.4 names the template path '
     '<code>creds/apps/openwebui/app</code>). If you must use the first sign-up instead, reach the site only from your own workstation (A\'s IP pinned with <code>curl --resolve</code> or a hosts entry, '
     'no DNS yet, 14.0 not done) and sign up before anyone else can.',
     [('1. sign in as the env admin and read the role (40.1 helper on A; password piped from the secret manager, never typed)', r"""
<print the Vault field admin_password> | ssh claude_admin@10.1.0.166 'python3 -I /tmp/owui_admin_api.py signin'      # -> role admin
ssh -n claude_admin@10.1.0.166 'python3 -I /tmp/owui_admin_api.py signout'
"""), ('2. sign-up is closed (DB VM)', r"""
sudo docker exec -u postgres owui-postgres psql -X -At -d openwebui -c "select value from config where key='ui.enable_signup'"    # false
""")],
     check='Sign-in prints role <code>admin</code>; the sign-up form is gone from the login page; <code>ui.enable_signup</code> = <code>false</code>. Not yet run on a fresh install in the lab: the lab admin came from the same env on the empty database in 13.7 and was then replaced by the migrated users; the sign-in itself is proven in 42.3.',
     nv=True,
     note='The env values act only while the user table is empty, so leaving them in the env file is harmless; removing <code>WEBUI_ADMIN_PASSWORD</code> afterwards keeps one fewer secret on disk (the file is 0600 root either way). '
          'Keep <b>Login Form</b> on (41.2) or the break-glass admin cannot sign in.')
step('39.4', 'Then start B', 'B does not migrate (<code>ENABLE_DB_MIGRATIONS=false</code>); start it only once A is ready. Same commands as 11.3.',
     [('on APP B', r"""
sudo systemctl start open-webui
t0=$(date +%s); until curl -fsS -o /dev/null http://127.0.0.1:8080/ready; do sleep 2; done; echo "READY after $(( $(date +%s)-t0 )) s"
sudo journalctl -u open-webui --no-pager | grep -iE 'IntegrityError|UniqueViolation|alembic' || echo "no migration errors"
""")],
     check='<code>/ready</code> 200 on B; <code>no migration errors</code>; still exactly one admin row. Lab (11.3): B ready in 32-54 s, no migration errors.',
     nv=False)
w('<h3 class="sub">39.5 Next on the fresh path</h3>')
p('<b>11.4 and 11.5</b> (VIP on A, both haproxy backends UP, test through the VIP with <code>--resolve</code>, then enable for boot) &rarr; <b>41</b> (sign in as the env admin, General settings) '
  'through <b>48</b> by hand, or the <b>40.2</b> import shortcut plus 44, 47 and 48 &rarr; <b>49</b> (prove the configuration) &rarr; <b>12.3</b> (every tool from inside both containers) '
  '&rarr; <b>14.0</b> (publish the names on the VIP; the rest of 14 is migration-only) &rarr; <b>15</b> tests and drills &rarr; <b>16</b> backups. Sections 13 and 14.1-14.8 are not used.')
end()

# ------------------------------------------------------------------ 40
section('s40', '40', 'Pick the path: fresh install on empty Postgres (default) or migrate an existing SQLite install',
        '<b>Default at a new site (OP #1080): fresh install.</b> Open WebUI starts straight onto the empty Postgres database (section 39: first start, first admin), '
        'then 41-48 set every setting by hand (or the 40.2 import shortcut) and 49 proves it. No SQLite is ever involved. '
        '<b>Only if you have an existing SQLite install:</b> sections 13-14 move it, data and settings together, and 49 is the check. Read this first and pick one path.')
table(['Situation', 'Use', 'Why'], [
    ['An old install exists, same Open WebUI version, and users want their chats, files, notes and history', '<b>Migrate</b> (13-14), then 49 as the check', 'The migration copies every table, so all of 41-48 arrives with it. Nothing in 41-48 needs typing.'],
    ['<b>New site, customer or lab with no old install (the default)</b>', '<b>Fresh install</b>: 39, then 41-48 by hand (or the import shortcut 40.2), then 49; go-live is 14.0 only', 'There is no database to copy; 39 creates the schema and the first admin, 41-48 is the full list of what to set.'],
    ['Old database is a different version, damaged, or you want a clean start without old chats', '<b>Rebuild</b>: fresh install (sections 7-12 and 39) + 40.2 import + 47 functions/tools', 'Carries settings, not data. Old chats stay in the old install (or a backup).'],
    ['Disaster recovery of THIS pair with a good database backup', '<b>Restore</b> (section 16), not this section', 'The Postgres dump already holds every setting below.'],
    ['Auditing what is configured, or proving a rebuilt site matches', '49 only', 'Export and diff against <code>configs/owui-config/</code>.'],
])
p('<b>What lives where.</b> Open WebUI keeps almost all settings in the <code>config</code> table of its database (409 rows in the lab) and the rest in the '
  '<code>model</code>, <code>access_grant</code>, <code>function</code>, <code>tool</code>, <code>group</code>, <code>knowledge</code> and <code>user</code> tables. '
  'With <code>ENABLE_PERSISTENT_CONFIG</code> at its default, an env value only seeds the database on the very first start; after that the database wins '
  '(lab example: the env file says <code>ENABLE_OPENAI_API=false</code> while the database says <code>openai.enable=true</code>, and frontier models work). '
  'The exception is OAuth/OIDC: <code>ENABLE_OAUTH_PERSISTENT_CONFIG=false</code> makes the env file authoritative on every start (42.2). '
  'The migration carries the database; it does <b>not</b> carry the env file (section 9.4), host files (CA bundles, the jar samples, the ops socket: 9.1-9.3, 9.9), '
  'vectors (rebuilt in 13) or allowlists on remote services (12.3).')
p('<b>Lab inventory, 2026-11-24</b> (read-only, Postgres on owui-db): 3 users, 1 group, 409 config rows, 300 model rows, 298 access grants, '
  '2 functions, 2 tools, 1 knowledge base (1 file), 0 prompts, 0 skills, 0 custom (workspace) models, 19 tool server connections, 2 terminal connections, '
  '4 Ollama and 8 OpenAI-compatible connections. Exports: <code>C:/Users/labadmin/Scripts/owui-ha/configs/owui-config/</code> '
  '(<code>config-export.scrubbed.json</code>, <code>connections/</code>, <code>settings/</code>, <code>models/</code>, <code>functions/</code>, <code>tools/</code>, '
  '<code>workspace/</code>, <code>fill_secrets.py</code>, <code>owui_admin_api.py</code>).')
step('40.1', 'SHORTCUT - export the whole configuration from a running install',
     'One file with every <code>config</code> row is the fastest way to copy settings to a new install, and the reference that 49 diffs against. '
     '<b>The raw export holds every API key and bind password in clear text</b>: it goes to a 0700 directory on the node, never to a workstation, ticket or repository.',
     [('UI', r"""
Admin Panel > Settings > Database > Config > Export Config        (downloads a JSON file to the browser: treat it as a secret)
Admin Panel > Functions > (each) ... > Export   |   Workspace > Tools > Export   |   Workspace > Models > Export
"""), ('API, on app node A (helper: configs/owui-config/owui_admin_api.py, copied to /tmp; password alone on stdin)', r"""
# workstation: break-glass password from Vault creds/apps/openwebui/devnet#admin_password, piped, never typed
<print the Vault field> | ssh claude_admin@10.1.0.166 'python3 -I /tmp/owui_admin_api.py signin'
ssh -n claude_admin@10.1.0.166 'python3 -I /tmp/owui_admin_api.py export ~/owui-export'   # 0700 dir, 0600 files
#   GET /api/v1/configs/export  /api/v1/functions/export  /api/v1/tools/export  /api/v1/models/export
#   GET /api/v1/skills/export   /api/v1/groups/           /api/v1/knowledge/    /api/v1/users/default/permissions
# ... use it (40.2 / 49), then:
ssh -n claude_admin@10.1.0.166 'rm -rf ~/owui-export; python3 -I /tmp/owui_admin_api.py signout; rm -f /tmp/owui_admin_api.py'
""")],
     check='Lab 2026-11-24 on owui-a: <code>signed in as openwebui-admin@int.example.internal role admin</code>, token file mode <code>600</code>; '
           'export counts config <b>462</b> keys (409 stored rows plus vendor defaults), tool servers 19, terminals 2, OpenAI URLs 8, functions 2 '
           '(<code>cortex_frontier_guardrail</code>, <code>cortex_tool_rules</code>, both filter, active, global), tools 2, models export <b>0</b> '
           '(it lists only workspace models, and this install has none: per-model settings come from <code>models/models.json</code> instead), '
           'skills 0, groups 1, knowledge 1; then <code>signed out, token file removed</code> and the export directory deleted.',
     nv=False,
     note='<b>Gotcha:</b> the first sign-in returned <b>400</b> because a Windows pipe appends CR LF and the password arrived with a trailing CR; the helper now strips '
          '<code>\\r\\n</code>. A wrong password also returns 400; Open WebUI local accounts are not AD accounts, so this does not count against the STIG AD lockout, '
          'but do not retry in a loop. The scrubbed copy in the repo was made from the database dump, with secrets replaced by '
          '<code>&lt;secret: vault-path#field&gt;</code> (<code>models.base_models_cache</code> left out: it is a cache).')
step('40.2', 'SHORTCUT - import the configuration into a new install',
     'Puts every setting of 41-46 in place in one call. The import is a raw key/value upsert into the <code>config</code> table with <b>no validation</b> '
     '(<code>routers/configs.py</code> <code>import_config</code> -> <code>Config.upsert</code>), so fill and prune the file first.',
     [('1. fill the secrets from Vault into tmpfs (prints only what is still manual)', r"""
export VAULT_ADDR=https://vault.int.example.internal:8200 VAULT_TOKEN=<your token>      # VAULT_CACERT=<int-EXAMPLE-CA file> if needed
python3 fill_secrets.py --check config-export.scrubbed.json          # every line OK or MANUAL, none MISSING
python3 fill_secrets.py config-export.scrubbed.json /dev/shm/owui-config.json     # 0600
"""), ('2. prune site-specific keys, then type the MANUAL ones', r"""
# change for another site: webui.url, ldap.server.* (host, DNs, filter), ollama.base_urls, tool_server.connections[*].url,
#   terminal_server.connections[*].url, any user ids inside access_grants (they are this install's user ids)
# MANUAL in the lab: openai.api_keys[7] (Ollama Cloud), both terminal_server keys, Higgsfield OAuth client (re-register, 46.3)
"""), ('3. import (UI or API), then restart A then B', r"""
UI : Admin Panel > Settings > Database > Config > Import Config  -> choose /dev/shm/owui-config.json (copy it to the browser host securely)
API: python3 - <<'EOF' > /dev/shm/import.json
import json; print(json.dumps({"config": json.load(open("/dev/shm/owui-config.json"))}))
EOF
     python3 -I /tmp/owui_admin_api.py post /api/v1/configs/import /dev/shm/import.json > /dev/null
shred -u /dev/shm/owui-config.json /dev/shm/import.json
sudo systemctl restart open-webui      # on A; wait for /ready; then on B
""")],
     check='GET <code>/api/v1/configs/export</code> on the new install equals the filled file for every imported key (49.1). Admin Panel > Settings > Connections lists 4 Ollama and 8 OpenAI connections; Integrations lists 19 tool servers.',
     note='Keys that change MFA policy are refused unless the caller is a human session (a break-glass signin token is one). An import does not create models, grants, functions, tools, groups, '
          'knowledge or users: do 44, 47 and 48 after it. Never commit or attach the filled file.')
step('40.3', 'SHORTCUT - import functions and tools from JSON',
     'The function and tool source code is not in the <code>config</code> table; it has its own import.',
     [('UI', r"""
Admin Panel > Functions > Import  -> configs/owui-config/functions/functions-export.json   (then switch each one On and Global, 47.1)
Workspace > Tools > Import        -> configs/owui-config/tools/tools-export.json
"""), ('API (one call per item; the .py files are the same source)', r"""
POST /api/v1/functions/create  {"id":"cortex_tool_rules","name":"CORTEX Tool Rules","content":"<file text>","meta":{...from functions-export.json}}
POST /api/v1/tools/create      {"id":"systems_admin_ssh","name":"Systems Admin (SSH)","content":"<file text>","meta":{...},"access_grants":[...]}
""")],
     check='Admin Panel > Functions shows both filters On + Global; Workspace > Tools shows both tools; valves match 47.1.')
end()

# ------------------------------------------------------------------ 41
section('s41', '41', 'Open WebUI: admin session, General settings, default permissions, users and roles')
step('41.1', 'Admin API session (used by every API line in 41-49)',
     'Every Admin UI setting has an admin API call. The break-glass local admin signs in; its token lives only in a 0600 file on the node and is revoked at the end. '
     'Run against the node itself (<code>http://127.0.0.1:8080</code>), not the VIP, so haproxy stickiness does not matter.',
     [('configs/owui-config/owui_admin_api.py  ->  /tmp on node A (no secrets in the file)', r"""
python3 -I /tmp/owui_admin_api.py signin            # password alone on stdin (Vault creds/apps/openwebui/devnet#admin_password)
python3 -I /tmp/owui_admin_api.py get  /api/v1/auths/admin/config
python3 -I /tmp/owui_admin_api.py post /api/v1/auths/admin/config /dev/shm/body.json    # body files with secrets: 0600 on /dev/shm
python3 -I /tmp/owui_admin_api.py signout           # POST /api/v1/auths/signout: revokes the session, deletes ~/.owui-admin-token
"""), ('The general API pattern for any settings page', r"""
GET the page's config endpoint -> edit the JSON -> POST it back to the matching update endpoint (tables in 41-46 name each endpoint).
For a single key with no dedicated form: POST /api/v1/configs/import {"config": {"<key>": <value>}}   (raw upsert, 40.2 caveats)
""")],
     check='See 40.1 (run 2026-11-24): signin, exports, signout, token file gone.', nv=False)
step('41.2', 'Admin Panel > Settings > General and Authentication > User Access',
     'Who may sign up, what role a new account gets, the public URL used in links and OAuth callbacks, and session lifetimes.',
     [('values (lab)', r"""
Default User Role ........................ user                     (ui.default_user_role)
New Sign Ups ............................. off                      (ui.enable_signup)       # accounts only via LDAP / OIDC + group gate
Login Form ............................... on                       (ui.enable_login_form)   # needed for break-glass and LDAP
Password change form ..................... on                       (ui.enable_password_change_form)
Admin Details (show admin contact) ....... on                       (auth.admin.show)
WebUI URL ................................ https://chat.example.com   (webui.url)
JWT Expiration ........................... 8h                       (auth.jwt_expiry)
Session expiry ........................... 90d                      (auth.session_expiry)
API Keys ................................. off                      (auth.enable_api_keys)
MFA ...................................... off                      (auth.mfa.enable)
Community Sharing ........................ on                       (ui.enable_community_sharing)
Message Rating ........................... on                       (ui.enable_message_rating)
User status .............................. on                       (users.enable_status)
Channels off; Notes, Folders, Calendar, Automations, Notifications, Memories on   (channels.enable, notes.enable, ... memories.enable)
Default group ............................ none                     (ui.default_group_id "")
"""), ('API', r"""
GET  /api/v1/auths/admin/config            -> edit ENABLE_SIGNUP, DEFAULT_USER_ROLE, WEBUI_URL, JWT_EXPIRES_IN, ENABLE_API_KEYS, SHOW_ADMIN_DETAILS, ...
POST /api/v1/auths/admin/config            (fields left out of the body keep their value for MFA/login-form/channels/etc.)
""")],
     check='Values above are the live <code>config</code> rows (<code>configs/owui-config/settings/admin-general.json</code>). A browser with no account sees no Sign up link.',
     nv=False,
     note='The same names exist in the env file (ENABLE_SIGNUP, DEFAULT_USER_ROLE, WEBUI_URL, 9.4) but only seed the first start; change them here.')
step('41.3', 'Admin Panel > Settings > Interface and Models: tasks, default model, chat features',
     'Background tasks (titles, tags, follow-ups, query generation) run on a small local model so they never cost frontier tokens.',
     [('values (lab)', r"""
Task model (local and external) .......... gemma4:e4b               (task.model.default / task.model.external)
Title, Tags, Follow-up generation ........ on; Retrieval and Web-search query generation on; Autocomplete off; voice prompt on
Prompt templates ......................... vendor defaults (all template keys empty)
Default model for new chats .............. nemotron-3.5-lightning:30b (ui.default_models)
Prompt suggestions / banners ............. none
Default interface settings ............... {"params": {"tool_approval_mode": "ask"}}   (ui.default_interface_settings)
Tool search .............................. on, engine bm25, defer built-in tools on, defer threshold 400,
                                           always loaded: graylog*_aggregate_messages, graylog*_search_messages, graylog*_list_streams,
                                           graylog*_list_fields, openproject_create_work_package, openproject_search_projects, openproject_list_types
Tool permissions ......................... on (auto-decision off; decision model gpt-6-luna at api.openai.com, threshold 0.5, unused while off)
Context compaction ....................... on, threshold 80000 tokens, cap 80000, keep 40 %
Memories ................................. on, system context on, 2000 chars per user, review every 10 turns
Sub-agents ............................... on, background on, max async 20, concurrent 20, iterations 30, output 30000
"""), ('API', r"""
POST /api/v1/configs/models       {"DEFAULT_MODELS":"nemotron-3.5-lightning:30b","DEFAULT_PINNED_MODELS":null,"MODEL_ORDER_LIST":[], "DEFAULT_MODEL_METADATA":{...44.4}, "DEFAULT_MODEL_PARAMS":{}}
POST /api/v1/configs/subagents    (GET it first, edit, post back)
POST /api/v1/configs/import       {"config": {"task.model.default":"gemma4:e4b", "task.model.external":"gemma4:e4b", "chat.tool_search.enable":true, ...}}
                                  (the exact keys and values: configs/owui-config/settings/admin-general.json)
""")],
     check='Live values in <code>settings/admin-general.json</code>; a new chat opens on nemotron-3.5-lightning:30b.', nv=False)
step('41.4', 'Default user permissions (Admin Panel > Users > Groups > Default permissions)',
     'What an ordinary signed-in user may do. Lab: no workspace creation or sharing, full chat controls, web search, images, code interpreter, memories, notes, folders, calendar; no API keys, no direct tool servers, no automations, no webhooks.',
     [('API (body = configs/owui-config/settings/user-permissions.json, the user.permissions value)', r"""
GET  /api/v1/users/default/permissions
POST /api/v1/users/default/permissions    {"workspace":{...all false},"sharing":{...all false},"access_grants":{"allow_users":true,"allow_groups":true},
                                           "chat":{...all true except temporary_enforced false},"features":{"api_keys":false,"notes":true,"folders":true,
                                           "channels":true,"direct_tool_servers":false,"web_search":true,"image_generation":true,"code_interpreter":true,
                                           "memories":true,"automations":false,"calendar":true,"webhooks":false},"settings":{"interface":true}}
""")],
     check='GET returns the 6 top-level keys <code>workspace, sharing, access_grants, chat, features, settings</code> (lab export 2026-11-24) with the values in the file.', nv=False)
step('41.5', 'Users and roles',
     'Accounts appear on first sign-in (LDAP or OIDC); only the break-glass admin is created from the env file. Roles: <code>admin</code>, <code>user</code>, <code>pending</code>.',
     [('lab accounts', r"""
openwebui-admin@int.example.internal   Open WebUI Admin   admin   local password   created by WEBUI_ADMIN_* on the first start (42.3)
labadmin@int.example.internal      Lab Admin       admin   OIDC (Keycloak) + LDAP; admin via OAUTH_ADMIN_ROLES=OpenWebUI-Admins (42.2)
lira-eval@int.example.internal         LIRA Eval          user    local password, Vault creds/apps/openwebui/lira-eval (LIRA evaluation account)
"""), ('how', r"""
Add a local user   : Admin Panel > Users > + > name, email, password, role     | API POST /api/v1/auths/add {"name","email","password","role"}
Change a role      : Admin Panel > Users > (user) > edit > Role                 | API POST /api/v1/users/<id>/update {"role":"admin","name":...,"email":...}
Directory users    : add them to AD group OpenWebUI-Users (sign-in gate, LDAP filter and Keycloak client gate); admins also to OpenWebUI-Admins (OIDC role claim)
""")],
     check='Admin Panel > Users lists 3 accounts with the roles above (lab, 2026-11-24).', nv=False,
     note='With <code>ENABLE_OAUTH_ROLE_MANAGEMENT=true</code> the OIDC <code>groups</code> claim sets the role at every OIDC sign-in, so a role changed by hand for an OIDC user is overwritten next login: change the AD group instead.')
end()

# ------------------------------------------------------------------ 42
section('s42', '42', 'Open WebUI: authentication (LDAP, OIDC, break-glass)')
step('42.1', 'LDAP against AD over LDAPS (Admin Panel > Settings > Authentication > LDAP)',
     'Lets AD users sign in with their AD password, gated by nested membership of <code>OpenWebUI-Users</code>. Email = UPN, because most AD accounts have no <code>mail</code> and Open WebUI refuses an LDAP user without one.',
     [('form values (lab)', r"""
LDAP ..................... on                                                         (ldap.enable)
Label .................... example AD
Host / Port .............. dc1.int.example.internal / 636
TLS / Validate cert ...... on / on;  Certificate Path /etc/open-webui/int-EXAMPLE-CA.crt (bind-mounted, 9.3);  Ciphers ALL
Application DN ........... CN=svc-openwebui-ldap,OU=EXAMPLE,DC=int,DC=example,DC=internal
Application DN Password .. <secret: creds/infra-accounts/ad/svc-openwebui-ldap#password>
Search Base .............. DC=int,DC=example,DC=internal
Attribute for Username ... sAMAccountName
Attribute for Mail ....... userPrincipalName
Search Filters ........... (memberOf:1.2.840.113556.1.4.1941:=CN=OpenWebUI-Users,OU=EXAMPLE,DC=int,DC=example,DC=internal)
Group mapping / auto-create groups: off / off;  Group attribute memberOf
"""), ('API (body file 0600 on /dev/shm; the password goes into the file from Vault, never on a command line)', r"""
POST /api/v1/auths/admin/config/ldap/server
  {"label":"example AD","host":"dc1.int.example.internal","port":636,"attribute_for_mail":"userPrincipalName",
   "attribute_for_username":"sAMAccountName","app_dn":"CN=svc-openwebui-ldap,OU=EXAMPLE,DC=int,DC=example,DC=internal",
   "app_dn_password":"<secret: creds/infra-accounts/ad/svc-openwebui-ldap#password>","search_base":"DC=int,DC=example,DC=internal",
   "search_filters":"(memberOf:1.2.840.113556.1.4.1941:=CN=OpenWebUI-Users,OU=EXAMPLE,DC=int,DC=example,DC=internal)",
   "use_tls":true,"certificate_path":"/etc/open-webui/int-EXAMPLE-CA.crt","validate_cert":true,"ciphers":"ALL",
   "enable_group_management":false,"enable_group_creation":false,"attribute_for_groups":"memberOf"}
POST /api/v1/auths/admin/config/ldap      {"enable_ldap": true}
""")],
     check='Live rows match (<code>settings/auth-ldap.json</code>); the stored bind password hash-equals Vault <code>creds/infra-accounts/ad/svc-openwebui-ldap#password</code>. LDAPS from both nodes: <code>Verify return code: 0</code> (12.2). A real LDAP member login: 15.2b.',
     nv=False,
     note='Every wrong LDAP password counts toward the AD lockout (STIG: 3 tries). Test with one known-good account only.')
step('42.2', 'OIDC via Keycloak (env-authoritative; the Admin UI form is not the source)',
     'SSO button "Continue with Keycloak". <code>ENABLE_OAUTH_PERSISTENT_CONFIG=false</code> means these come from <code>/etc/open-webui/open-webui.env</code> (9.4) on every start, identical on A and B; anything typed in Admin Panel > Settings > Authentication > OAuth / OIDC is lost at the next restart.',
     [('live values (owui-a, 2026-11-24; secret by Vault path only)', r"""
ENABLE_OAUTH=true                    ENABLE_OAUTH_PERSISTENT_CONFIG=false        OAUTH_PROVIDER_NAME=Keycloak
OPENID_PROVIDER_URL=https://keycloak.example.com/realms/devnet/.well-known/openid-configuration
OAUTH_CLIENT_ID=openwebui-devnet     OAUTH_CLIENT_SECRET=<secret: creds/apps/keycloak/clients/openwebui-devnet#client_secret>
OPENID_REDIRECT_URI=https://chat.example.com/oauth/oidc/callback
OAUTH_SCOPES=openid email profile    OAUTH_CODE_CHALLENGE_METHOD=S256            OAUTH_TOKEN_ENDPOINT_AUTH_METHOD=client_secret_basic
OAUTH_EMAIL_CLAIM=upn                OAUTH_MERGE_ACCOUNTS_BY_EMAIL=false         ENABLE_OAUTH_SIGNUP=true
ENABLE_OAUTH_GROUP_MANAGEMENT=false  ENABLE_OAUTH_GROUP_CREATION=false
OAUTH_UPDATE_EMAIL_ON_LOGIN=false    OAUTH_UPDATE_NAME_ON_LOGIN=false            OAUTH_UPDATE_PICTURE_ON_LOGIN=false
OAUTH_AUTO_REDIRECT=false            ENABLE_OAUTH_ID_TOKEN_COOKIE=false
ENABLE_OAUTH_ROLE_MANAGEMENT=true    OAUTH_ROLES_CLAIM=groups
OAUTH_ADMIN_ROLES=OpenWebUI-Admins   OAUTH_ALLOWED_ROLES=OpenWebUI-Users,OpenWebUI-Admins
SSL_CERT_FILE=/etc/open-webui/oidc-ca-bundle.crt      # public roots + int-EXAMPLE-CA (9.3)
"""), ('Keycloak side (realm devnet; source repo labadmin/keycloak-devnet, OP #252)', r"""
client openwebui-devnet: confidential, standard flow, exact redirect https://chat.example.com/oauth/oidc/callback, PKCE S256 required,
per-client browser flow gate = AD group OpenWebUI-Users; the token's "groups" claim must carry OpenWebUI-Users / OpenWebUI-Admins (OAUTH_ROLES_CLAIM)
existing accounts are linked by user.oauth {"oidc":{"sub":...}} (James linked by hand in OP #252); OAUTH_MERGE_ACCOUNTS_BY_EMAIL=false
""")],
     check='<code>curl -s -o /dev/null -w \'%{redirect_url}\\n\' https://chat.example.com/oauth/oidc/login</code> points at keycloak …/realms/devnet with <code>code_challenge_method=S256</code>; James signs in on both names (15.2). Values above read from the live env file (names allow-listed, secret not read).',
     nv=False)
step('42.3', 'Break-glass local admin',
     'A way in when Keycloak and AD are both down. Created once from <code>WEBUI_ADMIN_EMAIL / WEBUI_ADMIN_PASSWORD / WEBUI_ADMIN_NAME</code> in the env file when the user table is empty (first start only).',
     [r"""
account  openwebui-admin@int.example.internal  (id c6b3f143-0183-45cb-934f-4ae3814a0bdc in the lab)
secret   <secret: creds/apps/openwebui/devnet#admin_password>   (email in #admin_email)
keep     Login Form = on (41.2), or the password form disappears and break-glass cannot sign in
rotate   Admin Panel > Users > Open WebUI Admin > edit > password, then update Vault the same minute
test     POST /api/v1/auths/signin with the JSON on stdin (40.1 helper): role admin; then signout
"""],
     check='Lab 2026-11-24: signin returned role admin; signout revoked the session (40.1).', nv=False)
end()

# ------------------------------------------------------------------ 43
section('s43', '43', 'Open WebUI: model connections (Ollama and OpenAI-compatible)')
_olrows = []
for i, u in enumerate(_OL['OLLAMA_BASE_URLS']):
    c = _OL['OLLAMA_API_CONFIGS'].get(str(i), {})
    _olrows.append([str(i), f'<code>{esc(u)}</code>', 'on' if c.get('enable') else 'off',
                    'none (all models)' if not c.get('model_ids') else str(len(c['model_ids'])), esc(c.get('connection_type', '(default)'))])
step('43.1', 'Ollama connections (Admin Panel > Settings > Connections > Ollama API)',
     'Four Ollama servers. <b>Order is load-bearing</b>: per-connection settings are stored by position ("0".."3"). No allowlists: hide models with per-model controls (44), not here. Open WebUI merges models with the same name across connections and picks the backend itself, so keep a host suffix on per-host copies (lab: <code>…-luna</code>).',
     [('API (body = configs/owui-config/connections/ollama.json without "_note"; no secrets)', r"""
POST /ollama/config/update   {"ENABLE_OLLAMA_API": true,
  "OLLAMA_BASE_URLS": ["https://owui-sidecars.int.example.internal:8443/ollama","http://10.1.2.220:11434","http://10.1.2.221:11434","http://10.1.2.20:11434"],
  "OLLAMA_API_CONFIGS": {"0":{"enable":true,"model_ids":[]},"1":{"enable":true,"model_ids":[]},"2":{"enable":true,"model_ids":[]},
                         "3":{"enable":true,"tags":[],"prefix_id":"","model_ids":[],"connection_type":"local"}}}
""")],
     check='Admin Panel > Settings > Connections shows the 4 URLs in this order with green verify on 0-2; index 3 (Luna, .50.20) times out while Luna sleeps (wake only by magic packet; not a fault). Reachability from both nodes: 12.2.',
     nv=False)
table(['#', 'URL', 'Enabled', 'Allowlist', 'Type'], _olrows)
_oarows = []
_vault_by_idx = {}
for i, u in enumerate(_OA['OPENAI_API_BASE_URLS']):
    c = _OA['OPENAI_API_CONFIGS'].get(str(i), {})
    k = _OA['OPENAI_API_KEYS'][i] if i < len(_OA['OPENAI_API_KEYS']) else ''
    tags = ', '.join(t.get('name', '') for t in c.get('tags', []))
    _oarows.append([str(i), f'<code>{esc(u)}</code>', esc(c.get('prefix_id') or '(none)'), esc(tags), 'on' if c.get('enable') else '<b>off</b>',
                    str(len(c.get('model_ids') or [])) + ' ids' if c.get('model_ids') else 'none (all)', _sec(k)])
step('43.2', 'OpenAI-compatible (frontier) connections (Admin Panel > Settings > Connections > OpenAI API)',
     'Eight entries. Each has a <b>prefix</b> (model ids become <code>&lt;prefix&gt;.&lt;model&gt;</code>, which the CORTEX Frontier Guardrail keys on, 47.1), tags, and an explicit model allowlist so only reviewed models appear. Order is load-bearing as in 43.1.',
     [('UI per entry', r"""
+ (Add Connection) > URL, Key (Bearer), Prefix ID, Tags, Model IDs (allowlist: type each id, or leave empty for all), Enable
"""), ('API (fill keys first: fill_secrets.py connections/openai.json /dev/shm/openai.json; then drop "_note")', r"""
POST /openai/config/update   {"ENABLE_OPENAI_API": true, "OPENAI_API_BASE_URLS": [...8...], "OPENAI_API_KEYS": [...8...], "OPENAI_API_CONFIGS": {"0":{...},...}}
# the 291 allowlisted ids are in connections/openai.json (OPENAI_API_CONFIGS.<n>.model_ids)
""")],
     check='Live: 5 enabled frontier providers + Ollama Cloud; allowlists openai 129, gemini 51, anthropic 14, nvidia 85, xai 12 ids. 281 frontier model rows exist and every one has a <code>user:* read</code> grant (44.3). 10 OpenAI allowlist ids (tts, whisper, embeddings, realtime) have no model row because they are not chat models.',
     nv=False,
     note='<b>Gaps:</b> the Ollama Cloud key (index 7, enabled, no prefix, no allowlist) is in Vault at <code>creds/apps/openwebui/toolhost/ollama-cloud#api_key</code> (copied unchanged in OP #1076 from the pre-cutover database; compare it with the live value before relying on it). RunPod (5) and GenAI.mil (6) are disabled and serve nothing. A new frontier model shows to users only after it is added to the allowlist <b>and</b> granted (44.3).')
table(['#', 'Base URL', 'Prefix', 'Tags', 'Enabled', 'Allowlist', 'Key (Vault)'], _oarows)
end()

# ------------------------------------------------------------------ 44
section('s44', '44', 'Open WebUI: models (parameters, descriptions, visibility, access)')
_local = [m for m in _MODELS if m['id'].split('.')[0] not in ('openai', 'gemini', 'anthropic', 'nvidia', 'xai')]
_mrows = []
for m in _local:
    pr = ', '.join(f'{k}={v!r}' for k, v in (m['params'] or {}).items()) or '-'
    d = (m['meta'] or {}).get('description') or ''
    tids = (m['meta'] or {}).get('toolIds')
    _mrows.append([f'<code>{esc(m["id"])}</code>', 'yes' if m['is_active'] else '<b>no</b>', esc(pr), esc(d[:110] + ('…' if len(d) > 110 else '')),
                   str(len(tids)) if tids else '-', _who(m['access_grants'])])
step('44.1', 'Per-model parameters and descriptions (Admin Panel > Settings > Models > pencil)',
     'Production models are pinned to the context size and keep-alive the GPU hosts are sized for; a chat that sets a different <code>num_ctx</code> would reload the model and stall CORTEX on the same GPU. <code>keep_alive</code> moves to the request root, so it always wins.',
     [('UI', r"""
Admin Panel > Settings > Models > (model) > Advanced Params: num_ctx, keep_alive;  Description;  Tools (default tool ids);  Capabilities
"""), ('API (one call per model; bodies from configs/owui-config/models/local-models.json)', r"""
POST /api/v1/models/model/access/update  {"id":"nemotron-3.5-lightning:30b","access_grants":[{"principal_type":"user","principal_id":"*","permission":"read"}]}
     # creates the minimal row if the model has none yet (routers/models.py update_model_access_by_id)
POST /api/v1/models/model/update  {"id":"nemotron-3.5-lightning:30b","name":"nemotron-3.5-lightning:30b","base_model_id":null,
     "params":{"num_ctx":256512,"keep_alive":"-1"},"meta":{"description":"Lightning is built to ...","toolIds":[...]}}
# pinned in the lab: nemotron-3.5-lightning:30b and nemotron-3.5-bolt:latest num_ctx 256512 keep_alive "-1";
#                    gpt-oss:120b num_ctx 128000 keep_alive "-1";  muse-glimmer:30b num_ctx 131072 keep_alive -1
""")],
     check='Table below = the live rows (local models plus arena-model), generated from <code>models/models.json</code>.',
     nv=False)
table(['Model id', 'Active', 'Params', 'Description', 'Default tools', 'Who can use it'], _mrows)
step('44.2', 'Hide a model (deactivate) and the muse-glimmer rule',
     'A deactivated row removes the model from the list for everyone, admins included. Standing rule: <code>muse-glimmer</code> is never exposed.',
     [r"""
UI : Admin Panel > Settings > Models > (model) > toggle off
API: POST /api/v1/models/model/toggle?id=nomic-embed-text:latest        # flips is_active; GET /api/v1/models/model?id=... to confirm
API: POST /api/v1/models/model/toggle?id=muse-glimmer:30b                # muse-glimmer: toggle off BOTH rows ...
API: POST /api/v1/models/model/toggle?id=nvidia.meta/muse-glimmer-30b    # ... and leave them with NO access grant
DB (what OP #1076 ran on owui-db, same effect, one transaction):
  UPDATE model SET is_active=false WHERE id IN ('muse-glimmer:30b','nvidia.meta/muse-glimmer-30b');
  DELETE FROM access_grant WHERE resource_type='model' AND resource_id IN ('muse-glimmer:30b','nvidia.meta/muse-glimmer-30b');
"""],
     check='Live (2026-11-24, after OP #1076): three inactive rows: <code>nomic-embed-text:latest</code> (embedding model, cannot chat), <code>muse-glimmer:30b</code> and <code>nvidia.meta/muse-glimmer-30b</code>; <code>select count(*) from access_grant where resource_id ilike &#39;%glimmer%&#39;</code> = 0. No model cache is set (<code>ENABLE_BASE_MODELS_CACHE</code> unset), so the change is live on both nodes at once.',
     nv=False,
     note='<b>Fixed 2026-11-24 (OP #1076, closes the OP #1028 regression):</b> both muse-glimmer rows had come back active with a <code>user:* read</code> grant and the migration carried that over. Rows backed up to <code>/root/op1076-muse-glimmer-backup.txt</code> on owui-db. The saved exports in <code>configs/owui-config/models/</code> now hold both rows inactive with no grants, so an import reproduces the rule.')
step('44.3', 'Access grants: who sees which model',
     'v0.13 stores model access in <code>access_grant</code>. A model with <b>no</b> row is <b>admin-only</b>; <code>user:* read</code> = every signed-in user. Admins see everything (<code>BYPASS_ADMIN_ACCESS_CONTROL</code> default), so test the user view with a non-admin account (lira-eval).',
     [('UI', r"""
Admin Panel > Settings > Models > (model) > Access > Public (= user:* read), or pick users/groups
"""), ('API: grant every model in models.json that has a grant, in one loop on the node (session from 41.1)', r"""
python3 - <<'EOF'
import json, subprocess
for m in json.load(open("models.json"))["models"]:
    if m["access_grants"]:
        body = "/dev/shm/g.json"; json.dump({"id": m["id"], "access_grants": m["access_grants"]}, open(body, "w"))
        subprocess.run(["python3", "-I", "/tmp/owui_admin_api.py", "post", "/api/v1/models/model/access/update", body], check=True, stdout=subprocess.DEVNULL)
EOF
""")],
     check='Live 2026-11-24: 296 model grants, all <code>user:* read</code> (281 frontier + 15 local). No grant (admin-only): <code>arena-model</code>, '
           '<code>hf.co/mlasli/Nemotron-3.5-Lightning-30B-A3B-Heretic-Uncensored…</code>, <code>nemotron-3.5-lightning-uncensored:30b-q8-luna</code>, '
           'and the inactive <code>nomic-embed-text:latest</code>. Other grants: tool <code>systems_admin_ssh</code> and the knowledge base, both James only.',
     nv=False)
step('44.4', 'Default model metadata (capabilities and default tools for models with no own setting)',
     'New and untouched models inherit these capabilities and tool ids.',
     [r"""
UI : Admin Panel > Settings > Models > gear (default model settings)
API: POST /api/v1/configs/models  ... "DEFAULT_MODEL_METADATA": {"capabilities": {"vision":true,"file_upload":true,"web_search":true,
       "image_generation":true,"video_generation":true,"code_interpreter":true,"terminal":true,"citations":true,"status_updates":true,
       "memory":true,"builtin_tools":true},
     "toolIds": ["systems_admin_ssh","graylog_jars","server:burp","server:wazuh","server:mcp:gitlab","server:mcp:sonarqube",
       "server:mcp:graylog","server:mcp:openproject","server:mcp:grafana","server:mcp:cloudflare_docs","server:mcp:cloudflare",
       "server:mcp:ghidra","server:mcp:jadx"]},  "DEFAULT_MODEL_PARAMS": {}
"""],
     check='Live value of <code>models.default_metadata</code> (<code>settings/admin-general.json</code>).', nv=False,
     note='Several model rows still list retired ids <code>server:mcp:jarvis</code> and <code>server:mcp:cortex</code> (no such connection now; harmless, they are skipped). '
          '<b>No workspace (custom) models exist</b>: the old <code>lira</code> preset was retired in OP #492 and replaced by the CORTEX Tool Rules function (47.1).')
end()

# ------------------------------------------------------------------ 45
section('s45', '45', 'Open WebUI: documents (RAG), web search, code execution, images, audio')
step('45.1', 'Documents / RAG (Admin Panel > Settings > Documents)',
     'Embedding runs inside each Open WebUI container (SentenceTransformers on CPU), vectors go to pgvector on owui-db. Changing the embedding model or engine invalidates every stored vector: reindex afterwards and restart A then B.',
     [('values (lab)', r"""
Embedding engine ......... (default) SentenceTransformers, local       (rag.embedding_engine "")
Embedding model .......... sentence-transformers/all-MiniLM-L6-v2       batch size 1, async embedding on
Content extraction ....... (default) built-in loaders; PDF extract images on; PDF loader mode "page"
Text splitter ............ (default) character; Markdown header splitter on
Chunk size / overlap ..... 1000 / 100       min chunk target 0
Top K .................... 3;  Hybrid search off;  Reranker none;  Relevance threshold 0;  Full context off (threshold 50000 chars)
RAG template ............. vendor default text (rag.template, in settings/documents-rag.json)
File limits .............. none set (max size / count / allowed extensions empty)
"""), ('API', r"""
POST /api/v1/retrieval/embedding/update   {"embedding_engine":"","embedding_model":"sentence-transformers/all-MiniLM-L6-v2", "embedding_batch_size":1, ...}
GET  /api/v1/retrieval/config  -> edit chunk/top_k/hybrid/... -> POST /api/v1/retrieval/config/update
POST /api/v1/knowledge/reindex            # only after an embedding change; then restart open-webui on A, wait /ready, then B
""")],
     check='Live rows in <code>settings/documents-rag.json</code>; RAG answer with citations from an uploaded file on both nodes (15.3). Model cache per node: 9.6.',
     nv=False)
step('45.2', 'Web search (Admin Panel > Settings > Web Search)',
     'Lets chats search the web when the user turns it on.',
     [r"""
Web search ............... on;  engine tavily;  Tavily API key <secret: creds/apps/tavily#api_key>  (see note)
Search depth / extract ... basic / basic;  results 3;  concurrent requests 5;  trust proxy env on;  confirmation off
Web loader ............... (default) engine;  SSL verification on;  concurrent 10;  timeout default
External search (unused while engine=tavily): URL https://api.crawl4ai.com/scrape, key <secret: creds/apps/crawl4ai#api_key>
API: GET /api/v1/retrieval/config -> edit the "web" block -> POST /api/v1/retrieval/config/update
"""],
     check='Live rows in <code>settings/web-search.json</code>. A chat with web search on returns cited results.',
     nv=False,
     note='The Tavily key is Vault <code>creds/apps/tavily</code> #api_key. <b>OP #1088 correction:</b> Vault was never misfiled. The lab’s live Tavily API key setting held the crawl4ai URL (it hash-matched <code>creds/apps/crawl4ai</code> #url and the external search URL), not a Tavily key, so tavily searches failed with 401. Fixed 2026-11-24: the real key from <code>creds/apps/tavily</code> #api_key was set through the API above; both nodes read it back and a test search returns results.')
step('45.3', 'Code execution and code interpreter (Admin Panel > Settings > Code Execution)',
     'Runs Python in the user\'s browser (Pyodide), so nothing executes on the servers. The coding terminals are separate (46.3).',
     [r"""
POST /api/v1/configs/code_execution  {"ENABLE_CODE_EXECUTION":true,"CODE_EXECUTION_ENGINE":"pyodide","CODE_EXECUTION_JUPYTER_URL":"","CODE_EXECUTION_JUPYTER_AUTH":"",
  "CODE_EXECUTION_JUPYTER_AUTH_TOKEN":"","CODE_EXECUTION_JUPYTER_AUTH_PASSWORD":"","CODE_EXECUTION_JUPYTER_TIMEOUT":60,
  "ENABLE_CODE_INTERPRETER":true,"CODE_INTERPRETER_ENGINE":"pyodide","CODE_INTERPRETER_PROMPT_TEMPLATE":"","CODE_INTERPRETER_JUPYTER_URL":"",
  "CODE_INTERPRETER_JUPYTER_AUTH":"","CODE_INTERPRETER_JUPYTER_AUTH_TOKEN":"","CODE_INTERPRETER_JUPYTER_AUTH_PASSWORD":"","CODE_INTERPRETER_JUPYTER_TIMEOUT":60}
"""],
     check='Live rows in <code>settings/code-execution.json</code>.', nv=False)
step('45.4', 'Images and audio (Admin Panel > Settings > Images / Audio) - as found',
     'Recorded so a rebuild matches; in the lab these are switched on but have <b>no API key set</b>.',
     [r"""
Images ... generation on, engine openai, base https://api.openai.com/v1, model "" , key "" (empty), size 512x512, steps 50, prompt generation on;
           image edit on, engine openai, key "" (empty);  video generation off
Audio .... STT engine "" (= local Whisper, model base); TTS engine "" (= browser Web Speech), voice alloy, model tts-1, split on punctuation;
           realtime voice provider openai (model gpt-realtime-2.1-mini, voice marin), key "" (empty)
API: GET/POST /api/v1/images/config , /api/v1/images/config/update ;  GET /api/v1/audio/config , POST /api/v1/audio/config/update
"""],
     check='Live rows in <code>settings/images.json</code> and <code>settings/audio.json</code>.', nv=False,
     note='With an empty key the OpenAI image engine is expected to fail; either add a key (Vault <code>creds/frontier-ai/openai</code>) or switch Images off. Not changed here.')
end()

# ------------------------------------------------------------------ 46
section('s46', '46', 'Open WebUI: tool servers and terminals (Admin Panel > Settings > Integrations)')
p('Prerequisites: the TLS sidecar ingress on the MCP VM (section 8, verified in 12.1) and every remote service allowlisting <b>both</b> node IPs (12.3). '
  'Access: <b>admins only (no grant)</b> means only admins see the tools; a user grant to James\'s id means James only; <code>*</code> = every signed-in user. '
  'Keys are entered once and stored in the database; the table names the Vault field that holds each one.')
_tsrows = []
for i, c in enumerate(_TS):
    info = c.get('info', {})
    hdrs = c.get('headers') or {}
    auth = c.get('auth_type')
    sec = _sec(c.get('key'))
    if hdrs:
        sec += ''.join(f'<br>header <code>{esc(h)}</code>: {_sec(v)}' for h, v in hdrs.items())
    _tsrows.append([str(i), f'<code>{esc(info.get("id", ""))}</code><br>{esc(info.get("name", ""))}', esc(c.get('type', '')), f'<code>{esc(c.get("url", ""))}</code>' +
                    (f'<br>path <code>{esc(c["path"])}</code>' if c.get('path') else ''), esc(auth or ''), sec, _who(c.get('config', {}).get('access_grants')),
                    esc((info.get('description') or '')[:140])])
step('46.1', 'Add each tool server connection',
     'Nineteen connections: MCP (Streamable HTTP) servers and OpenAPI (mcpo bridge) servers. Local ones go through <code>owui-sidecars.int.example.internal:8443/&lt;svc&gt;</code>; remote ones are the vendor\'s own endpoint.',
     [('UI (per row of the table)', r"""
Admin Panel > Settings > Integrations > Tools > External Tool Servers > + Add Connection
  Type: MCP or OpenAPI | URL | OpenAPI path (openapi.json) | Auth: Bearer (key) / None / OAuth 2.1 | Headers (JSON, e.g. Graylog, Grafana)
  ID (the table's id - default tool ids and filters refer to it) | Name | Description | Function name filter (empty) | Enable
  Visibility / access: none = admins only; add James's user, or "*" (all users) per the table
  Verify (the check icon) before Save
"""), ('API: the whole list in one call (it REPLACES the list)', r"""
python3 fill_secrets.py connections/tool-servers.json /dev/shm/ts.json           # then remove "_note"; MANUAL lines listed
python3 -I /tmp/owui_admin_api.py post /api/v1/configs/tool_servers /dev/shm/ts.json > /dev/null   # {"TOOL_SERVER_CONNECTIONS":[...19...]}
# per connection check: POST /api/v1/configs/tool_servers/verify with one connection object
shred -u /dev/shm/ts.json
""")],
     check='Live list = table (19 rows, <code>connections/tool-servers.json</code>). Every stored key and header hash-equals the Vault field named. From inside both containers: ghidra 42 tools, jadx 32, veeam 49, wazuh 14 paths, burp 27, kali 12, gitlab 35, openproject 23, graylog 34, cloudflare_docs 2, cloudflare 5, home-assistant 31, cortex-1 43, jarvis 12, grafana 89, sonarqube 29 (12.3, 2026-11-24).',
     nv=False,
     note='<b>User grants carry user ids</b> of this install (James = <code><OWUI_OIDC_APP_ID>…</code>). On another install, replace them with that install\'s ids after the users have signed in once. '
          'Graylog uses auth <b>None</b> with a custom <code>Authorization</code> header; Grafana sends the gateway bearer as the key <b>and</b> the service-account token in <code>X-Grafana-Service-Account-Token</code>. '
          'Bolt fails on every host (expired token upstream; not a migration defect).')
table(['#', 'ID / name', 'Type', 'URL', 'Auth', 'Key (Vault)', 'Access', 'Description'], _tsrows)
step('46.2', 'Higgsfield (OAuth 2.1): register on the new install',
     'OAuth 2.1 connections store a dynamically registered client, not a copyable key. Exported as empty on purpose.',
     [r"""
Admin Panel > Settings > Integrations > Tools > (Higgsfield) > Auth OAuth 2.1 > Register client, then each user connects from a chat (browser sign-in to Higgsfield)
API: POST /api/v1/configs/oauth/clients/register   (what the button calls)
"""],
     check='The Higgsfield tools list in a chat after the browser sign-in.')
_tmrows = []
for c in _TM:
    cf = c.get('config', {})
    _tmrows.append([f'<code>{esc(c.get("id", ""))}</code><br>{esc(c.get("name", ""))}', f'<code>{esc(c.get("url", ""))}</code> path <code>{esc(c.get("path", ""))}</code>',
                    esc(c.get('auth_type', '')), _sec(c.get('key')), _who(cf.get('access_grants')),
                    esc(', '.join(f'{k}={v}' for k, v in cf.items() if k != 'access_grants'))])
step('46.3', 'Terminals: Coding Workspace and Antigravity Workspace',
     'Open Terminal servers that run on the MCP VM (ollama-1) in their own containers and are reached through the sidecar ingress.',
     [('UI', r"""
Admin Panel > Settings > Integrations > Terminal > Open Terminal > + Add Connection
  ID ollama1-coding, name "Coding Workspace", URL https://owui-sidecars.int.example.internal:8443/term/coding, path /openapi.json, Bearer key,
  chat uploads = filesystem, working-directory context on, user shell tools auto, access James
  ID ollama1-antigravity, name "Antigravity Workspace", URL .../term/antigravity, path /openapi.json, Bearer key, chat uploads = filesystem, access James
"""), ('API (replaces the list)', r"""
python3 -I /tmp/owui_admin_api.py post /api/v1/configs/terminal_servers /dev/shm/tm.json    # {"TERMINAL_SERVER_CONNECTIONS":[...2...]}, keys typed in
# verify: POST /api/v1/configs/terminal_servers/verify
""")],
     check='Both terminals answer 200 on <code>/openapi.json</code> from both containers (12.1, 12.3).',
     nv=False,
     note='Both terminal keys were copied unchanged to Vault in OP #1076: <code>creds/apps/openwebui/toolhost/coding-terminal</code> #api_key and <code>creds/apps/openwebui/toolhost/antigravity-terminal</code> #api_key (50). The live copy of each is the host file on the MCP VM (<code>/etc/openwebui-coding-terminal/api-key</code>, <code>/etc/openwebui-antigravity/api-key</code>, bind-mounted into the terminal container as <code>/run/terminal-api-key</code>). Since OP #1088 <code>connections/terminal-servers.json</code> references those Vault paths (sha256 of each Vault value equals the host file), so <code>fill_secrets.py</code> fills them.')
table(['ID / name', 'URL', 'Auth', 'Key', 'Access', 'Options'], _tmrows)
end()

# ------------------------------------------------------------------ 47
section('s47', '47', 'Open WebUI: functions and tools (code that runs inside Open WebUI)')
_fx = _ld('functions/functions-export.json')
_frows = [[f'<code>{esc(f["id"])}</code>', esc(f['name']), esc(f.get('type', '')), 'on' if f.get('is_active') else 'off', 'on' if f.get('is_global') else 'off',
           f'<code>{esc(_json.dumps(f.get("valves")))}</code>', esc((f.get('meta') or {}).get('description', ''))] for f in _fx]
step('47.1', 'Functions: CORTEX Frontier Guardrail and CORTEX Tool Rules (Admin Panel > Functions)',
     'Two filters that run on every chat (Global). The guardrail (priority 0) strips tools and tool output from frontier models and warns on CUI/classification markings or prompt injection; the tool rules filter (priority 10) appends CORTEX tool-usage rules for local models with CORTEX tools attached.',
     [('source in the repo', r"""
configs/owui-config/functions/cortex_frontier_guardrail.py      (29 KB, v1.0.0, AGPL-3.0, CORTEX)
configs/owui-config/functions/cortex_tool_rules.py              (7 KB,  v1.0.1)
configs/owui-config/functions/functions-export.json             (both, with meta and valves: the import file)
"""), ('UI', r"""
Admin Panel > Functions > Import > functions-export.json     (or + > paste a .py, ID exactly as below)
then for each: switch On, then ... > Global on;  gear (Valves) > set the valves in the table;  Save
"""), ('API', r"""
POST /api/v1/functions/create              {"id":"cortex_frontier_guardrail","name":"CORTEX Frontier Guardrail","content":"<.py text>","meta":{"description":"...","manifest":{...}}}
POST /api/v1/functions/id/<id>/toggle          # active on
POST /api/v1/functions/id/<id>/toggle/global   # global on
POST /api/v1/functions/id/<id>/valves/update   {"priority":0,"frontier_model_prefixes":"openai.,anthropic.,gemini.,nvidia.,xai.","action":"warn","level":"unclassified"}
""")],
     check='Live (DB and API export 2026-11-24): both type filter, active, global, valves as in the table.',
     nv=False,
     note='The frontier prefixes must match the OpenAI connection prefixes in 43.2; a new frontier provider needs its prefix added to both valves.')
table(['ID', 'Name', 'Type', 'Active', 'Global', 'Valves', 'Description'], _frows)
_tx = _ld('tools/tools-export.json')
step('47.2', 'Tools: Systems Admin (SSH) and Graylog jar inventory (Workspace > Tools)',
     'Python tools that run inside the Open WebUI container. Each depends on files the node provides.',
     [('source in the repo', r"""
configs/owui-config/tools/systems_admin_ssh.py   - talks to /app/backend/data/ops-socket/broker.sock (the ops-broker relay, 8.3 / 9.9);
                                                   ssh_list_directory, ssh_run_diagnostic, ssh_service_status, ssh_read_logs,
                                                   ssh_read_remote_text, ssh_read_application_logs, workspace_read_text,
                                                   scp_upload_from_workspace, scp_download_to_workspace. Access: James only.
configs/owui-config/tools/graylog_jars.py        - reads /app/backend/data/jar-samples/graylog-plugin-enterprise-7.2.2.jar (read-only jar dir, 9.1/9.3);
                                                   list_dir, jar_inventory, read_entry. Owner James; no extra grant.
configs/owui-config/tools/tools-export.json      - both, with specs and meta (the import file)
"""), ('UI / API', r"""
Workspace > Tools > Import > tools-export.json      (or + > paste the .py; ID exactly systems_admin_ssh / graylog_jars)
Access: systems_admin_ssh > Access > add user James (read)
POST /api/v1/tools/create {"id":"systems_admin_ssh","name":"Systems Admin (SSH)","content":"<.py text>","meta":{"description":"..."},
                           "access_grants":[{"principal_type":"user","principal_id":"<James's id>","permission":"read"}]}
POST /api/v1/tools/create {"id":"graylog_jars","name":"Graylog jar inventory","content":"<.py text>","meta":{"description":"..."}}
""")],
     check='Live: both tools active. On owui-a and owui-b the jar file exists in the container and <code>broker.sock</code> is a socket (checked 2026-11-24). A chat on a local model calling <code>ssh_run_diagnostic(check="uptime")</code> returns ollama-1 uptime (12.3).',
     nv=False,
     note='<code>graylog_jars.list_dir</code> defaults to <code>/srv/reverse-engineering/samples/graylog</code>, which does not exist inside the container (it did on the old host); call it with <code>/app/backend/data/jar-samples</code> or fix the default in the source.')
end()

# ------------------------------------------------------------------ 48
section('s48', '48', 'Open WebUI: workspace (knowledge, prompts, skills, custom models, groups)')
step('48.1', 'Knowledge base "Open WebUI Operations Runbook"',
     'One knowledge base with one file. Files are re-uploaded, not copied: Open WebUI extracts and embeds on upload.',
     [r"""
UI : Workspace > Knowledge > + > name "Open WebUI Operations Runbook",
     description "Standalone ollama1 deployment runbook covering the v0.13.4 upgrade, Systems Admin SSH and file workspace, JAR inventory, and MCP connections."
     Access: James (read) > Create;  then + > Upload files > open-webui-configuration-runbook.html (55,328 bytes, text/html)
API: POST /api/v1/knowledge/create  {"name":"Open WebUI Operations Runbook","description":"...","access_grants":[{"principal_type":"user","principal_id":"<James>","permission":"read"}]}
     POST /api/v1/files/  (multipart upload)  ->  POST /api/v1/knowledge/<kb id>/file/add {"file_id":"<id>"}
"""],
     check='Live: 1 knowledge base, 1 file, grant James read (<code>workspace/knowledge.json</code>). Query it from a chat with #Open WebUI Operations Runbook.',
     nv=False,
     note='<b>Source file:</b> <code>C:/Users/labadmin/Scripts/owui-ha/configs/owui-config/workspace/knowledge/open-webui-configuration-runbook.html</code> (55,328 bytes, sha256 <code>9d8115a1745fa53c…</code>). Copied read-only on 2026-11-24 from owui-db <code>/srv/owui-uploads/93bdd122-5a5d-4865-8979-33d05103b4ef_open-webui-configuration-runbook.html</code> (same sha256); it contains file paths only, no secret values. Upload that file in the step above.')
step('48.2', 'Prompts, skills, custom models, channels, automations: none',
     'Recorded so nobody looks for them. v0.13.4 has a Skills feature (Workspace > Skills, <code>/api/v1/skills</code>; config <code>skills.lazy_loading.enable</code> off), unused here.',
     [r"""
prompts 0 | skills 0 | workspace (custom) models 0 | channels 0 (feature off) | automations 0 | calendars 0 | apps 0 | API keys 0
notes 25 and folders 1 are user data (migrated with the database; not configuration)
"""],
     check='Counts from the live database 2026-11-24 (<code>workspace/counts.json</code>); API export: skills [] and models export [] (40.1).', nv=False)
step('48.3', 'Group "OpenWebUI-Users"',
     'Created to mirror the AD group and to carry tool grants (OP #475). Membership in Open WebUI is manual; it has <b>0 members</b> today, and no grant currently names it (tool access is per user or admins-only, 46).',
     [r"""
UI : Admin Panel > Users > Groups > + > name OpenWebUI-Users,
     description "Mirror of AD group OpenWebUI-Users (who may sign in). Grants read on the Grafana/SonarQube/GitLab MCP tool servers (OP #475). Membership is manual: add a non-admin user here to give them the MCP tools."
     Settings: share = members;  permissions: none (inherits the defaults in 41.4)
API: POST /api/v1/groups/create {"name":"OpenWebUI-Users","description":"...","data":{"config":{"share":"members"}}}
     POST /api/v1/groups/id/<id>/users/add {"user_ids":[...]}     # only if you want group-based grants
"""],
     check='Live: 1 group, 0 members (<code>workspace/groups.json</code>, API export groups 1).', nv=False,
     note='The description no longer matches reality (the MCP grants moved to per-user and admin-only). Either add members and grant the group on the tool servers, or update the description.')
end()

# ------------------------------------------------------------------ 49
section('s49', '49', 'Open WebUI: prove the configuration matches (after migrate or rebuild)')
step('49.1', 'Diff the live configuration against the reference export',
     'Compares structure and non-secret values with <code>configs/owui-config/config-export.scrubbed.json</code>; secrets are compared by presence only.',
     [('on node A, with a session from 41.1 (prints differences only, never values of secret keys)', r"""
python3 -I /tmp/owui_admin_api.py export ~/owui-export
python3 - <<'EOF'
import json, os, re
live = json.load(open(os.path.expanduser("~/owui-export/config.json")))
ref = json.load(open("/tmp/config-export.scrubbed.json"))         # copied from the repo
sec = re.compile(r"<secret: ")
def walk(a, b, p):
    if isinstance(b, str) and sec.search(b):
        if not a: print("MISSING SECRET", p)
        return
    if isinstance(b, dict) and isinstance(a, dict):
        for k in b: walk(a.get(k), b[k], f"{p}.{k}")
    elif isinstance(b, list) and isinstance(a, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)): walk(x, y, f"{p}[{i}]")
    elif a != b:
        print("DIFF", p)
for k in ref:
    walk(live.get(k), ref[k], k)
EOF
rm -rf ~/owui-export; python3 -I /tmp/owui_admin_api.py signout
"""), ('then, in the browser', r"""
Admin Panel > Settings > Connections: 4 Ollama + 8 OpenAI, green verify (Luna may time out)
Admin Panel > Settings > Integrations: 19 tool servers + 2 terminals; verify each
Admin Panel > Functions: 2 filters On + Global      Workspace > Tools: 2      Workspace > Knowledge: 1
As lira-eval (a user): the model list shows the granted models only; the admin-only uncensored models are absent
""")],
     check='No <code>DIFF</code> or <code>MISSING SECRET</code> lines except keys you changed on purpose for the site (40.2 step 2).')
end()
