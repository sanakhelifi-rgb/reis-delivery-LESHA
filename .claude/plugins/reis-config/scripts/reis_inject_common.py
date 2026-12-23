#!/usr/bin/env python3
"""
REIS Injector — Shared Helpers
==============================
Common utilities shared by the per-part injector scripts
(inject-risk.py, inject-lov.py, inject-roles.py, ...).

These replace the monolithic config-loader.py with small, single-responsibility
injectors. Everything here is CLIENT-AGNOSTIC: no client codes, labels, or values
live in this file — injectors read them from CSV/TSV produced from an Olfa SFD.

Environment:
  DATABASE_URL  PostgreSQL connection string
                Default: postgresql://postgres:postgres@localhost:5432/kyc
"""

import csv
import os
import re
import sys
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

try:
    import psycopg2
    import psycopg2.errors
    from psycopg2 import sql as _sql
except ImportError:
    print("ERROR: psycopg2 not installed. Run: pip install psycopg2-binary")
    sys.exit(1)

# NO DEFAULT DB URL, deliberately. There used to be one
# ("postgresql://postgres:postgres@localhost:5432/kyc") and an unset DATABASE_URL
# silently aimed every injector at it. A delivery normally has more than one
# reachable database -- a demo sandbox and the real install -- and these scripts
# WRITE. A missing target must stop the run, not pick one.


def _redact(url):
    """Hide the password before a URL is ever printed."""
    # `[^/]*` is GREEDY on purpose: it runs to the LAST @ before the path, so a
    # password containing @ (entirely legal, and common) is masked in full rather
    # than leaving its tail in the clear. Userinfo goes wholesale -- the target
    # banner already names current_user, so nothing is lost.
    return re.sub(r"(://)[^/]*@", r"\1***@", url or "")


_ANNOUNCED = []


def describe_target(cur):
    """Name the database actually connected to, before anything is written.

    Every read-only tool here already printed this; the injectors did not, which
    is the wrong way round. A dry run and a real run against the WRONG database
    both look entirely plausible -- sane counts, sane diffs, and nothing in the
    output saying which install it was talking to.
    """
    cur.execute("SELECT current_database(), current_user, "
                "inet_server_addr()::text, inet_server_port()")
    db, usr, host, port = cur.fetchone()
    where = f"{host}:{port}" if host else "local socket"
    # Some injectors run several stages, each on its own cursor. Say it once --
    # a banner repeated five times is a banner people stop reading.
    if not _ANNOUNCED:
        print(f"  target: {db} as {usr} on {where}")
        _ANNOUNCED.append(db)
    return db


# ------------------------------------------------------------------
# Change classification — what a dry run MUST report
# ------------------------------------------------------------------
# A dry run that prints "12 inserted/updated, 0 skipped" is not a dry run: it
# reports how many CSV rows were read, not what would change. Found 2026-07-29
# by running /config:risk against a live install — the real answer was
# "0 insert, 2 UPDATE, 10 unchanged", and those 2 updates would have silently
# rewritten labels in a production install. Counts hide exactly the thing the
# consultant is being asked to approve.
#
# So: classify every row against what is live, and show the field-level diff.
# Use this in BOTH modes — in a dry run to preview, in a real run to report what
# actually happened.

def _same(old, new):
    """True when a live value and a desired value are equivalent.

    Deliberately tolerant, because CSV is all strings: 1 == 1.0 == '1.0', and
    None == '' (a blank cell is 'not specified', not 'set it to empty').
    Being strict here would report churn on every run and train the consultant
    to ignore the diff — which is worse than no diff at all.
    """
    # Blank is blank, in BOTH directions: NULL, '' and '   ' are the same absence
    # of a value. Treating '' -> None as a change made every run report cosmetic
    # churn, which is how a consultant learns to skim past the diff that matters.
    def _blank(v):
        return v is None or (isinstance(v, str) and v.strip() == "")
    if _blank(old) and _blank(new):
        return True
    if old is None or new is None:
        return False
    if isinstance(old, bool) or isinstance(new, bool):
        def _b(v):
            s = str(v).strip().lower()
            return s in ("true", "t", "1", "yes")
        return _b(old) == _b(new)
    if isinstance(old, (int, float, Decimal)):
        try:
            return abs(float(old) - float(str(new).strip())) < 1e-9
        except (TypeError, ValueError):
            return False
    return str(old).strip() == str(new).strip()


