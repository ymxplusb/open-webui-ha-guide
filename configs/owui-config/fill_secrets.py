#!/usr/bin/env python3
"""Fill <secret: PATH#FIELD[.JSONKEY][|strip-bearer]> placeholders in a scrubbed Open WebUI export from Vault.

OP #1074. Never prints a secret value.
  --check            resolve every reference and print OK / MISSING per reference (no output file)
  IN OUT             write a filled copy to OUT with mode 0600 (put OUT on tmpfs, e.g. /dev/shm, and delete it after use)
Environment: VAULT_ADDR (default https://vault.int.example.internal:8200), VAULT_TOKEN (required), VAULT_CACERT (optional CA file).
PATH is "<mount>/<path>" for a KV v2 mount (lab mounts: creds, kv, secret). References that start with UNKNOWN or NOT COPYABLE
are left untouched and listed, so you know what to type by hand.
"""
import json, os, re, ssl, sys, urllib.request

ADDR = os.environ.get("VAULT_ADDR", "https://vault.int.example.internal:8200").rstrip("/")
TOKEN = os.environ.get("VAULT_TOKEN")
CTX = ssl.create_default_context(cafile=os.environ.get("VAULT_CACERT") or None)
REF = re.compile(r"<secret: ([^>]+)>")
_cache = {}


def kv_get(path):
    mount, _, rest = path.partition("/")
    if path not in _cache:
        req = urllib.request.Request(f"{ADDR}/v1/{mount}/data/{rest}", headers={"X-Vault-Token": TOKEN})
        try:
            _cache[path] = json.load(urllib.request.urlopen(req, context=CTX, timeout=15))["data"]["data"]
        except Exception as e:  # report the reference as missing; the caller decides
            _cache[path] = e
    return _cache[path]


def resolve(ref):
    """Return (value or None, reason)."""
    if ref.startswith(("UNKNOWN", "NOT COPYABLE", "vault-path#field")):
        return None, "manual"
    spec = ref.split(" (", 1)[0]
    spec, _, opt = spec.partition("|")
    path, _, field = spec.partition("#")
    field, _, jkey = field.partition(".")
    data = kv_get(path)
    if isinstance(data, Exception):
        return None, f"read failed: {type(data).__name__}"
    if field not in data:
        return None, "field missing"
    v = data[field]
    if jkey:
        try:
            v = json.loads(v)[jkey]
        except Exception:
            return None, f"json key {jkey} missing"
    if opt == "strip-bearer" and isinstance(v, str) and v.startswith("Bearer "):
        v = v[len("Bearer "):]
    return v, "ok"


def main():
    if not TOKEN:
        sys.exit("VAULT_TOKEN is not set")
    if len(sys.argv) == 3 and sys.argv[1] == "--check":
        text = open(sys.argv[2], encoding="utf-8").read()
        bad = 0
        for ref in sorted(set(REF.findall(text))):
            v, why = resolve(ref)
            state = "OK" if v else ("MANUAL" if why == "manual" else "MISSING")
            bad += state == "MISSING"
            print(f"{state:8s} {ref}" + ("" if v or why == "manual" else f"   ({why})"))
        sys.exit(1 if bad else 0)
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    src, dst = sys.argv[1:]
    text = open(src, encoding="utf-8").read()
    manual = set()

    def sub(m):
        v, why = resolve(m.group(1))
        if v is None:
            manual.add(m.group(1))
            return m.group(0)
        return json.dumps(v)[1:-1]  # JSON-escape the value; the placeholder sits inside a JSON string
    out = REF.sub(sub, text)
    fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(out)
    print(f"wrote {dst} (0600); still to fill by hand: {len(manual)}")
    for r in sorted(manual):
        print("  MANUAL", r)


if __name__ == "__main__":
    main()
