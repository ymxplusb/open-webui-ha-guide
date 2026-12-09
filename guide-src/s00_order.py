# Section 0 additions (OP #1074 integration, coordinator labadmin-7e, 2026-11-24): the "Open findings at time of writing"
# callout and the from-zero by-hand "Rebuild order" table. Exec'd by gen3.py AFTER every part has been exec'd, so the
# table is built from the real TOC (numbers + titles) and fills the placeholders gen1.py leaves in section 0.
# The assert below fails the build if a section is added or removed without being placed in the rebuild order.

_FINDINGS = [
    '<b>Closed 2026-11-24 in OP #1076:</b> muse-glimmer deactivated with no grants (44.2); the ollama-1-only secrets copied unchanged to Vault <code>creds/apps/openwebui/toolhost/*</code> (50-59); JADX jar provenance pinned to <code>Samael-Z/jadx-headless-mcp</code> v1.4.0 by sha256 (54.4); Wazuh bridge keeps the administrator role on purpose (OP #1039) and is now labelled read + write (55); kali-1 has an nftables firewall and <code>from=</code> on every key (57.3); the Aria exporter password moved to a root-only env file (65.8).',
    '<b>Closed 2026-11-24 in OP #1085:</b> the Aria exporter password (<code>svc-aria-exporter</code>) and the Open WebUI Postgres app password (<code>creds/apps/openwebui/ha-db</code> #pg_password), both printed into a local Claude session transcript, were rotated 2026-11-24 in OP #1085 (Vault, env files on owui-a, owui-b, owui-db and monitoring, the DB role and the Log Insight user; services restarted and verified).',
    '<b>Closed 2026-11-24 in OP #1088:</b> the DevNet Grafana <code>admin</code> password (its earlier value was in a git history) was rotated: Vault <code>creds/apps/grafana/devnet</code> and <code>secret/grafana/devnet</code> (both v5), the Grafana database and <code>/opt/monitoring/grafana.env</code> on the monitoring host; the Grafana MCP units use service-account tokens and were not affected.',
    '<b>JADX jar</b> has no off-host copy yet (only this workstation and ollama-1); its upstream repository has no licence, keep it internal.',
    '<b>Closed 2026-11-24 in OP #1088 (audit follow-ups):</b> ksec1/ksec3 standby kafka-exporter now uses ksec2’s <code>sasl.args</code> + LoadCredential pattern with the current password (units still disabled; a test run saw 3 brokers) and Vault <code>secret/kafka-sasl/svc-kafka-exporter</code> v1+v2 are destroyed (65); the SonarQube “duplicate” <code>/mcp-rw</code> block was a backup nginx never loaded, the backups moved out of <code>sites-available</code> (50.2); both mcp-grafana unit descriptions now say v2.3.0 (50.1); <code>terminal-servers.json</code> references the Vault terminal keys (45, 50); the Tavily finding was inverted: Vault is right (<code>creds/apps/tavily</code> #api_key), and the lab’s live Tavily key setting held the crawl4ai URL; fixed 2026-11-24: the key from <code>creds/apps/tavily</code> #api_key was set through the admin API on owui-a, both nodes read it back (sha256 matches Vault) and a test web search returns results (45.2); the Ollama Cloud connection key matches Vault <code>creds/apps/openwebui/toolhost/ollama-cloud</code> #api_key.',
    '<b>Drift on ollama-1:</b> fixed in OP #1076 (preload list, ufw 80/443 rules removed, <code>veeam-vbr-mcp.service</code> added, <code>open-webui-backup.timer</code> disabled until OP #1066 removes the rollback set).',
]

