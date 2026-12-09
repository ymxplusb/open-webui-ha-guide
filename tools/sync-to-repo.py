#!/usr/bin/env python3
"""Copy the Open WebUI HA work into the git repo labadmin/open-webui-ha (OP #1080).

usage: python sync-to-repo.py [REPO_DIR]   (default C:/Users/labadmin/Scripts/open-webui-ha)
Copies the published guide + plan, the guide generator, configs, the plan and the build reports.
Skips backups (*.pre-*, *.bak*, *.v1.py), caches, scratch, and binaries that are not ours to redistribute
(the JADX jar: provenance + checksum are kept instead). Then scans the result for secret-looking values
and exits 1 if any is found, so nothing gets committed blind.
"""
import fnmatch, os, re, shutil, sys

SRC = os.path.dirname(os.path.abspath(__file__))
GUIDES = os.path.join(os.path.dirname(SRC), 'html-guides')
DST = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(SRC), 'open-webui-ha')

SKIP = ['*.pre-*', '*.pre_*', '*.bak', '*.bak*', '*.v1.py', '__pycache__', '*.pyc', '*.jar', '*.zip',
        '*.tar.gz', '*.tgz', '.playwright-mcp', 'scratch', '*.log']

MAP = [  # (source, destination inside the repo)
    (os.path.join(GUIDES, 'openwebui-ha-install-guide.html'), 'guide/openwebui-ha-install-guide.html'),
    (os.path.join(GUIDES, 'openwebui-ha-deployment-plan.html'), 'guide/openwebui-ha-deployment-plan.html'),
    (os.path.join(SRC, 'guide-src'), 'guide-src'),
    (os.path.join(SRC, 'configs'), 'configs'),
    (os.path.join(SRC, 'datalake'), 'datalake'),
    (os.path.join(SRC, 'BUILD-PLAN.md'), 'docs/BUILD-PLAN.md'),
    (os.path.join(SRC, 'out'), 'docs/reports'),
    (os.path.join(SRC, 'briefs'), 'docs/briefs'),
    (os.path.abspath(__file__), 'tools/sync-to-repo.py'),
]

SECRET = re.compile(
    r'-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----'
    r'|\bglpat-[A-Za-z0-9_-]{20,}'
    r'|\bhvs\.[A-Za-z0-9_-]{20,}'
    r'|\bsk-[A-Za-z0-9]{20,}'
    r'|\bAKIA[0-9A-Z]{16}\b'
    r'|\bxox[baprs]-[A-Za-z0-9-]{10,}'
    r'|\bey[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}'
    r'|(?i:(?:password|passwd|secret|api[_-]?key|token|bearer)["\']?\s*[:=]\s*["\']?)(?![<$@{(%]|\s|["\']|none|null|true|false|\*|xxx|example|changeme|os\.|env|vault|redacted|scrubbed|secret:)[A-Za-z0-9+/_\-.!#%^&*]{16,}'
)

# A match whose value is a Vault path, a file path or a bare identifier is a placeholder, not a secret.
VAL = re.compile(r"[:=]\s*[\"']?")
BENIGN = re.compile(r'(creds|kv|secret|platform|apps|infra)[/.]|/|[a-z]+[._][a-z_]+$|[A-Z_]+$|[a-z_]+$')


def skipped(name):
    return any(fnmatch.fnmatch(name, p) for p in SKIP)


def copy(src, dst):
    if os.path.isdir(src):
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if not skipped(d)]
            for f in files:
                if skipped(f):
                    continue
                s = os.path.join(root, f)
                d = os.path.join(dst, os.path.relpath(s, src))
                os.makedirs(os.path.dirname(d), exist_ok=True)
                shutil.copy2(s, d)
    elif os.path.exists(src):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
    else:
        print('missing (skipped):', src)


def main():
    for sub in ('guide', 'guide-src', 'configs', 'datalake', 'docs', 'tools'):
        shutil.rmtree(os.path.join(DST, sub), ignore_errors=True)
    for s, d in MAP:
        copy(s, os.path.join(DST, d))
    hits = []
    for root, dirs, files in os.walk(DST):
        dirs[:] = [d for d in dirs if d != '.git']
        for f in files:
            p = os.path.join(root, f)
            try:
                text = open(p, encoding='utf-8').read()
            except (UnicodeDecodeError, OSError):
                continue
            for n, line in enumerate(text.splitlines(), 1):
                m = next((x for x in SECRET.finditer(line) if not BENIGN.match(VAL.split(x.group(0), 1)[-1])), None)
                if m:
                    hits.append((os.path.relpath(p, DST), n, 'pattern at col %d' % m.start()))
    for h in hits:
        print('SECRET? %s:%d  %s' % h)
    print('synced to', DST, '-', len(hits), 'secret-looking line(s)')
    sys.exit(1 if hits else 0)


if __name__ == '__main__':
    main()
