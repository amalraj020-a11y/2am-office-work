import shutil
import unittest

from amala.outreach import db as dbm
from tests.test_outreach_core import start_postgres


def legacy_v1(conn_db):
    """A database created by the first release: schema without schema_migrations, with a row in it."""
    for stmt in dbm.MIGRATIONS[0][1]:
        conn_db.execute(stmt)
    conn_db.execute("INSERT INTO meta(k,v) VALUES(?,?)", ("keep", '"me"'))


class MigrationTests(unittest.TestCase):
    def check(self, d):
        legacy_v1(d)
        self.assertEqual(d.schema_version(), 0)
        self.assertEqual(d.migrate(), [1, 2])               # upgrades a legacy database in place
        self.assertEqual(d.one("SELECT v FROM meta WHERE k=?", ("keep",))["v"], '"me"')   # data preserved
        self.assertEqual(d.schema_version(), 2)
        self.assertEqual(d.migrate(), [])                   # idempotent
        d.init_schema(); self.assertEqual(d.schema_version(), 2)

    def test_sqlite_upgrade_and_idempotence(self):
        self.check(dbm.connect("sqlite::memory:"))

    def test_fresh_database_gets_all_versions(self):
        d = dbm.connect("sqlite::memory:"); d.init_schema(); self.assertEqual(d.schema_version(), len(dbm.MIGRATIONS))

    def test_postgres_upgrade_and_idempotence(self):
        try:
            import pg8000  # noqa: F401
        except ImportError:
            self.skipTest("pg8000 missing")
        pg = start_postgres()
        if not pg:
            self.skipTest("no local PostgreSQL")
        d, bindir, port, run = pg
        try:
            self.check(dbm.connect(f"postgresql://postgres@127.0.0.1:{port}/postgres?sslmode=disable"))
        finally:
            run(str(bindir / "pg_ctl"), "-D", str(d / "data"), "-m", "immediate", "stop"); shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
