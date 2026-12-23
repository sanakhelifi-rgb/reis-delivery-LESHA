#!/usr/bin/env python3
"""check-report-sql.py — execute every report's query and verify its declared fields.

    python check-report-sql.py "modules/kyc/generated/<CLIENT>/reports/*.jrxml"

WHY THIS EXISTS
A JRXML <field> that the SELECT does not return renders as a BLANK COLUMN. The
report runs, produces rows, and quietly omits data. Jasper raises nothing, and
validate-jrxml.sh cannot see it — it checks structure, not meaning. Only running
the query against the live schema catches it.

It also catches the other silent report failure: SQL that no longer matches the
schema at all. A report that cannot run is invisible until someone opens it.

Period parameters ($P{date_start} ...) are bound to literals so the query can be
planned; this checks the SELECT LIST, not the data.

Environment:
  DATABASE_URL  PostgreSQL connection string.

Exit: 0 all reports sound, 1 at least one problem.
"""
import glob
import os
import re
import sys

import psycopg2

PARAM = re.compile(r"\$P!?\{([^}]+)\}")


def bind(sql):
    """Replace $P{x} with a literal so the query can be planned.

    Dates are the only parameter type these reports use; anything else is bound
    as a string, which is enough to check the SELECT list.
    """
    def sub(m):
        name = m.group(1).lower()
        return "'2000-01-01'::date" if "date" in name else "''"
    return PARAM.sub(sub, sql)


def main(paths):
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    print(f"  {'report':36s} {'declared':>8s} {'in result':>9s}  status")
    problems = 0
    for f in paths:
        name = os.path.basename(f)
        text = open(f, encoding="utf-8").read()
        declared = re.findall(r'<field name="([^"]+)"', text)
        q = re.search(r"<queryString>\s*<!\[CDATA\[(.*?)\]\]>\s*</queryString>", text, re.S)
        if not q:
            print(f"  {name:36s} {len(declared):8d} {'-':>9s}  no queryString")
            continue
        cur = conn.cursor()
        try:
            cur.execute(f"SELECT * FROM ({bind(q.group(1))}) _q LIMIT 0")
            cols = {d[0] for d in cur.description}
            missing = [d for d in declared if d not in cols]
            if missing:
                problems += 1
                status = f"*** BLANK COLUMN(S): {missing}"
            else:
                status = "OK"
            print(f"  {name:36s} {len(declared):8d} {len(cols):9d}  {status}")
        except Exception as e:
            problems += 1
            conn.rollback()
            msg = str(e).strip().splitlines()[0]
            print(f"  {name:36s} {len(declared):8d} {'-':>9s}  SQL ERROR: {msg[:70]}")
        finally:
            conn.rollback()
            cur.close()
    conn.close()
    print(f"\n  {problems} report(s) with a problem")
    return problems


if __name__ == "__main__":
    args = sys.argv[1:]
    files = []
    for a in args:
        files += sorted(glob.glob(a)) if "*" in a else [a]
    sys.exit(1 if main(files) else 0)
