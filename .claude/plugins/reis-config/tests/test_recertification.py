"""Recertification frequencies reach the customers of their risk level.

  REIS_TEST_DATABASE_URL=postgresql://... python3 -m unittest tests/test_recertification.py

The database tests need the REIS tables and write only inside a transaction that is rolled back. They are
skipped without REIS_TEST_DATABASE_URL: DATABASE_URL is never used, because it may name a client's install.
"""
import contextlib
import csv
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
URL = os.environ.get("REIS_TEST_DATABASE_URL")


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Emitter(unittest.TestCase):
    def emit(self, **rule):
        data = {"recertification": [{"code": "T1", "period_months": 12, **rule}]}
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            _, warnings = load("sfd_to_csv").emit_workflows(data, Path(tmp))
            with open(Path(tmp) / "csv/08-recertification.csv", encoding="utf-8-sig", newline="") as f:
                return list(csv.DictReader(f)), warnings

    def test_each_row_names_its_risk_level(self):
        rows, _ = self.emit(risk_level="T_HIGH")
        self.assertEqual([(r["name"], r["risk_level"]) for r in rows], [("T1_PP", "T_HIGH"), ("T1_PM", "T_HIGH")])

    def test_a_rule_without_a_level_is_reported(self):
        rows, warnings = self.emit(risk_level=None)
        self.assertEqual(rows[0]["risk_level"], "")
        self.assertTrue(any("names no risk level" in w for w in warnings))


