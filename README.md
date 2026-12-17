# open-webui-ha

> **Public sanitized copy.** All IP addresses, host names, domains and service identifiers in this repo are
> **neutral example values** (e.g. `10.1.0.x`, `int.example.internal`) — not a real network. Replace them with your
> own via the guide's variables form. Contains no secrets.


Open WebUI in high availability (Option A), its MCP / tool VM, and the ClickHouse security data lake, written so a person
can rebuild all of it **by hand**. Lab build: OpenProject #1055 (chat HA), #1065 (data lake), #1067 (monitoring),
#1074 (guide), #1076 (hardening), #1079/#1080 (runbook tab, this repo).

## New site? Use the generator

**[Open the new-site setup generator](https://ymxplusb.github.io/open-webui-ha-guide/guide/openwebui-new-site-generator.html)**
(`guide/openwebui-new-site-generator.html`, a single offline file). For a fresh site with Open WebUI on one VM and Ollama on
another: type your names and addresses and it writes the certificates, nginx configs, Ollama settings, an SSH MCP tool server
(read-only or read-write per machine), mcpo for other MCP servers, the per-machine prep scripts (Linux and Windows), the
Open WebUI click-path and a verify script. Nothing leaves the browser; tokens are generated locally.
Two more tabs: **Discover values** (read-only scripts for VM1, VM2 and each machine; paste their output and the form fills
itself) and **Check listener** (where Open WebUI listens: Docker port mapping, container network/IP, sockets, and a health check
on each path).

## Start here

Open **`guide/openwebui-ha-install-guide.html`** in a browser (a single offline file).

| Tab | Use it for |
|---|---|
| **Guide** | Every section with the *why*, the full file contents, checks, PPSM network-flow tables and the open findings. Section 0 has the rebuild order (phases A to O) and the one variables table. |
| **Runbook (copy-paste)** | The same steps as commands only, in rebuild order. Type your site's values into the variables form once; they replace the lab values inside every command. Whole files are wrapped as `sudo tee` commands. Tick steps as you go (kept in your browser). Secrets stay `<PLACEHOLDERS>` you fill in from your secret manager by hand. |

`guide/openwebui-ha-deployment-plan.html` is the original side-by-side plan (VMs vs Kubernetes) with resource sizing.

## What is in the build

| Part | Hosts (lab) |
|---|---|
| Chat app nodes: Open WebUI v0.13.4 (Docker), nginx, haproxy, keepalived VIP | owui-a, owui-b + VIP |
| Database VM: Postgres 16 + pgvector, Redis 7, NFS uploads | owui-db |
| MCP VM: every MCP / tool server behind one TLS ingress (`:8443`); in the lab it is ollama-1, which also runs Ollama on its GPU | ollama-1 (+ kali-1 for the Kali tools) |
| Data lake: ClickHouse (TLS, LDAP), Kafka topics, NiFi flow, Vector, Grafana, MCP | chdl-1, KSEC Kafka, NiFi pair, wazuh-1 |
| Monitoring and operations: Prometheus exporters, Grafana alerts, patching, backups | monitoring host |

## Repository layout

| Path | What |
|---|---|
| `guide/` | The published guide and the plan (generated; do not edit by hand) |
| `guide-src/` | The guide generator. `python gen3.py` rebuilds the guide (Python 3 stdlib). `gen1.py` = helpers + sections 0-6, `gen2.py` 7-12, `gen3.py` assembly + 13-20, `s22_datalake.py` 21-36, `s40_owui_config.py` 40-49, `s41_toolhost.py` 50-59 (MCP VM), `s42_ops.py` 60-67, `s00_order.py` rebuild order + open findings, `s99_runbook.py` the Runbook tab |
| `configs/` | Every config file as deployed (compose, haproxy, keepalived, nginx, node units, MCP VM files, data lake, monitoring, the scrubbed Open WebUI configuration export) |
| `datalake/` | Data lake working files |
| `docs/BUILD-PLAN.md` | The merged build plan and decisions |
| `docs/reports/` | Evidence: what each build step actually did and measured |
| `docs/briefs/` | The work briefs the build was run from |
| `tools/sync-to-repo.py` | Copies the working directory into this repo and refuses on secret-looking values |

## Rules this repo keeps

- **No secret values anywhere.** Secrets appear as `<PLACEHOLDER>` or `<secret: vault-path#field>`; the lab keeps them in HashiCorp Vault.
- Lab values (IPs, host names, `int.example.internal`) are the **worked example**. At another site, change them in the Runbook's variables form or in the guide's variables table.
- Steps tagged **Not yet verified** were rebuilt from the end state and have not been run end to end.
- Binaries that are not ours to redistribute are not committed (the JADX MCP jar: its source, version and sha256 are in `configs/ollama1/artifacts/jadx-headless-mcp/PROVENANCE.md`).

## Rebuilding the guide

```
cd guide-src
python gen3.py                       # writes the guide; set GUIDE_OUT=../guide/openwebui-ha-install-guide.html to write into this repo
```
