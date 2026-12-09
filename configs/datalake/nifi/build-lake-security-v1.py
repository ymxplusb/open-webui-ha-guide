#!/usr/bin/env python3
"""OP #1065 - build NiFi process group `lake-security-v1` + parameter context `lake-prod` (NiFi 2.12, REST, stdlib only).

Run ON nific1 as root:   python3 -I -B build-lake-security-v1.py <cmd> <dir>
  <dir> holds graylog-pull.groovy, prom-pull.groovy and jolt/*.json.   Token: /run/dl14-nifi/token (claude.admin).
  build      secrets JSON on stdin {ksec_graylog,ksec_unifi,ksec_nifi,graylog_token,truststore_password,metrics_salt};
             creates context + group + services + both branch sets, everything STOPPED, services DISABLED.
  start-sources   enables the services the sources need and starts ONLY the source branches (HOLD stays stopped).
  stop-sources    stops the source branches.
  status     counts, queues, bulletins for the group.
  teardown   stops + deletes ONLY lake-security-v1 and lake-prod (refuses anything else).
Never touches another process group. Secrets go only into sensitive parameters; never printed.
"""
import json, os, ssl, sys, time, urllib.request, urllib.error

N = "https://nific1.int.example.internal:8443/nifi-api"
CTX = ssl.create_default_context(cafile="/usr/local/share/ca-certificates/clrootca.crt")
TOK = open("/run/dl14-nifi/token").read().strip()
PG_NAME, PC_NAME = "lake-security-v1", "lake-prod"
CLIENT = "dl14-builder"