def classify(cur, table, key, desired):
    """Compare one desired row against the live row. No writes.

    key     : {column: value} identifying the row (all ANDed)
    desired : {column: value} the fields this injector would set

    Returns (action, changes) where action is 'insert' | 'update' | 'unchanged'
    and changes is [(column, live_value, desired_value)].

    Identifiers go through psycopg2.sql so a column name can never be spliced
    into SQL as text.
    """
    cols = list(desired)
    q = _sql.SQL("SELECT {} FROM {} WHERE {}").format(
        _sql.SQL(", ").join(map(_sql.Identifier, cols)),
        _sql.Identifier(table),
        _sql.SQL(" AND ").join(
            _sql.SQL("{} = %s").format(_sql.Identifier(k)) for k in key
        ),
    )
    cur.execute(q, tuple(key.values()))
    row = cur.fetchone()
    if row is None:
        return "insert", []
    changes = [
        (c, live, desired[c])
        for c, live in zip(cols, row)
        if not _same(live, desired[c])
    ]
    return ("update" if changes else "unchanged"), changes


class Changes:
    """Accumulates classifications for one table and renders an honest summary."""

    def __init__(self, label, show_max=25):
        self.label = label
        self.show_max = show_max
        self.insert = []      # [key_repr]
        self.update = []      # [(key_repr, [(col, old, new)])]
        self.unchanged = 0
        self.skipped = []     # [(key_repr, reason)]

    def add(self, key_repr, action, changes=None):
        if action == "insert":
            self.insert.append(key_repr)
        elif action == "update":
            self.update.append((key_repr, changes or []))
        else:
            self.unchanged += 1

    def skip(self, key_repr, reason):
        self.skipped.append((key_repr, reason))

    @property
    def touched(self):
        return len(self.insert) + len(self.update)

    def render(self, dry_run=False):
        """Print the diff. UPDATEs are shown field by field — an update to a live
        install is the one thing a consultant must see before approving."""
        verb = "would " if dry_run else ""
        print(f"    {self.label:16s} "
              f"{len(self.insert)} insert, {len(self.update)} update, "
              f"{self.unchanged} unchanged"
              + (f", {len(self.skipped)} skipped" if self.skipped else ""))

        for k in self.insert[:self.show_max]:
            print(f"      + {verb}create  {k}")
        if len(self.insert) > self.show_max:
            print(f"      + ... and {len(self.insert) - self.show_max} more inserts")

        for k, ch in self.update[:self.show_max]:
            print(f"      ~ {verb}update  {k}")
            for col, old, new in ch:
                print(f"          {col}: {old!r} -> {new!r}")
        if len(self.update) > self.show_max:
            print(f"      ~ ... and {len(self.update) - self.show_max} more updates")

        for k, why in self.skipped[:self.show_max]:
            print(f"      ! skipped {k}: {why}")
        if len(self.skipped) > self.show_max:
            print(f"      ! ... and {len(self.skipped) - self.show_max} more skipped")

        if dry_run and self.update:
            print(f"      NOTE: {len(self.update)} row(s) already exist and WOULD BE "
                  f"CHANGED on the live install. Read the field diffs above before "
                  f"approving.")


def get_db_url(explicit=None):
    """Resolve the DB URL: explicit arg > DATABASE_URL. No fallback -- see above."""
    url = explicit or os.environ.get("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL is not set, and there is no default target.\n"
              "  Set it to the REIS database you mean to write to -- in\n"
              "  .claude/settings.local.json (never committed), or this shell.\n"
              "  A delivery usually has more than one reachable database; these\n"
              "  scripts write, so the target is never guessed.")
        sys.exit(2)
    return url


# ------------------------------------------------------------------
# Data readers
# ------------------------------------------------------------------