# (phase, [section numbers in execution order], note)
_ORDER = [
    ('A. Read first', ['0', '1'], 'Fill in the variables table in 0; read the architecture and rules.'),
    ('B. Prerequisites, accounts, firewall requests, certificates', ['2', '3', '4'], 'Accounts and secrets in Vault, DNS, sizing; file the PPSM flows (3 is the index of every part\'s table); issue certificates.'),
    ('C. VMs', ['5', '6'], 'Build owui-a, owui-b, owui-db; packages and pins.'),
    ('D. MCP VM (lab: ollama-1) and kali-1', ['50', '51', '52', '53', '54', '55', '56', '57', '58', '59'], 'Everything the chat calls out to: start with the MCP inventory and the GPU split at the top of 50 (50.1-50.2 are the Grafana and SonarQube MCP units on their own hosts). 52 goes on the GPU box. 57 is kali-1 itself. Needs the ollama-1-only secrets listed in Open findings.'),
    ('E. Sidecar ingress on the MCP VM', ['8'], 'TLS ingress + socket relay that the app nodes use to reach 50-59.'),
    ('F. DB VM', ['7'], 'Postgres + pgvector, Redis, NFS uploads export.'),
    ('G. App nodes (built, not started)', ['9', '10', '12'], 'Open WebUI, nginx, haproxy, keepalived and ufw installed; Open WebUI stays STOPPED until H. 12.1-12.2 prove the network now; 12.3 needs Open WebUI running with its connections: run it after 46 (fresh) or as part of 13.13 (migration). Apply 63.1 (haproxy tuning) together with 9.10.'),
    ('H. Open WebUI first start: pick the path in 40', ['40'], 'Default at a new site: H1 (fresh install on the empty Postgres, no SQLite). H2 only if an existing SQLite install must be carried over.'),
    ('H1. Fresh install on empty Postgres (DEFAULT)', ['39', '11', '41', '42', '43', '44', '45', '46', '47', '48', '49'], '39: pre-flight, first start of A (migrations create the schema), first admin from the env, then B. 11: 11.4-11.5 VIP, tests through the VIP, enable for boot (11.1-11.3 were done in 39). 41-48: every setting by hand (or the 40.2 import shortcut). 49 proves the result.'),
    ('H2. Migrate an existing SQLite install (OPTIONAL)', ['13'], 'Only if an old install exists; replaces 39, 11 and 41-48 (the settings arrive with the data). Rehearse and migrate, then run 49 to prove the configuration.'),
    ('I. Go-live', ['14'], 'Fresh site: 14.0 only (names on the VIP, tunnel route). Migration: 14.1-14.8 (same URL, DNS + tunnel connectors moved from the old host).'),
    ('J. Tests and drills', ['15'], 'Sign-in, tools, RAG, failover drills A-D.'),
    ('K. Backups', ['16'], 'Nightly Postgres + uploads backups, off-host read-back, scratch restore.'),
    ('L. Sign-off', ['19'], 'Checklist for the chat stack before moving on.'),
    ('M. Data lake', ['21', '22', '23', '24', '25', '26', '27', '28', '29', '30', '31', '32', '33', '34', '35', '36'], '21-22 are design; 23-33 build in order; 34 is a later option; 35 is the lake PPSM table; 36 operations.'),
    ('N. Monitoring and operations', ['60', '61', '62', '63', '64', '65', '66'], 'Monitoring host, exporters, Grafana alerts, haproxy tuning (63, if not already applied with 9.10), patching (cross-ref), security hygiene, inventory records.'),
    ('O. Day-2', ['17', '18', '67'], 'Upgrades, rollback, the day-2 runbook.'),
    ('Reference', ['68'], 'Appendix: file index (kept last in the contents).'),
]

_titles = {num: (sid, title) for sid, num, title in TOC}
_placed = [n for _ph, nums, _n in _ORDER for n in nums]
assert sorted(_placed, key=int) == sorted(_titles, key=int) and len(_placed) == len(set(_placed)), \
    ('rebuild order out of step with TOC', sorted(set(_titles) - set(_placed), key=int), sorted(set(_placed) - set(_titles), key=int))

_rows = []
_i = 0
for _ph, _nums, _note in _ORDER:
    for _k, _n in enumerate(_nums):
        _i += 1
        _sid, _t = _titles[_n]
        _rows.append('<tr><td>%d</td><td>%s</td><td><a href="#%s">%s</a></td><td>%s</td><td>%s</td></tr>' % (
            _i, _ph if _k == 0 else '', _sid, _n, esc(_t), _note if _k == 0 else ''))

_findings_html = ('<div class="callout" id="open-findings"><b>Open findings at time of writing (2026-11-24).</b> Facts, not steps; '
                  'no secret values. Each is either a rebuild dependency or an open risk to ticket.<ul>'
                  + ''.join('<li>%s</li>' % f for f in _FINDINGS) + '</ul></div>')
_order_html = ('<h3 class="sub" id="rebuild-order">Rebuild order (from zero, by hand)</h3>'
               '<p>Every section of every part, in the order to execute it. Section numbers are grouped by part, not by '
               'execution order: follow this table, not the numbers. The appendix keeps id <code>s20</code> but is numbered '
               '68 so it stays last.</p>'
               '<div class="tw"><table><thead><tr><th>#</th><th>Phase</th><th>Section</th><th>Title</th><th>Notes</th></tr></thead><tbody>'
               + ''.join(_rows) + '</tbody></table></div>')

for _ph_name, _html in (('<!--@@OPEN_FINDINGS@@-->', _findings_html), ('<!--@@REBUILD_ORDER@@-->', _order_html)):
    _idx = [j for j, s in enumerate(OUT) if s == _ph_name]
    assert len(_idx) == 1, _ph_name
    OUT[_idx[0]] = _html
REBUILD_ORDER_COUNT = _i
