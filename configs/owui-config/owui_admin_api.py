#!/usr/bin/env python3
"""Break-glass admin session for the Open WebUI admin API, run ON an app node (OP #1074).

  signin   read the break-glass password from stdin (alone, nothing else on stdin), sign in as the
           break-glass admin, keep the token in ~/.owui-admin-token (0600). Prints only "signed in".
  get PATH          GET an admin API path with the stored token; prints the JSON body to stdout.
  post PATH FILE    POST the JSON in FILE; prints the JSON response. FILE may hold secrets: keep it 0600 on tmpfs.
  export DIR        save configs/export, functions/export, tools/export, models/export, skills/export,
                    groups, knowledge, users/default/permissions into DIR (0700, files 0600). Holds SECRETS.
  signout  POST /api/v1/auths/signout and delete the token file.

Env: OWUI_URL (default http://127.0.0.1:8080 - the node's own Open WebUI, bypassing haproxy),
     OWUI_ADMIN_EMAIL (default openwebui-admin@int.example.internal; Vault creds/apps/openwebui/devnet#admin_email).
"""
import json, os, sys, urllib.request

URL = os.environ.get("OWUI_URL", "http://127.0.0.1:8080").rstrip("/")
EMAIL = os.environ.get("OWUI_ADMIN_EMAIL", "openwebui-admin@int.example.internal")
TOK = os.path.expanduser("~/.owui-admin-token")


def call(method, path, body=None, token=None):
    req = urllib.request.Request(URL + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def token():
    return open(TOK).read().strip()


def save(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "signin":
        pw = sys.stdin.readline().rstrip("\r\n")  # \r: a Windows pipe adds CRLF (lab: first try got 400 for that)
        r = call("POST", "/api/v1/auths/signin", {"email": EMAIL, "password": pw})
        fd = os.open(TOK, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(r["token"])
        print("signed in as", r.get("email"), "role", r.get("role"))
    elif cmd == "get":
        print(json.dumps(call("GET", sys.argv[2], token=token()), indent=2))
    elif cmd == "post":
        print(json.dumps(call("POST", sys.argv[2], json.load(open(sys.argv[3])), token=token()), indent=2))
    elif cmd == "export":
        d = sys.argv[2]
        os.makedirs(d, mode=0o700, exist_ok=True)
        for name, path in [("config", "/api/v1/configs/export"), ("functions", "/api/v1/functions/export"),
                           ("tools", "/api/v1/tools/export"), ("models", "/api/v1/models/export"),
                           ("skills", "/api/v1/skills/export"), ("groups", "/api/v1/groups/"),
                           ("knowledge", "/api/v1/knowledge/"), ("default-permissions", "/api/v1/users/default/permissions")]:
            data = call("GET", path, token=token())
            save(os.path.join(d, name + ".json"), data)
            n = len(data) if isinstance(data, (list, dict)) else 0
            if isinstance(data, dict) and "items" in data:
                n = len(data["items"])
            print(f"{name:20s} {n}")
    elif cmd == "signout":
        call("POST", "/api/v1/auths/signout", {}, token=token())
        os.remove(TOK)
        print("signed out, token file removed")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
