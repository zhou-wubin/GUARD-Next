"""Explicit SQLite catalog migration. No DROP, implicit bootstrap or executescript on live data."""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

from .catalog_pipeline import DATA, digest, ingest
from .data_engine import now

DDL = (DATA / 'catalog_v1.sql').read_text()
DIGEST = hashlib.sha256(DDL.encode()).hexdigest()
REQUIRED = {'articles','sources','editorial_entries','users','projects','settings'}


def schema(c):
    return dict(c.execute("SELECT name,sql FROM sqlite_master WHERE name GLOB 'de_*' OR name GLOB '*_de_*'"))


def migrated(c):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='de_migrations'").fetchone():
        return False
    if c.execute('SELECT version,digest FROM de_migrations').fetchall() != [(1,DIGEST)]:
        raise ValueError('unknown migration or changed checksum')
    return True


def validate(c):
    if c.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or c.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('database integrity or foreign key check failed')


def legacy_hash(c):
    # Only the count and aggregate fingerprint leave this function.
    sha = hashlib.sha256()
    tables = []
    for name,kind,ddl in c.execute("""SELECT name,type,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'
                                     AND name NOT GLOB 'de_*' AND name NOT GLOB '*_de_*' ORDER BY name"""):
        sha.update(repr((name,kind,ddl)).encode())
        if kind=='table':
            tables.append(name)
            safe = name.replace('"','""')
            for row in c.execute('SELECT * FROM "'+safe+'"'):
                sha.update(repr(row).encode())
    if not REQUIRED.issubset(tables):
        raise ValueError('not an existing GUARD database')
    return len(tables),sha.digest()


def install_schema(c):
    expected = sqlite3.connect(':memory:')
    try:
        expected.executescript(DDL)
        if not migrated(c):
            if schema(c):
                raise ValueError('unversioned catalog detected')
            statement = ''
            for line in DDL.splitlines(True):
                statement += line
                if sqlite3.complete_statement(statement):
                    c.execute(statement)
                    statement = ''
            if statement.strip():
                raise ValueError('incomplete migration')
            c.execute('INSERT INTO de_migrations VALUES (1,?,?)',(DIGEST,now().isoformat()))
        if schema(c) != schema(expected):
            raise ValueError('catalog schema drift')
    finally:
        expected.close()


def migrate(c, registry=None):
    if c.in_transaction:
        raise ValueError('requires a dedicated connection')
    c.execute('PRAGMA foreign_keys=ON')
    c.execute('BEGIN IMMEDIATE')
    try:
        validate(c)
        before = legacy_hash(c)
        install_schema(c)
        skipped = ingest(c,registry)
        validate(c)
        for sha,payload in c.execute("""SELECT s.sha256,p.payload FROM de_source_snapshots s
                                       LEFT JOIN de_snapshot_payloads p ON s.id=p.snapshot_id"""):
            if payload is None or digest(payload)!=sha:
                raise ValueError('invalid evidence digest')
        if legacy_hash(c) != before:
            raise ValueError('legacy data changed')
        summary = dict(legacy=before[0], version=1, skipped=skipped,
                       domains=dict(c.execute('SELECT kind,entities FROM de_domain_summary')),
                       review=dict(c.execute('SELECT review_status,count(*) FROM de_field_claims GROUP BY review_status')))
        if c.execute("SELECT count(*) FROM de_entities WHERE published=1").fetchone()[0]:
            raise ValueError('unexpected publication')
        if c.execute("""SELECT 1 FROM de_entities e WHERE NOT EXISTS
                        (SELECT 1 FROM de_field_claims a WHERE a.entity_id=e.id)""").fetchone():
            raise ValueError('missing provenance')
        c.commit()
        return summary
    except BaseException:
        c.rollback()
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('database',type=Path)
    parser.add_argument('--apply',action='store_true',required=True)
    args = parser.parse_args()
    c = sqlite3.connect(args.database.resolve(strict=True).as_uri()+'?mode=rw', uri=True, timeout=6)
    try:
        print(json.dumps(migrate(c),sort_keys=True))
    finally:
        c.close()


if __name__ == '__main__':
    main()
