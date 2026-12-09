#!/usr/bin/env python3
"""Draft data-only Open WebUI migration. Run only against a SQLite BACKUP and staging PG.

Requires psycopg 3. DATABASE_URL/PG_DSN contains the target DSN; never log it.
Default is dry-run. --apply requires explicit acknowledgement and a disposable target.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

import psycopg
from psycopg import sql
from psycopg.types.json import Json, Jsonb


class SafeMigrationError(RuntimeError):
    """Metadata-only failure safe to display; never include row values or DSNs."""


def ident(name):
    return sql.Identifier(name)


def canon(value):
    if isinstance(value, memoryview):
        value = bytes(value)
    if isinstance(value, bytes):
        return {"bytea_sha256": hashlib.sha256(value).hexdigest(), "size": len(value)}
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, str):
        return value
    return value


def digest_row(values):
    return hashlib.sha256(json.dumps([canon(v) for v in values], sort_keys=True,
                                    ensure_ascii=False, separators=(",", ":"),
                                    default=str).encode("utf-8")).digest()


def fold(state, row_hash):
    # Order-independent checksum; includes each full row, even when a table lacks a PK.
    return (state + int.from_bytes(row_hash, "big")) % (1 << 256)


def pg_columns(cur, table):
    cur.execute("""SELECT column_name, data_type, is_nullable, column_default,
                       is_identity, udt_name
                FROM information_schema.columns
                WHERE table_schema='public' AND table_name=%s
                ORDER BY ordinal_position""", (table,))
    return {r[0]: r[1:] for r in cur.fetchall()}


def convert(value, info, table, column, args):
    typ, nullable, default, identity, udt = info
    if value is None:
        if nullable == "NO" and default is None and identity == "NO":
            raise SafeMigrationError(f"NULL in required {table}.{column}")
        return None, ("sql-null", None) if typ in ("json", "jsonb") else None
    if table == "file" and column == "path" and args.storage_mode == "nfs":
        if not isinstance(value, str) or not value.startswith(args.local_upload_prefix.rstrip("/") + "/"):
            raise SafeMigrationError("file.path outside expected NFS upload mount")
    if table == "file" and column == "path" and args.storage_mode == "s3":
        if not isinstance(value, str):
            raise SafeMigrationError("file.path is not text")
        if value.startswith("s3://"):
            expected = f"s3://{args.s3_bucket}/"
            if not value.startswith(expected):
                raise SafeMigrationError("file.path points at a different S3 bucket")
        else:
            if not value.startswith(args.local_upload_prefix.rstrip("/") + "/"):
                raise SafeMigrationError("file.path outside expected upload directory; inspect backup before applying")
            filename = value.rsplit("/", 1)[-1]
            key = "/".join(p for p in (args.s3_prefix.strip("/"), filename) if p)
            value = f"s3://{args.s3_bucket}/{key}"
    if typ == "boolean":
        if value not in (0, 1, False, True, "0", "1"):
            raise SafeMigrationError(f"Invalid boolean in {table}.{column}")
        value = bool(int(value))
    elif typ in ("json", "jsonb"):
        if isinstance(value, str):
            value = json.loads(value)
        # Keep JSON null distinct from SQL NULL even though psycopg reads both as None.
        return (Jsonb(value) if typ == "jsonb" else Json(value)), ("json", value)
    elif typ == "bytea":
        value = bytes(value)
    elif typ.startswith("timestamp"):
        if isinstance(value, (int, float)):
            value = dt.datetime.fromtimestamp(value, tz=dt.timezone.utc)
            if typ == "timestamp without time zone":
                value = value.replace(tzinfo=None)
        elif isinstance(value, str):
            value = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
            if typ == "timestamp without time zone" and value.tzinfo:
                value = value.astimezone(dt.timezone.utc).replace(tzinfo=None)
    elif typ in ("integer", "bigint", "smallint"):
        value = int(value)
    elif typ in ("real", "double precision", "numeric", "decimal"):
        value = float(value)
    elif isinstance(value, str) and "\x00" in value:
        raise SafeMigrationError(f"NUL in {table}.{column}; review source; no silent stripping")
    return value, value


def topo(tables, deps):
    pending = {t: set(deps[t]) & set(tables) for t in tables}
    order = []
    while pending:
        ready = sorted(t for t, d in pending.items() if not d)
        if not ready:
            raise SafeMigrationError(f"FK cycle: {sorted(pending)}; manual plan required")
        order.extend(ready)
        for t in ready:
            del pending[t]
        for d in pending.values():
            d.difference_update(ready)
    return order


def ordered_self_rows(source, table, refs):
    """Yield self-FK parents before children without buffering full row payloads."""
    if len(refs) != 1:
        raise SafeMigrationError(f"{table}: expected one single-column self FK; inspect schema")
    parent_col, key_col = refs[0]
    qtable = '"' + table.replace('"', '""') + '"'
    qkey = '"' + key_col.replace('"', '""') + '"'
    qparent = '"' + parent_col.replace('"', '""') + '"'
    relations = source.execute(f"SELECT {qkey}, {qparent} FROM {qtable}").fetchall()
    parents = {key: parent for key, parent in relations}
    if len(parents) != len(relations) or None in parents:
        raise SafeMigrationError(f"{table}: self FK key is not unique/non-null")
    state, ordered = {}, []

    def visit(key):
        if state.get(key) == 1:
            raise SafeMigrationError(f"{table}: self FK cycle")
        if state.get(key) == 2:
            return
        state[key] = 1
        parent = parents[key]
        if parent is not None:
            if parent not in parents:
                raise SafeMigrationError(f"{table}: missing self FK parent")
            visit(parent)
        state[key] = 2
        ordered.append(key)

    for key in parents:
        visit(key)
    for key in ordered:
        row = source.execute(f"SELECT * FROM {qtable} WHERE {qkey}=?", (key,)).fetchone()
        if row is None:
            raise SafeMigrationError(f"{table}: self FK row disappeared from snapshot")
        yield row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("snapshot", type=Path, help="consistent SQLite backup; NEVER live webui.db")
    p.add_argument("--apply", action="store_true", help="write to disposable bootstrapped PostgreSQL")
    p.add_argument("--confirm-disposable-target", action="store_true")
    p.add_argument("--batch-size", type=int, default=100)
    p.add_argument("--s3-bucket", help="rewrite file.path after objects have been copied and verified")
    p.add_argument("--s3-prefix", default="")
    p.add_argument("--storage-mode", choices=("s3", "nfs"), default="s3",
                   help="nfs preserves file.path; mount the same upload path on both app nodes")
    p.add_argument("--local-upload-prefix", default="/app/backend/data/uploads")
    args = p.parse_args()
    if args.apply and not args.confirm_disposable_target:
        p.error("--apply requires --confirm-disposable-target")
    if args.batch_size < 1:
        p.error("batch size must be positive")
    if args.storage_mode == "s3" and not args.s3_bucket:
        p.error("--s3-bucket is required for dry run and apply in s3 mode")
    if args.storage_mode == "nfs" and args.s3_bucket:
        p.error("--s3-bucket is incompatible with nfs mode")
    dsn = os.environ.get("PG_DSN") or os.environ.get("DATABASE_URL")
    if not dsn:
        p.error("set PG_DSN or DATABASE_URL")
    snap_path = args.snapshot.resolve(strict=True)
    normalized_path = snap_path.as_posix().lower()
    for root in ("/var/lib/open-webui", "/app/backend/data"):
        if normalized_path == root or normalized_path.startswith(root + "/"):
            p.error("refusing snapshot inside live application directory")
    for suffix in ("-wal", "-shm", "-journal"):
        if Path(str(snap_path) + suffix).exists():
            p.error("refusing snapshot with WAL/SHM/journal sidecar")
    source = sqlite3.connect(f"file:{quote(str(snap_path), safe='/:')}?mode=ro&immutable=1", uri=True)
    source.row_factory = sqlite3.Row
    source.execute("PRAGMA query_only=ON")
    integrity = source.execute("PRAGMA quick_check").fetchone()[0]
    if integrity != "ok":
        raise SafeMigrationError("SQLite backup quick_check failed")
    fk_errors = source.execute("PRAGMA foreign_key_check").fetchall()
    if fk_errors:
        raise SafeMigrationError(f"SQLite backup has {len(fk_errors)} FK violations; resolve before migration")
    source_tables = {r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    source_tables.discard("alembic_version")  # target bootstrap owns its migration revision
    with psycopg.connect(dsn) as pg:
        with pg.cursor() as cur:
            cur.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")
            target_tables = {r[0] for r in cur.fetchall()}
            missing = source_tables - target_tables
            if "config_old" in missing:
                old_count = source.execute('SELECT count(*) FROM "config_old"').fetchone()[0]
                if old_count == 0:
                    source_tables.remove("config_old")
                    missing.remove("config_old")
                    print("config_old: skipped empty retired table")
            if missing:
                raise SafeMigrationError(f"Tables absent from bootstrapped target: {sorted(missing)}")
            extra = target_tables - source_tables - {"alembic_version"}
            for table in sorted(extra):
                cur.execute(sql.SQL("SELECT count(*) FROM {}").format(ident(table)))
                if cur.fetchone()[0]:
                    raise SafeMigrationError(f"Target-only table {table} has data; review schema/version")
            cur.execute("""SELECT tc.table_name, ccu.table_name FROM information_schema.table_constraints tc
                         JOIN information_schema.constraint_column_usage ccu ON ccu.constraint_name=tc.constraint_name
                         AND ccu.constraint_schema=tc.constraint_schema
                         WHERE tc.constraint_schema='public' AND tc.constraint_type='FOREIGN KEY'""")
            deps = defaultdict(set)
            for child, parent in cur.fetchall():
                if child != parent:
                    deps[child].add(parent)
            cur.execute("""SELECT rel.relname, child.attname, parent.attname
                         FROM pg_constraint c
                         JOIN pg_class rel ON rel.oid=c.conrelid
                         JOIN pg_namespace n ON n.oid=rel.relnamespace
                         JOIN pg_attribute child ON child.attrelid=c.conrelid AND child.attnum=c.conkey[1]
                         JOIN pg_attribute parent ON parent.attrelid=c.confrelid AND parent.attnum=c.confkey[1]
                         WHERE c.contype='f' AND c.conrelid=c.confrelid
                           AND n.nspname='public' AND array_length(c.conkey, 1)=1""")
            self_refs = defaultdict(list)
            for table, child_col, parent_col in cur.fetchall():
                self_refs[table].append((child_col, parent_col))
            order = topo(source_tables, deps)
            print("mode:", "APPLY" if args.apply else "DRY RUN")
            if args.apply:
                # Bootstrapping may seed config. Clear only source-matched tables in reverse FK order.
                for table in reversed(order):
                    cur.execute(sql.SQL("DELETE FROM {}").format(ident(table)))
            failures = []
            for table in order:
                pgcols = pg_columns(cur, table)
                src_cols = [r[1] for r in source.execute(f'PRAGMA table_info("{table}")')]
                absent = set(src_cols) - set(pgcols)
                if absent:
                    raise SafeMigrationError(f"Missing target columns in {table}: {sorted(absent)}")
                cols = src_cols
                quoted_src = '"' + table.replace('"', '""') + '"'
                src_count = source.execute(f"SELECT count(*) FROM {quoted_src}").fetchone()[0]
                cur.execute(sql.SQL("SELECT count(*) FROM {}").format(ident(table)))
                initial_target = cur.fetchone()[0]
                src_hash = 0
                inserted = 0
                cursor = (ordered_self_rows(source, table, self_refs[table]) if self_refs[table]
                          else source.execute(f"SELECT * FROM {quoted_src}"))
                statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                    ident(table), sql.SQL(",").join(map(ident, cols)),
                    sql.SQL(",").join(sql.Placeholder() for _ in cols))
                batch_size = min(args.batch_size, 1 if table == "chat" else 25) if table in ("chat", "chat_message") else args.batch_size
                while True:
                    if self_refs[table]:
                        from itertools import islice
                        batch = list(islice(cursor, batch_size))
                    else:
                        batch = cursor.fetchmany(batch_size)
                    if not batch:
                        break
                    rows = []
                    for row in batch:
                        adapted, normalized = [], []
                        for col in cols:
                            a, n = convert(row[col], pgcols[col], table, col, args)
                            adapted.append(a)
                            normalized.append(n)
                        rows.append(adapted)
                        src_hash = fold(src_hash, digest_row(normalized))
                    if args.apply:
                        # Phase 4 rehearsal fix (2026-11-24): NOT executemany. psycopg 3.1.17 (Ubuntu 24.04
                        # python3-psycopg on owui-db) runs executemany in PIPELINE mode, and with multi-MB `chat`
                        # rows it hung in _pipeline.__exit__ -> wait_poll while the server sat "idle in transaction"
                        # (ClientRead) until idle_in_transaction_session_timeout=5min killed it (OperationalError,
                        # rolled back, 0 rows). One plain execute per row = no pipeline, same single transaction.
                        for adapted_row in rows:
                            cur.execute(statement, adapted_row)
                        inserted += len(rows)
                print(f"{table}: source={src_count} target_before={initial_target} planned_hash={src_hash:064x}")
                if args.apply:
                    json_cols = [col for col in cols if pgcols[col][0] in ("json", "jsonb")]
                    selected = [ident(col) for col in cols] + [sql.SQL("{} IS NULL").format(ident(col)) for col in json_cols]
                    target_hash, count = 0, 0
                    with pg.cursor(name="verify_rows") as vcur:
                        vcur.itersize = batch_size
                        vcur.execute(sql.SQL("SELECT {} FROM {}").format(sql.SQL(",").join(selected), ident(table)))
                        for row in vcur:
                            null_flags = dict(zip(json_cols, row[len(cols):]))
                            normalized = []
                            for v, col in zip(row[:len(cols)], cols):
                                if col in null_flags:
                                    v = ("sql-null", None) if null_flags[col] else ("json", v)
                                normalized.append(v)
                            target_hash = fold(target_hash, digest_row(normalized))
                            count += 1
                    if count != src_count or target_hash != src_hash or inserted != src_count:
                        failures.append(table)
                    print(f"  target_after={count} verified_hash={target_hash:064x} match={table not in failures}")
            if failures:
                raise SafeMigrationError(f"Count/hash mismatch: {failures}; transaction rolled back")
            if args.apply:
                # Advance serial/identity sequences from preserved numeric IDs.
                cur.execute("""SELECT table_name, column_name FROM information_schema.columns
                             WHERE table_schema='public' AND (column_default LIKE 'nextval(%' OR is_identity='YES')""")
                for table, col in cur.fetchall():
                    cur.execute("SELECT pg_get_serial_sequence(%s,%s)", (f'public."{table}"', col))
                    sequence = cur.fetchone()[0]
                    if sequence:
                        cur.execute(sql.SQL("SELECT max({}) FROM {}").format(ident(col), ident(table)))
                        maximum = cur.fetchone()[0]
                        if maximum is not None:
                            cur.execute("SELECT setval(%s,%s,true)", (sequence, maximum))
                pg.commit()
                print("Committed verified target")
            else:
                pg.rollback()
                print("Dry run complete; target untouched")


if __name__ == "__main__":
    try:
        main()
    except SafeMigrationError as exc:
        print(f"Migration stopped: {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        # Never print DSN, row contents, or psycopg exception details (may contain secrets).
        print(f"Migration stopped: {type(exc).__name__}. Review staging logs privately.", file=sys.stderr)
        sys.exit(1)
