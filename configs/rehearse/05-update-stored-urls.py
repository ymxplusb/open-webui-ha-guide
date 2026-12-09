#!/usr/bin/env python3
"""v0.13.4 admin API URL rewrite. Run on owui-a; credentials only via environment.

Default: inspect in memory and print changed slot numbers. --apply POSTs whole arrays.
Do not redirect API payloads to logs: tool connection objects contain bearer keys.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8080"
SIDE = "https://owui-sidecars.int.example.internal:8443"
TOOLS = {
    7: ("http://127.0.0.1:8790", SIDE + "/burp"),
    12: ("http://127.0.0.1:8765", SIDE + "/wazuh"),
    13: ("http://localhost:1351/mcp", SIDE + "/ghidra/mcp"),
    14: ("http://localhost:8650/mcp", SIDE + "/jadx/mcp"),
    16: ("http://127.0.0.1:8794/mcp", SIDE + "/veeam/mcp"),
}
TERMINALS = {
    0: ("http://127.0.0.1:8128", SIDE + "/term/coding"),
    1: ("http://127.0.0.1:8129", SIDE + "/term/antigravity"),
}
OLLAMA_OLD = "http://127.0.0.1:11434"
OLLAMA_NEW = SIDE + "/ollama"


def api(path, token, payload=None):
    data = None if payload is None else json.dumps(payload, separators=(",", ":")).encode()
    request = urllib.request.Request(
        BASE + path, data=data,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        method="GET" if payload is None else "POST",
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        return json.load(response)


def rewrite_slots(items, mapping, label):
    if not isinstance(items, list) or len(items) <= max(mapping):
        raise ValueError(label + " connection array shorter than expected")
    changed = []
    for index, (old, new) in mapping.items():
        item = items[index]
        if not isinstance(item, dict) or item.get("url") not in (old, new):
            raise ValueError(f"{label}[{index}] URL differs from reviewed mapping")
        if item["url"] == old:
            item["url"] = new
            changed.append(index)
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    token = os.environ.get("OWUI_ADMIN_TOKEN")
    jadx_key = os.environ.get("JADX_BEARER")
    if not token or not jadx_key:
        parser.error("OWUI_ADMIN_TOKEN and JADX_BEARER must be set in the process environment")
    tool = api("/api/v1/configs/tool_servers", token)
    terminal = api("/api/v1/configs/terminal_servers", token)
    ollama = api("/ollama/config", token)
    tlist = tool["TOOL_SERVER_CONNECTIONS"]
    xlist = terminal["TERMINAL_SERVER_CONNECTIONS"]
    urls = ollama["OLLAMA_BASE_URLS"]
    configs = ollama["OLLAMA_API_CONFIGS"]
    if not isinstance(urls, list) or len(urls) != 4 or urls[0] not in (OLLAMA_OLD, OLLAMA_NEW):
        raise ValueError("Ollama URL count/order differs from reviewed four-slot mapping")
    if not isinstance(configs, dict):
        raise ValueError("Ollama API configs are not a dictionary")
    if not isinstance(tlist, list) or len(tlist) != 18:
        raise ValueError("Expected all 18 tool server connections, including Kali")
    kali_matches = [(i, item) for i, item in enumerate(tlist)
                    if isinstance(item, dict) and (item.get("info") or {}).get("id") == "kali"]
    if len(kali_matches) != 1:
        raise ValueError("Expected exactly one tool connection with info.id=kali")
    kali_index, kali = kali_matches[0]
    kali_old = {"http://127.0.0.1:8791", "http://localhost:8791"}
    kali_new = SIDE + "/kali"
    if kali.get("url") not in kali_old | {kali_new}:
        raise ValueError("Kali URL differs from reviewed mapping")
    if kali.get("path") != "openapi.json" or kali.get("type") != "openapi":
        raise ValueError("Kali OpenAPI path/type differs from reviewed mapping")
    if kali.get("auth_type") != "bearer" or not kali.get("key"):
        raise ValueError("Kali bearer configuration is missing")
    # Phase 4 fix: v0.13.4 keeps connection grants in config.access_grants (utils/access_control
    # has_connection_access, line 164); missing/None/[] = private, admin-only. There is no top-level
    # access_grants field on a connection, so the old check (kali["access_grants"] != []) always failed.
    if (kali.get("config") or {}).get("access_grants") not in (None, []):
        raise ValueError("Kali must remain admin-only (config.access_grants empty)")
    grants_before = [json.dumps((item.get("config") or {}).get("access_grants"), sort_keys=True) for item in tlist]
    kali_key = kali["key"]  # Compare readback only; never print or replace.
    kali_changed = kali["url"] in kali_old
    kali["url"] = kali_new
    tool_changed = rewrite_slots(tlist, TOOLS, "tool")
    terminal_changed = rewrite_slots(xlist, TERMINALS, "terminal")
    if tlist[14].get("auth_type") != "bearer":
        raise ValueError("JADX auth_type is not bearer")
    if tlist[14].get("key") not in (None, "", jadx_key):
        raise ValueError("JADX already has a different bearer key")
    jadx_changed = tlist[14].get("key") != jadx_key
    tlist[14]["key"] = jadx_key
    ollama_changed = urls[0] == OLLAMA_OLD
    urls[0] = OLLAMA_NEW
    print("tool slots:", tool_changed, "Kali slot:", kali_index,
          "Kali URL updated:", kali_changed, "JADX key updated:", jadx_changed)
    print("terminal slots:", terminal_changed, "Ollama slot 0 updated:", ollama_changed)
    if not args.apply:
        print("Dry run; API state unchanged")
        return
    # Full-list writes: no other admin may edit Integrations between GET and POST.
    if tool_changed or kali_changed or jadx_changed:
        api("/api/v1/configs/tool_servers", token, {"TOOL_SERVER_CONNECTIONS": tlist})
    if terminal_changed:
        api("/api/v1/configs/terminal_servers", token, {"TERMINAL_SERVER_CONNECTIONS": xlist})
    if ollama_changed:
        api("/ollama/config/update", token, {
            "ENABLE_OLLAMA_API": ollama["ENABLE_OLLAMA_API"],
            "OLLAMA_BASE_URLS": urls, "OLLAMA_API_CONFIGS": configs,
        })
    latest_tool = api("/api/v1/configs/tool_servers", token)["TOOL_SERVER_CONNECTIONS"]
    latest_terminal = api("/api/v1/configs/terminal_servers", token)["TERMINAL_SERVER_CONNECTIONS"]
    latest_ollama = api("/ollama/config", token)["OLLAMA_BASE_URLS"]
    latest_kali = [item for item in latest_tool if (item.get("info") or {}).get("id") == "kali"]
    if (len(latest_tool) != 18 or len(latest_kali) != 1 or
            latest_kali[0].get("url") != kali_new or
            latest_kali[0].get("path") != "openapi.json" or
            latest_kali[0].get("key") != kali_key or
            (latest_kali[0].get("config") or {}).get("access_grants") not in (None, []) or
            [json.dumps((item.get("config") or {}).get("access_grants"), sort_keys=True) for item in latest_tool] != grants_before or
            any(latest_tool[i]["url"] != target for i, (_, target) in TOOLS.items()) or
            latest_tool[14].get("key") != jadx_key or
            any(latest_terminal[i]["url"] != target for i, (_, target) in TERMINALS.items()) or
            latest_ollama[0] != OLLAMA_NEW):
        raise ValueError("API readback does not match requested URLs/key")
    print("Admin API readback verified; secret values not printed")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # HTTP response bodies and connection objects can contain secrets.
        print("URL update stopped:", type(exc).__name__, file=sys.stderr)
        sys.exit(1)
