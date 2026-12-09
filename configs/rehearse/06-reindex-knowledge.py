#!/usr/bin/env python3
"""Trigger v0.13.4 knowledge file and metadata vector reindex on owui-a."""
import json
import os
import sys
import urllib.request


def post(path, token):
    req = urllib.request.Request(
        "http://127.0.0.1:8080" + path, data=b"{}", method="POST",
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=3600) as response:
        return json.load(response)


def main():
    if sys.argv[1:] != ["--apply"]:
        raise ValueError("require --apply")
    token = os.environ.get("OWUI_ADMIN_TOKEN")
    if not token:
        raise ValueError("OWUI_ADMIN_TOKEN missing")
    result = post("/api/v1/knowledge/reindex", token)
    if result is not True:
        raise ValueError("knowledge reindex did not return true")
    print("Knowledge file reindex returned true; inspect app logs for per-file failures")
    metadata = post("/api/v1/knowledge/metadata/reindex", token)
    if metadata.get("success") != metadata.get("total"):
        raise ValueError("knowledge metadata reindex incomplete")
    print("Knowledge metadata reindex succeeded for", metadata["total"], "bases")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Reindex stopped:", type(exc).__name__, file=sys.stderr)
        sys.exit(1)