def api(method, path, body=None, ok=(200, 201), tries=6):
    for i in range(tries):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(N + path, data=data, method=method, headers={
            "Authorization": "Bearer " + TOK, "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(r, context=CTX, timeout=60) as x:
                s = x.read()
                if not s and method == "GET" and i < tries - 1:
                    time.sleep(1); continue
                return json.loads(s) if s else {}
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:400]
            if e.code in (409, 503) and i < tries - 1 and "already exists" not in msg:
                time.sleep(2 + i); continue
            sys.exit(f"STOP: {method} {path} -> HTTP {e.code}: {msg}")
    sys.exit(f"STOP: {method} {path} gave no body")


def rev(v=0):
    return {"version": v, "clientId": CLIENT}


TYPES = {}


def bundle(kind, short):
    key = (kind, short)
    if key not in TYPES:
        lst = api("GET", "/flow/processor-types")["processorTypes"] if kind == "p" else \
            api("GET", "/flow/controller-service-types")["controllerServiceTypes"]
        t = [x for x in lst if x["type"].endswith("." + short)]
        if len(t) != 1: sys.exit(f"STOP: type {short} found {len(t)}x")
        TYPES[key] = (t[0]["type"], t[0]["bundle"])
    return TYPES[key]


def root_id():
    return api("GET", "/flow/process-groups/root")["processGroupFlow"]["id"]


def find_pg(root):
    gs = [g for g in api("GET", f"/flow/process-groups/{root}")["processGroupFlow"]["flow"]["processGroups"]
          if g["component"]["name"] == PG_NAME]
    return gs[0] if gs else None


def find_pc():
    pcs = [p for p in api("GET", "/flow/parameter-contexts").get("parameterContexts", [])
           if p["component"]["name"] == PC_NAME]
    return pcs[0] if pcs else None


# ---------------------------------------------------------------- build
def build(d):
    sec = json.load(sys.stdin)
    need = ["ksec_graylog", "ksec_unifi", "ksec_nifi", "graylog_token", "truststore_password", "metrics_salt"]
    miss = [k for k in need if not sec.get(k)]
    if miss: sys.exit(f"STOP: secrets missing {miss}")
    root = root_id()
    if find_pg(root): sys.exit(f"STOP: {PG_NAME} already exists")
    if find_pc(): sys.exit(f"STOP: parameter context {PC_NAME} already exists")
    groovy = {k: open(os.path.join(d, f"{k}.groovy")).read() for k in ("graylog-pull", "prom-pull")}
    jolt = {k: open(os.path.join(d, "jolt", f"{k}.json")).read()
            for k in ("wazuh-alert", "graylog-security", "graylog-netflow", "unpoller-sample")}

    def par(name, value, sensitive=False, desc=""):
        return {"parameter": {"name": name, "value": value, "sensitive": sensitive, "description": desc}}
    params = [
        par("KSEC_BOOTSTRAP", "ksec1.int.example.internal:9094,ksec2.int.example.internal:9094,ksec3.int.example.internal:9094"),
        par("KSEC_TRUSTSTORE_PATH", "/opt/nifi/current/conf/lake-ksec-truststore.p12"),
        par("KSEC_TRUSTSTORE_PASSWORD", sec["truststore_password"], True, "Vault creds/apps/lake/nifi-truststore#password"),
        par("KSEC_NIFI_USERNAME", "svc-lake-nifi"),
        par("KSEC_NIFI_PASSWORD", sec["ksec_nifi"], True, "Vault creds/apps/kafka-ksec/datalake/svc-lake-nifi#password"),
        par("KSEC_GRAYLOG_USERNAME", "svc-lake-graylog"),
        par("KSEC_GRAYLOG_PASSWORD", sec["ksec_graylog"], True, "Vault creds/apps/kafka-ksec/datalake/svc-lake-graylog#password"),
        par("KSEC_METRICS_USERNAME", "svc-lake-unifi"),
        par("KSEC_METRICS_PASSWORD", sec["ksec_unifi"], True, "Vault creds/apps/kafka-ksec/datalake/svc-lake-unifi#password"),
        par("GRAYLOG_API_TOKEN", sec["graylog_token"], True, "Vault creds/apps/lake/graylog-api#api_token"),
        par("METRICS_SALT", sec["metrics_salt"], True, "Vault creds/apps/lake/metrics-salt#salt"),
        par("CH_HTTPS", "https://chdl-1.int.example.internal:8443"),
        par("CH_INGEST_USERNAME", "svc_lake_ingest"),
        par("CH_INGEST_PASSWORD", None, True, "UNSET until ClickHouse is ready - Vault path from Kimi"),
        par("TOPIC_WAZUH", "lake.wazuh.alerts.v1"), par("TOPIC_GRAYLOG", "lake.graylog.events.v1"),
        par("TOPIC_NETFLOW", "lake.unifi.flows.v1"), par("TOPIC_METRICS", "lake.unifi.metrics.v1"),
        par("TOPIC_DLQ", "lake.nifi.dlq.v1"),
    ]
    del sec
    pc = api("POST", "/parameter-contexts", {"revision": rev(), "component": {
        "name": PC_NAME, "description": "OP #1065 security lake (sensitive values from Vault, see each description)",
        "parameters": params}})
    print("parameter context", PC_NAME, pc["id"])
    pg = api("POST", f"/process-groups/{root}/process-groups", {"revision": rev(), "component": {
        "name": PG_NAME, "position": {"x": 0.0, "y": 1600.0}, "parameterContext": {"id": pc["id"]},
        "comments": "OP #1065 security data lake: sources -> KSEC (running) and KSEC -> ClickHouse (stopped until chdl-1)."}})
    G = pg["id"]; print("process group", PG_NAME, G)

    def svc(short, name, props):
        t, b = bundle("c", short)
        s = api("POST", f"/process-groups/{G}/controller-services", {"revision": rev(), "component": {
            "type": t, "bundle": b, "name": name, "properties": props}})
        print("  service", name, s["id"]); return s["id"]
    ssl_id = svc("StandardRestrictedSSLContextService", "lake int-EXAMPLE-CA trust", {
        "Truststore Filename": "#{KSEC_TRUSTSTORE_PATH}", "Truststore Password": "#{KSEC_TRUSTSTORE_PASSWORD}",
        "Truststore Type": "PKCS12", "TLS Protocol": "TLSv1.2"})

    def kafka(name, user, pw):
        return svc("Kafka3ConnectionService", name, {
            "bootstrap.servers": "#{KSEC_BOOTSTRAP}", "security.protocol": "SASL_SSL", "sasl.mechanism": "SCRAM-SHA-512",
            "sasl.username": user, "sasl.password": pw, "SSL Context Service": ssl_id,
            "default.api.timeout.ms": "60 sec", "max.block.ms": "30 sec", "ack.wait.time": "30 sec"})
    k_gl = kafka("KSEC producer svc-lake-graylog", "#{KSEC_GRAYLOG_USERNAME}", "#{KSEC_GRAYLOG_PASSWORD}")
    k_un = kafka("KSEC producer svc-lake-unifi", "#{KSEC_METRICS_USERNAME}", "#{KSEC_METRICS_PASSWORD}")
    k_ni = kafka("KSEC consumer+DLQ svc-lake-nifi", "#{KSEC_NIFI_USERNAME}", "#{KSEC_NIFI_PASSWORD}")

    ids = {}

    def proc(key, short, name, x, y, props=None, sched="0 sec", strategy="TIMER_DRIVEN", primary=False,
             auto=(), sensitive=(), comments=""):
        t, b = bundle("p", short)
        p = api("POST", f"/process-groups/{G}/processors", {"revision": rev(), "component": {
            "type": t, "bundle": b, "name": name, "position": {"x": float(x), "y": float(y)},
            "config": {"properties": props or {}, "schedulingPeriod": sched, "schedulingStrategy": strategy,
                       "executionNode": "PRIMARY" if primary else "ALL", "concurrentlySchedulableTaskCount": 1,
                       "autoTerminatedRelationships": list(auto), "sensitiveDynamicPropertyNames": list(sensitive),
                       "penaltyDuration": "30 sec", "yieldDuration": "10 sec", "comments": comments}}})
        ids[key] = p["id"]; return p["id"]

    def conn(src, rels, dst, name="", n=10000, size="1 GB"):
        api("POST", f"/process-groups/{G}/connections", {"revision": rev(), "component": {
            "name": name, "source": {"id": ids[src], "groupId": G, "type": "PROCESSOR"},
            "destination": {"id": ids[dst], "groupId": G, "type": "PROCESSOR"},
            "selectedRelationships": rels, "backPressureObjectThreshold": n,
            "backPressureDataSizeThreshold": size, "flowFileExpiration": "0 sec"}})

    def hold(key, name, x, y):
        return proc(key, "LogAttribute", "HOLD " + name, x, y, {"Log Level": "warn", "Log Payload": "false"},
                    auto=("success",), comments="Never started: its queue is the visible failure/quarantine queue. "
                    "Inspect, fix, then replay by moving the queue back (OP #1065).")

    def publish(key, name, x, y, kafka_id, topic, auto_success=False):
        return proc(key, "PublishKafka", name, x, y, {
            "Kafka Connection Service": kafka_id, "Topic Name": topic, "Failure Strategy": "Route to Failure",
            "acks": "all", "compression.type": "zstd", "Transactions Enabled": "false", "Message Demarcator": "\n",
            "max.request.size": "1 MB", "Publish Strategy": "USE_VALUE"},
            auto=("success",) if auto_success else ())

    # ---- SOURCE: Graylog (4 streams) -> lake.graylog.events.v1 / lake.unifi.flows.v1
    proc("gl_tick", "GenerateFlowFile", "Graylog poll tick (60 s, primary)", 0, 0,
         {"File Size": "0B", "Batch Size": "1"}, sched="60 sec", primary=True)
    proc("gl_pull", "ExecuteGroovyScript", "Graylog pull (4 streams, watermark+ack)", 0, 200,
         {"Script Body": groovy["graylog-pull"], "Failure Strategy": "rollback",
          "graylog_token": "#{GRAYLOG_API_TOKEN}", "CTL.ssl": ssl_id},
         sched="5 sec", sensitive=("graylog_token",),
         comments="Source of truth: configs/datalake/nifi/groovy/graylog-pull.groovy (owui-ha repo).")
    publish("gl_pub", "Publish Graylog -> KSEC (events|flows by lake.target)", 0, 420, k_gl,
            "${lake.target:equals('flows'):ifElse('lake.unifi.flows.v1','lake.graylog.events.v1')}")  # literals: #{} is not substituted inside EL strings
    hold("gl_hold_pull", "Graylog pull failures", 460, 200)
    hold("gl_hold_pub", "Graylog publish failures", 460, 420)
    conn("gl_tick", ["success"], "gl_pull", "tick", n=10)
    conn("gl_pull", ["success"], "gl_pub", "pages")
    conn("gl_pub", ["success"], "gl_pull", "kafka acks -> watermark")
    conn("gl_pull", ["failure"], "gl_hold_pull", "pull failures / netflow without bytes")
    conn("gl_pub", ["failure"], "gl_hold_pub", "publish failures")

    # ---- SOURCE: Prometheus unpoller (4 metrics) -> lake.unifi.metrics.v1
    proc("pr_tick", "GenerateFlowFile", "unpoller poll tick (300 s, primary)", 0, 700,
         {"File Size": "0B", "Batch Size": "1"}, sched="300 sec", primary=True)
    proc("pr_pull", "ExecuteGroovyScript", "unpoller pull (4 metrics, pseudonymised, watermark+ack)", 0, 900,
         {"Script Body": groovy["prom-pull"], "Failure Strategy": "rollback",
          "metrics_salt": "#{METRICS_SALT}", "CTL.ssl": ssl_id},
         sched="5 sec", sensitive=("metrics_salt",),
         comments="Source of truth: configs/datalake/nifi/groovy/prom-pull.groovy (owui-ha repo).")
    publish("pr_pub", "Publish unpoller samples -> KSEC", 0, 1120, k_un, "#{TOPIC_METRICS}")
    hold("pr_hold_pull", "unpoller pull failures", 460, 900)
    hold("pr_hold_pub", "unpoller publish failures", 460, 1120)
    conn("pr_tick", ["success"], "pr_pull", "tick", n=10)
    conn("pr_pull", ["success"], "pr_pub", "pages")
    conn("pr_pub", ["success"], "pr_pull", "kafka acks -> watermark")
    conn("pr_pull", ["failure"], "pr_hold_pull", "pull failures")
    conn("pr_pub", ["failure"], "pr_hold_pub", "publish failures")

    # ---- SINK (STOPPED): KSEC -> ClickHouse, three consumer groups
    publish("dlq", "Publish DLQ -> lake.nifi.dlq.v1 (svc-lake-nifi)", 2400, 1500, k_ni, "#{TOPIC_DLQ}", auto_success=True)
    hold("dlq_hold", "DLQ publish failures", 2860, 1500)
    conn("dlq", ["failure"], "dlq_hold", "dlq failures")

    def sink(tag, x, group, topics, branches, table):
        proc(f"{tag}_in", "ConsumeKafka", f"Consume {tag} (group {group})", x, 0, {
            "Kafka Connection Service": k_ni, "Group ID": group, "Topic Format": "names", "Topics": topics,
            "auto.offset.reset": "earliest", "Commit Offsets": "true", "Max Uncommitted Size": "1 MB",
            "Max Uncommitted Time": "100 millis", "Processing Strategy": "FLOW_FILE", "Output Strategy": "USE_VALUE",
            "Key Format": "string"}, sched="0 sec")
        proc(f"{tag}_merge", "MergeContent", f"Merge {tag} NDJSON (100 / 1 MB / 2 s)", x, 600, {
            "Merge Strategy": "Bin-Packing Algorithm", "Merge Format": "Binary Concatenation",
            "Delimiter Strategy": "Text", "Demarcator": "\n", "Minimum Number of Entries": "100",
            "Maximum Number of Entries": "100", "Maximum Group Size": "1 MB", "Max Bin Age": "2 sec",
            "Maximum Number of Bins": "5", "Attribute Strategy": "Keep Only Common Attributes"}, auto=("original",))
        proc(f"{tag}_ch", "InvokeHTTP", f"INSERT {table} (JSONEachRow)", x, 800, {
            "HTTP Method": "POST",
            "HTTP URL": "#{CH_HTTPS}/?query=INSERT%20INTO%20" + table + "%20FORMAT%20JSONEachRow",
            "SSL Context Service": ssl_id, "Connection Timeout": "10 secs", "Socket Read Timeout": "60 secs",
            "Request Content-Type": "application/x-ndjson", "Request Failure Penalization Enabled": "true",
            "X-ClickHouse-User": "#{CH_INGEST_USERNAME}", "X-ClickHouse-Key": "#{CH_INGEST_PASSWORD}"},
            auto=("Original",), sensitive=("X-ClickHouse-Key",))
        proc(f"{tag}_ok", "LogAttribute", f"{tag} ClickHouse 2xx responses", x + 460, 1000,
             {"Log Level": "debug", "Log Payload": "false"}, auto=("success",))
        hold(f"{tag}_hold", f"{tag} transform/merge failures", x + 460, 400)
        conn(f"{tag}_merge", ["merged"], f"{tag}_ch", "NDJSON batches", n=1000, size="256 MB")
        conn(f"{tag}_merge", ["failure"], f"{tag}_hold", "merge failures")
        conn(f"{tag}_ch", ["Retry", "Failure"], f"{tag}_ch", "retry 429/5xx/network (penalised)", n=1000, size="256 MB")
        conn(f"{tag}_ch", ["No Retry"], "dlq", f"{tag} 4xx -> DLQ")
        conn(f"{tag}_ch", ["Response"], f"{tag}_ok", "2xx responses", n=1000, size="256 MB")
        if len(branches) == 1:
            jk, spec = branches[0][1], branches[0][2]
            proc(f"{tag}_jolt", "JoltTransformJSON", f"Jolt {jk}", x, 400, {
                "Jolt Transform": "jolt-transform-chain", "Jolt Specification": spec, "JSON Source": "FLOW_FILE"})
            conn(f"{tag}_in", ["success"], f"{tag}_jolt", "kafka records")
            conn(f"{tag}_jolt", ["success"], f"{tag}_merge", "rows")
            conn(f"{tag}_jolt", ["failure"], f"{tag}_hold", "jolt failures")
        else:
            routes = {rk: "${kafka.topic:equals('" + topic + "')}" for rk, _, _, topic in branches}
            proc(f"{tag}_route", "RouteOnAttribute", f"Route {tag} by kafka.topic", x, 200,
                 dict({"Routing Strategy": "Route to Property name"}, **routes))
            conn(f"{tag}_in", ["success"], f"{tag}_route", "kafka records")
            conn(f"{tag}_route", ["unmatched"], f"{tag}_hold", "unmatched topic")
            for i, (rk, jk, spec, _) in enumerate(branches):
                proc(f"{tag}_jolt_{rk}", "JoltTransformJSON", f"Jolt {jk}", x + i * 420 - 210, 400, {
                    "Jolt Transform": "jolt-transform-chain", "Jolt Specification": spec, "JSON Source": "FLOW_FILE"})
                conn(f"{tag}_route", [rk], f"{tag}_jolt_{rk}", rk)
                conn(f"{tag}_jolt_{rk}", ["success"], f"{tag}_merge", "rows")
                conn(f"{tag}_jolt_{rk}", ["failure"], f"{tag}_hold", "jolt failures")
    sink("siem", 1100, "lake-nifi-siem", "#{TOPIC_WAZUH},#{TOPIC_GRAYLOG}",
         [("wazuh", "wazuh-alert", jolt["wazuh-alert"], "lake.wazuh.alerts.v1"),
          ("graylog", "graylog-security", jolt["graylog-security"], "lake.graylog.events.v1")], "siem.ocsf_events_local")
    sink("net", 2000, "lake-nifi-net", "#{TOPIC_NETFLOW}",
         [("flows", "graylog-netflow", jolt["graylog-netflow"], None)], "net.flows_local")
    sink("metrics", 2900, "lake-nifi-metrics", "#{TOPIC_METRICS}",
         [("samples", "unpoller-sample", jolt["unpoller-sample"], None)], "metrics.unpoller_samples_local")
    api("POST", f"/process-groups/{G}/labels", {"revision": rev(), "component": {
        "label": "KSEC -> ClickHouse branches: BUILT, STOPPED until chdl-1 is ready (coordinator GO).\n"
                 "Known gap before start: UpdateRecord step (severity map, helper-field removal, final key set) "
                 "and CH_INGEST_PASSWORD.", "position": {"x": 1100.0, "y": -160.0}, "width": 900.0, "height": 80.0}})
    json.dump({"pg": G, "pc": pc["id"], "ssl": ssl_id, "kafka": {"graylog": k_gl, "unifi": k_un, "nifi": k_ni},
               "procs": ids}, open("/run/dl14-nifi/ids.json", "w"), indent=1)
    print(f"built {len(ids)} processors; ids -> /run/dl14-nifi/ids.json")


# ---------------------------------------------------------------- run control
SOURCE_KEYS = ["gl_pub", "gl_pull", "gl_tick", "pr_pub", "pr_pull", "pr_tick"]


def svc_state(sid, state):
    s = api("GET", f"/controller-services/{sid}")
    if s["component"]["state"] == state: return
    api("PUT", f"/controller-services/{sid}/run-status", {"revision": rev(s["revision"]["version"]), "state": state})
    for _ in range(30):
        s = api("GET", f"/controller-services/{sid}")
        if s["component"]["state"] == state: print("  service", s["component"]["name"], state); return
        time.sleep(2)
    sys.exit(f"STOP: service {s['component']['name']} not {state}: {s['component'].get('validationErrors')}")


def proc_state(pid, state):
    p = api("GET", f"/processors/{pid}")
    if p["component"].get("validationErrors"):
        sys.exit(f"STOP: {p['component']['name']} invalid: {p['component']['validationErrors']}")
    if p["component"]["state"] == state: return
    api("PUT", f"/processors/{pid}/run-status", {"revision": rev(p["revision"]["version"]), "state": state})
    print("  processor", p["component"]["name"], state)


def start_sources():
    ids = json.load(open("/run/dl14-nifi/ids.json"))
    for sid in [ids["ssl"], ids["kafka"]["graylog"], ids["kafka"]["unifi"]]: svc_state(sid, "ENABLED")
    for k in SOURCE_KEYS: proc_state(ids["procs"][k], "RUNNING")


def stop_sources():
    ids = json.load(open("/run/dl14-nifi/ids.json"))
    for k in reversed(SOURCE_KEYS): proc_state(ids["procs"][k], "STOPPED")


def status():
    root = root_id(); g = find_pg(root)
    if not g: print("no", PG_NAME); return
    G = g["component"]["id"]
    f = api("GET", f"/flow/process-groups/{G}")["processGroupFlow"]["flow"]
    for p in sorted(f["processors"], key=lambda p: p["component"]["name"]):
        c = p["component"]; a = p["status"]["aggregateSnapshot"]
        print(f"  {c['state']:8} {c['name'][:60]:60} in {a.get('flowFilesIn')} out {a.get('flowFilesOut')}"
              + (f" INVALID {c['validationErrors'][:2]}" if c.get("validationErrors") else ""))
    for c in f["connections"]:
        q = c["status"]["aggregateSnapshot"]["queued"]
        if not q.startswith("0 "):
            print(f"  queue {c['component'].get('name') or '-':40} {q}")
    for s in api("GET", f"/flow/process-groups/{G}/controller-services")["controllerServices"]:
        if s["component"].get("parentGroupId") != G: continue
        print("  service", s["component"]["name"], s["component"]["state"], s["component"].get("validationStatus"),
              (s["component"].get("validationErrors") or [])[:2])
    b = api("GET", f"/flow/bulletin-board?groupId={G}&limit=50")["bulletinBoard"]["bulletins"]
    print("  bulletins:", len(b))
    for x in b[:10]:
        bb = x.get("bulletin") or {}
        print("   ", bb.get("timestamp"), bb.get("level"), bb.get("sourceName"), (bb.get("message") or "")[:220])


def teardown():
    root = root_id(); g = find_pg(root)
    if g:
        G = g["component"]["id"]
        api("PUT", f"/flow/process-groups/{G}", {"id": G, "state": "STOPPED"})
        api("PUT", f"/flow/process-groups/{G}/controller-services", {"id": G, "state": "DISABLED"})
        time.sleep(5)
        cs = api("GET", f"/flow/process-groups/{G}")["processGroupFlow"]["flow"]["connections"]
        for c in cs:
            if not c["status"]["aggregateSnapshot"]["queued"].startswith("0 "):
                api("POST", f"/flowfile-queues/{c['id']}/drop-requests", {})
        time.sleep(3)
        g = api("GET", f"/process-groups/{G}")
        api("DELETE", f"/process-groups/{G}?version={g['revision']['version']}&clientId={CLIENT}")
        print("deleted group", G)
    pc = find_pc()
    if pc:
        api("DELETE", f"/parameter-contexts/{pc['id']}?version={pc['revision']['version']}&clientId={CLIENT}")
        print("deleted parameter context", pc["id"])


def update_params(pc_id, values):
    """values: {name: value}; uses the async update-request flow."""
    pc = api("GET", f"/parameter-contexts/{pc_id}")
    sens = {x["parameter"]["name"]: bool(x["parameter"].get("sensitive")) for x in pc["component"]["parameters"]}
    body = {"revision": rev(pc["revision"]["version"]), "id": pc_id, "component": {"id": pc_id, "parameters": [
        {"parameter": {"name": k, "value": v, "sensitive": sens[k]}} for k, v in values.items()]}}
    req = api("POST", f"/parameter-contexts/{pc_id}/update-requests", body)
    rid = req["request"]["requestId"]
    for _ in range(60):
        r = api("GET", f"/parameter-contexts/{pc_id}/update-requests/{rid}")["request"]
        if r.get("complete"): break
        time.sleep(2)
    api("DELETE", f"/parameter-contexts/{pc_id}/update-requests/{rid}")
    if r.get("failureReason"): sys.exit(f"STOP: parameter update failed: {r['failureReason']}")
    print("parameters updated:", sorted(values))


def ch_prep(d):
    """Point lake-prod at the live ClickHouse (ingest_nifi), load v2 Jolt specs, insert ValidateJson (JSON Schema,
    exact key set) between Jolt and Merge in every sink branch, add best_effort time parsing to the INSERT URLs.
    stdin: {"ch_ingest": "<password>"}. All sink processors must be stopped and their queues empty."""
    sec = json.load(sys.stdin)
    if not sec.get("ch_ingest"): sys.exit("STOP: ch_ingest missing")
    ids = json.load(open("/run/dl14-nifi/ids.json")); G = ids["pg"]; P = ids["procs"]
    if "siem_val" in P: sys.exit("STOP: ch-prep already applied")
    update_params(ids["pc"], {"CH_HTTPS": "https://lake.int.example.internal:8443", "CH_INGEST_USERNAME": "ingest_nifi",
                              "CH_INGEST_PASSWORD": sec["ch_ingest"]})
    del sec
    jolt = {k: open(os.path.join(d, "jolt", f"{k}.json")).read()
            for k in ("wazuh-alert", "graylog-security", "graylog-netflow", "unpoller-sample")}
    schema = {k: open(os.path.join(d, "jsonschema", f"{k}.json")).read()
              for k in ("siem-ocsf-event", "net-flow", "metrics-unpoller-sample")}
    flow = api("GET", f"/flow/process-groups/{G}")["processGroupFlow"]["flow"]

    def setprops(pid, props):
        p = api("GET", f"/processors/{pid}")
        if p["component"]["state"] != "STOPPED": sys.exit(f"STOP: {p['component']['name']} is not stopped")
        api("PUT", f"/processors/{pid}", {"revision": rev(p["revision"]["version"]),
                                          "component": {"id": pid, "config": {"properties": props}}})
    for key, spec in (("siem_jolt_wazuh", "wazuh-alert"), ("siem_jolt_graylog", "graylog-security"),
                      ("net_jolt", "graylog-netflow"), ("metrics_jolt", "unpoller-sample")):
        setprops(P[key], {"Jolt Specification": jolt[spec]})
    t, b = bundle("p", "ValidateJson")
    for tag, sch, table, jolts, x in (("siem", "siem-ocsf-event", "siem.ocsf_events_local", ["siem_jolt_wazuh", "siem_jolt_graylog"], 1100),
                                      ("net", "net-flow", "net.flows_local", ["net_jolt"], 2000),
                                      ("metrics", "metrics-unpoller-sample", "metrics.unpoller_samples_local", ["metrics_jolt"], 2900)):
        setprops(P[f"{tag}_ch"], {"HTTP URL": "#{CH_HTTPS}/?query=INSERT%20INTO%20" + table +
                                  "%20FORMAT%20JSONEachRow&date_time_input_format=best_effort"})
        v = api("POST", f"/process-groups/{G}/processors", {"revision": rev(), "component": {
            "type": t, "bundle": b, "name": f"Validate {tag} row (JSON Schema, exact columns)",
            "position": {"x": float(x), "y": 510.0}, "config": {"properties": {
                "Schema Access Strategy": "SCHEMA_CONTENT_PROPERTY", "JSON Schema": schema[sch],
                "JSON Schema Version": "DRAFT_2020_12", "Input Format": "FLOW_FILE"},
                "schedulingPeriod": "0 sec", "concurrentlySchedulableTaskCount": 1, "penaltyDuration": "30 sec",
                "yieldDuration": "10 sec", "comments": f"Schema: configs/datalake/nifi/jsonschema/{sch}.json"}}})
        P[f"{tag}_val"] = v["id"]
        for c in flow["connections"]:   # re-point jolt -> merge to jolt -> validate
            if c["component"]["source"]["id"] in [P[j] for j in jolts] and c["component"]["destination"]["id"] == P[f"{tag}_merge"]:
                api("PUT", f"/connections/{c['id']}", {"revision": rev(c["revision"]["version"]), "component": {
                    "id": c["id"], "destination": {"id": v["id"], "groupId": G, "type": "PROCESSOR"}}})
        for rels, dst, name in ((["valid"], P[f"{tag}_merge"], "valid rows"), (["invalid", "failure"], P[f"{tag}_hold"], "invalid rows (quarantine)")):
            api("POST", f"/process-groups/{G}/connections", {"revision": rev(), "component": {
                "name": name, "source": {"id": v["id"], "groupId": G, "type": "PROCESSOR"},
                "destination": {"id": dst, "groupId": G, "type": "PROCESSOR"}, "selectedRelationships": rels,
                "backPressureObjectThreshold": 10000, "backPressureDataSizeThreshold": "1 GB"}})
        print("  inserted ValidateJson for", tag)
    ids["procs"] = P; json.dump(ids, open("/run/dl14-nifi/ids.json", "w"), indent=1)


def route_4xx():
    """InvokeHTTP 'No Retry' -> RouteOnAttribute: HTTP 400 (bad data) -> DLQ; any other 4xx (401/403/404 = config or auth)
    -> a stopped HOLD queue, so a grant/config fault can never flood the DLQ (07:34 UTC incident, 39,559 rows)."""
    ids = json.load(open("/run/dl14-nifi/ids.json")); G = ids["pg"]; P = ids["procs"]
    if "siem_4xx" in P: sys.exit("STOP: route-4xx already applied")
    flow = api("GET", f"/flow/process-groups/{G}")["processGroupFlow"]["flow"]
    t, b = bundle("p", "RouteOnAttribute"); th, bh = bundle("p", "LogAttribute")
    for tag, x in (("siem", 1100), ("net", 2000), ("metrics", 2900)):
        c = [c for c in flow["connections"] if c["component"]["source"]["id"] == P[f"{tag}_ch"]
             and c["component"]["destination"]["id"] == P["dlq"]][0]
        if not c["status"]["aggregateSnapshot"]["queued"].startswith("0 "): sys.exit(f"STOP: {tag} DLQ connection not empty")
        r = api("POST", f"/process-groups/{G}/processors", {"revision": rev(), "component": {
            "type": t, "bundle": b, "name": f"Route {tag} 4xx: 400 -> DLQ, other -> HOLD", "position": {"x": float(x + 460), "y": 1200.0},
            "config": {"properties": {"Routing Strategy": "Route to Property name",
                                      "bad_data": "${invokehttp.status.code:equals('400')}"},
                       "schedulingPeriod": "0 sec", "concurrentlySchedulableTaskCount": 1}}})
        h = api("POST", f"/process-groups/{G}/processors", {"revision": rev(), "component": {
            "type": th, "bundle": bh, "name": f"HOLD {tag} ClickHouse config/auth 4xx (401/403/404)",
            "position": {"x": float(x + 460), "y": 1400.0}, "config": {"properties": {"Log Level": "warn", "Log Payload": "false"},
            "autoTerminatedRelationships": ["success"], "comments": "Never started. Fix the ClickHouse grant/config, "
            "then point this queue back at the INSERT processor (OP #1065)."}}})
        P[f"{tag}_4xx"], P[f"{tag}_4xx_hold"] = r["id"], h["id"]
        api("PUT", f"/connections/{c['id']}", {"revision": rev(c["revision"]["version"]), "component": {
            "id": c["id"], "name": f"{tag} 4xx", "destination": {"id": r["id"], "groupId": G, "type": "PROCESSOR"}}})
        for rels, dst, name in ((["bad_data"], P["dlq"], f"{tag} HTTP 400 -> DLQ"), (["unmatched"], h["id"], f"{tag} config/auth 4xx")):
            api("POST", f"/process-groups/{G}/connections", {"revision": rev(), "component": {
                "name": name, "source": {"id": r["id"], "groupId": G, "type": "PROCESSOR"},
                "destination": {"id": dst, "groupId": G, "type": "PROCESSOR"}, "selectedRelationships": rels,
                "backPressureObjectThreshold": 1000, "backPressureDataSizeThreshold": "256 MB"}})
        print("  4xx routing added for", tag)
    ids["procs"] = P; json.dump(ids, open("/run/dl14-nifi/ids.json", "w"), indent=1)


def drop_sink_queues(tag):
    """Drop queued FlowFiles on the connections of one STOPPED sink branch (not its HOLD-for-jolt failures)."""
    ids = json.load(open("/run/dl14-nifi/ids.json")); P = ids["procs"]
    mine = {P[k] for k in SINKS[tag] if k in P} | {P.get(f"{tag}_4xx")}
    for k in SINKS[tag]:
        if k in P and api("GET", f"/processors/{P[k]}")["component"]["state"] != "STOPPED": sys.exit(f"STOP: {k} running")
    for c in api("GET", f"/flow/process-groups/{ids['pg']}")["processGroupFlow"]["flow"]["connections"]:
        q = c["status"]["aggregateSnapshot"]["queued"]
        if c["component"]["source"]["id"] in mine and c["component"]["destination"]["id"] in mine | {P["dlq"]} and not q.startswith("0 "):
            api("POST", f"/flowfile-queues/{c['id']}/drop-requests"); print("  dropped", c["component"].get("name"), q)


SINKS = {"siem": ["siem_in", "siem_route", "siem_jolt_wazuh", "siem_jolt_graylog", "siem_val", "siem_merge", "siem_ch", "siem_4xx", "siem_ok"],
         "net": ["net_in", "net_jolt", "net_val", "net_merge", "net_ch", "net_4xx", "net_ok"],
         "metrics": ["metrics_in", "metrics_jolt", "metrics_val", "metrics_merge", "metrics_ch", "metrics_4xx", "metrics_ok"]}


def sink_state(tag, state):
    ids = json.load(open("/run/dl14-nifi/ids.json"))
    if state == "RUNNING":
        for sid in [ids["ssl"], ids["kafka"]["nifi"]]: svc_state(sid, "ENABLED")
        proc_state(ids["procs"]["dlq"], "RUNNING")
    order = list(reversed(SINKS[tag])) if state == "RUNNING" else SINKS[tag]
    for k in order: proc_state(ids["procs"][k], state)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "ch-prep": ch_prep(sys.argv[2]); sys.exit(0)
    if cmd == "route-4xx": route_4xx(); sys.exit(0)
    if cmd == "drop-sink-queues": drop_sink_queues(sys.argv[2]); sys.exit(0)
    if cmd in ("start-sink", "stop-sink"): sink_state(sys.argv[2], "RUNNING" if cmd == "start-sink" else "STOPPED"); sys.exit(0)
    if cmd == "build": build(sys.argv[2])
    elif cmd == "start-sources": start_sources()
    elif cmd == "stop-sources": stop_sources()
    elif cmd == "status": status()
    elif cmd == "teardown": teardown()
    else: sys.exit(__doc__)