# newline="" is REQUIRED by the csv module, not optional tidiness. Without it
# Python's universal-newline translation rewrites CRLF to LF *inside quoted
# fields*, so a multi-line value — a DSL rule body, a JRXML fragment, any
# formula authored in the REIS UI — comes back subtly different from what is on
# disk. The injector then reports a change and rewrites a rule a human wrote,
# for a line-ending difference nobody made. Verified 2026-08-20: a UI-authored
# assignment rule round-tripped CRLF -> LF and showed as a pending update.
def read_csv(filepath):
    with open(filepath, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read_tsv(filepath):
    with open(filepath, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def read_data(filepath):
    """Read CSV or TSV based on extension."""
    filepath = Path(filepath)
    return read_tsv(filepath) if filepath.suffix == ".tsv" else read_csv(filepath)


def find_file(directory, candidates):
    """Return the first existing file in `directory` matching a candidate name.

    `candidates` is a list of accepted basenames (with or without a numeric
    prefix like '01-'). Matches are prefix/suffix tolerant so both
    'risk-levels.csv' and '01-risk-levels.csv' resolve."""
    directory = Path(directory)
    for cand in candidates:
        stem = Path(cand).stem
        for f in sorted(directory.glob("*")):
            if not f.is_file():
                continue
            name = f.stem
            if name[0].isdigit() and "-" in name:
                name = name.split("-", 1)[1]
            if name == stem or f.name == cand:
                return f
    return None


# ------------------------------------------------------------------
# DB helpers
# ------------------------------------------------------------------

def sync_identity(cur, table, column="id"):
    """Advance an IDENTITY/serial sequence past the rows already in the table.

    WHY THIS IS NEEDED ON A SEEDED INSTALL
    REIS ships seed data inserted with EXPLICIT ids, which does not advance the
    identity sequence behind the column. `report` arrives with 15 rows and its
    sequence still at 2, so the first honest INSERT — one that lets the identity
    allocate — collides on a primary key that has existed since installation.
    The failure looks like a bug in the injector and is a property of the seed.

    It is not specific to `report`: any seeded identity table behaves this way,
    which is why this lives here rather than in one injector.

    Idempotent, and a no-op when the column is not backed by a sequence.
    Returns the value the sequence was set to, or None if there is nothing to
    sync.
    """
    cur.execute("SELECT pg_get_serial_sequence(%s, %s)", (table, column))
    row = cur.fetchone()
    seq = row[0] if row else None
    if not seq:
        return None
    cur.execute(f"SELECT COALESCE(MAX({column}), 0) FROM {table}")
    high = cur.fetchone()[0] or 0
    cur.execute("SELECT last_value, is_called FROM " + seq)
    last, called = cur.fetchone()
    current = last if called else last - 1
    if current >= high:
        return None
    cur.execute("SELECT setval(%s, %s, true)", (seq, high))
    print(f"  note: {table}.{column} sequence was at {current} with rows up to "
          f"{high} (seeded rows carry explicit ids) — advanced to {high}")
    return high


def exists(cur, table, condition, params):
    """True if at least one row matches `condition` in `table`."""
    cur.execute(f"SELECT 1 FROM {table} WHERE {condition} LIMIT 1", params)
    return cur.fetchone() is not None


@contextmanager
def db_cursor(db_url=None, dry_run=False):
    """Yield a cursor inside a transaction.

    On clean exit: commit (or rollback if dry_run). On exception: rollback and
    re-raise. Connection errors are translated to a friendly message + exit."""
    url = get_db_url(db_url)
    try:
        conn = psycopg2.connect(url, connect_timeout=10)
    except psycopg2.OperationalError as e:
        msg = str(e).strip()
        hint = ("Check PostgreSQL is running and DATABASE_URL is correct."
                if ("could not connect" in msg or "Connection refused" in msg)
                else "Check credentials / database name in DATABASE_URL.")
        # The driver's own message can echo the connection string back, so it goes
        # through the same scrub. A password containing a RAW '@' can still leave a
        # fragment in the driver text -- libpq mis-parses the authority before we ever
        # see it. Percent-encode the password (%40) and that goes away.
        print(f"ERROR: cannot connect to database. {hint}\n"
              f"  DATABASE_URL={_redact(url)}\n  Detail: {_redact(msg)}")
        sys.exit(2)

    conn.autocommit = False
    cur = conn.cursor()
    # Announce the target HERE, not in run_steps: four injectors drive the cursor
    # directly and would otherwise write without ever naming the database.
    first = not _ANNOUNCED
    describe_target(cur)
    if first:
        print("  mode  : " + ("DRY RUN -- rolled back, nothing is written"
                              if dry_run else "LIVE -- changes will be committed"))
    try:
        yield cur
        conn.rollback() if dry_run else conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def run_steps(steps, db_url=None, dry_run=False):
    """Execute a list of (label, handler, rows) in ONE transaction, in order.

    handler signature: handler(cur, rows, dry_run) -> (to_apply, not_applied).

    `not_applied` means different things across handler generations, which is why
    the printed wording below is deliberately neutral:
      - Changes-based handlers  -> rows already matching the install (UNCHANGED)
      - older handlers          -> rows skipped, usually an unresolvable reference
    Both are "this row will not be written". A handler using `Changes` renders its
    own field-level diff first; this line is only the roll-up.

    Order matters for FK resolution (e.g. levels + entities before values).
    Returns the total (to_apply, not_applied)."""
    total_ins = total_skip = 0
    with db_cursor(db_url, dry_run) as cur:
        for label, handler, rows in steps:
            ins, skip = handler(cur, rows, dry_run)
            total_ins += ins
            total_skip += skip
            print(f"  {label:<16} {ins} to apply, {skip} unchanged ({len(rows)} rows)")
    return total_ins, total_skip


def parse_flags(argv):
    """Strip and return (--dry-run, --reset) flags; return (args, dry_run, reset)."""
    dry_run = "--dry-run" in argv
    reset = "--reset" in argv
    args = [a for a in argv if a not in ("--dry-run", "--reset")]
    return args, dry_run, reset