@unittest.skipUnless(URL, "REIS_TEST_DATABASE_URL not set")
class Injector(unittest.TestCase):
    def setUp(self):
        import psycopg2
        conn = psycopg2.connect(URL)
        self.addCleanup(conn.close)
        self.addCleanup(conn.rollback)
        self.cur = conn.cursor()
        for name in ("T_LOW", "T_HIGH"):
            self.cur.execute("INSERT INTO risk_level (created_on, label, name) VALUES (now(), %s, %s)", (name, name))
        self.inject = load("inject-recertification").inject_recertification

    def row(self, name="T1_PP", **extra):
        return {"name": name, "periodic_recertification": "12", "client_type": "1", **extra}

    def run_it(self, *rows, dry_run=False):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            result = self.inject(self.cur, list(rows), dry_run=dry_run)
        return result, out.getvalue()

    def links(self, name="T1_PP"):
        self.cur.execute("""SELECT l.name FROM recertification_frequency f
                            JOIN recertification_frequency_risk_levels x ON x.recertification_frequency_id = f.id
                            JOIN risk_level l ON l.id = x.risk_levels_id WHERE f.name = %s ORDER BY 1""", (name,))
        return [r[0] for r in self.cur.fetchall()]

    def unlinked(self):
        self.cur.execute((ROOT / "checks/recertification-links.sql").read_text(encoding="utf-8"))
        return [r[0] for r in self.cur.fetchall() if r[0].startswith("T1")]

    def test_a_new_frequency_is_linked(self):
        self.run_it(self.row(risk_level="T_HIGH"))
        self.assertEqual((self.links(), self.unlinked()), (["T_HIGH"], []))

    def test_several_levels_and_the_older_column_name(self):
        self.run_it(self.row(risk_levels="T_HIGH; T_LOW"))
        self.assertEqual(self.links(), ["T_HIGH", "T_LOW"])

    def test_links_become_exactly_the_csv(self):
        self.run_it(self.row(risk_level="T_LOW"))
        self.run_it(self.row(risk_level="T_HIGH"))
        self.assertEqual(self.links(), ["T_HIGH"])

    def test_unknown_level_stops_before_any_write(self):
        with self.assertRaises(SystemExit) as stop:
            self.run_it(self.row("T1_OK", risk_level="T_HIGH"), self.row(risk_level="T_NONE"))
        self.assertIn("'T_NONE' does not exist", str(stop.exception))
        self.cur.execute("SELECT count(*) FROM recertification_frequency WHERE name LIKE 'T1%'")
        self.assertEqual(self.cur.fetchone()[0], 0)

    def stops(self, *rows):
        with self.assertRaises(SystemExit) as stop:
            self.run_it(*rows)
        return str(stop.exception)

    def by_hand(self, name, level=None, segment=False, enabled=True):
        """A frequency made in the REIS screens, for client type 1."""
        self.cur.execute("""INSERT INTO recertification_frequency (name, created_on, first_recertification,
            periodic_recertification, reconciliation_time, client_type, is_enabled)
            VALUES (%s, now(), 0, 12, 1, 1, %s) RETURNING id""", (name, enabled))
        fid = self.cur.fetchone()[0]
        if level:
            self.cur.execute("INSERT INTO recertification_frequency_risk_levels (recertification_frequency_id, "
                             "risk_levels_id) SELECT %s, id FROM risk_level WHERE name = %s", (fid, level))
        if segment:
            self.cur.execute("SET LOCAL session_replication_role = replica")      # no client_segment row needed
            self.cur.execute("INSERT INTO recertification_frequency_client_segments "
                             "(recertification_frequency_id, client_segments_id) VALUES (%s, 1)", (fid,))
            self.cur.execute("SET LOCAL session_replication_role = DEFAULT")

    def test_a_frequency_for_nobody_stops_the_run(self):
        self.assertIn("NO customer", self.stops(self.row()))
        self.assertIn("NO customer", self.stops(self.row(risk_level="")))
        self.by_hand("T1_PP")
        self.assertEqual(self.unlinked(), ["T1_PP"])
        self.assertIn("NO customer", self.stops(self.row()))

    def test_a_repeated_name_stops_the_run(self):
        for client_type in ("1", "2"):
            again = self.row(risk_level="T_LOW", client_type=client_type)
            self.assertIn("'T1_PP' appears 2 times", self.stops(self.row(risk_level="T_HIGH"), again))

    def test_dry_run_shows_a_disabled_frequency_coming_back(self):
        self.run_it(self.row(risk_level="T_HIGH"))
        self.cur.execute("UPDATE recertification_frequency SET is_enabled = false WHERE name = 'T1_PP'")
        (touched, _), out = self.run_it(self.row(risk_level="T_HIGH"), dry_run=True)
        self.assertEqual(touched, 1)
        self.assertIn("is_enabled: False -> True", out)

    def test_a_frequency_on_client_segments_needs_no_level(self):
        self.by_hand("T1_PP", segment=True)
        self.run_it(self.row())
        self.assertEqual(self.links(), [])

    def test_two_frequencies_for_the_same_customers_stop_the_run(self):
        a, b = self.row("T1_A", risk_level="T_HIGH"), self.row("T1_B", risk_level="T_LOW;T_HIGH")
        self.assertIn("T1_A, T1_B", self.stops(a, b))
        self.run_it(a, {**b, "client_type": "2"})

    def test_a_live_frequency_left_out_of_the_csv_counts_unless_disabled(self):
        self.by_hand("T1_OFF", "T_HIGH", enabled=False)
        self.by_hand("T1_SEG", "T_HIGH", segment=True)
        self.run_it(self.row(risk_level="T_HIGH"))
        self.by_hand("T1_OLD", "T_LOW")
        self.assertIn("T1_NEW, T1_OLD", self.stops(self.row("T1_NEW", risk_level="T_LOW")))

    def test_no_level_keeps_the_links_made_by_hand(self):
        self.run_it(self.row(risk_level="T_HIGH"))
        _, out = self.run_it(self.row(risk_level=""))
        self.assertEqual(self.links(), ["T_HIGH"])
        self.assertIn("Links in REIS: T_HIGH", out)

    def test_dry_run_shows_a_link_change_and_writes_nothing(self):
        self.run_it(self.row(risk_level="T_LOW"))
        (touched, _), out = self.run_it(self.row(risk_level="T_HIGH"), dry_run=True)
        self.assertEqual((touched, self.links()), (1, ["T_LOW"]))
        self.assertIn("risk levels: 'T_LOW' -> 'T_HIGH'", out)
        self.assertEqual(self.run_it(self.row(risk_level="T_LOW"), dry_run=True)[0], (0, 1))

    def test_dry_run_names_an_unknown_level(self):
        _, out = self.run_it(self.row(risk_level="T_NONE"), dry_run=True)
        self.assertIn("'T_NONE' does not exist", out)


if __name__ == "__main__":
    unittest.main()
