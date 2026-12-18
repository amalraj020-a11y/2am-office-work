import io
import json
import unittest
import urllib.parse
import zipfile

import openpyxl
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from amala import excel_log as X

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
SA = json.dumps({"client_email": "amala@proj.iam.gserviceaccount.com", "private_key": KEY})
ENV = {"GOOGLE_SERVICE_ACCOUNT_JSON": SA, "AMALA_WORKBOOK_FILE_ID": "FILE123"}


def job(key="localweb_am:2026-12-18", status="COMPLETED", summary="5 discovered, 3 demos built"):
    return {"job_key": key, "department": key.split(":")[0], "status": status, "scheduled_at": "2026-12-18T04:30:00+00:00", "finished_at": "2026-12-18T04:40:00+00:00",
            "commit_url": "https://github.com/x/y/commit/abc", "result": json.dumps({"summary": summary, "prototypes": 3, "emails_attempted": 0, "accepted": 0})}


class FakeResp:
    def __init__(self, b): self.b = b
    def read(self): return self.b
    def __enter__(self): return self
    def __exit__(self, *a): pass


class FakeGoogle:
    def __init__(self, mime, xlsx=None, sheets=None):
        self.mime, self.xlsx, self.calls, self.values = mime, xlsx, [], {}
        self.sheets = sheets if sheets is not None else ["Sheet1"]; self.mod = "t1"

    def __call__(self, req, timeout=0):
        url, method = req.full_url, req.get_method(); body = req.data
        self.calls.append((method, url))
        if "oauth2.googleapis.com/token" in url:
            return FakeResp(json.dumps({"access_token": "tok"}).encode())
        if "alt=media" in url:
            return FakeResp(self.xlsx)
        if "upload/drive/v3/files/FILE123" in url:
            self.xlsx = body; self.mod = "t2"; return FakeResp(b"{}")
        if "fields=modifiedTime" in url:
            return FakeResp(json.dumps({"modifiedTime": self.mod}).encode())
        if "fields=mimeType" in url:
            return FakeResp(json.dumps({"mimeType": self.mime}).encode())
        if "fields=sheets.properties.title" in url:
            return FakeResp(json.dumps({"sheets": [{"properties": {"title": s}} for s in self.sheets]}).encode())
        if url.endswith(":batchUpdate"):
            self.sheets.append(json.loads(body)["requests"][0]["addSheet"]["properties"]["title"]); return FakeResp(b"{}")
        if ":append" in url:
            self.values.setdefault("rows", []).extend(json.loads(body)["values"]); return FakeResp(b"{}")
        if "/values/" in url:
            rows = self.values.get("rows", [])
            return FakeResp(json.dumps({"values": [[r[0]] for r in rows]} if rows else {}).encode())
        raise AssertionError(f"unexpected call {method} {url}")


def workbook(extra_parts=False):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Sheet1"; ws.append(["my", "existing", "data"])
    b = io.BytesIO(); wb.save(b); data = b.getvalue()
    if extra_parts:
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(data)) as zi, zipfile.ZipFile(out, "w") as zo:
            for n in zi.namelist(): zo.writestr(n, zi.read(n))
            zo.writestr("xl/charts/chart1.xml", "<c/>")
        data = out.getvalue()
    return data


class ExcelTests(unittest.TestCase):
    def test_not_configured(self):
        with self.assertRaises(X.NotConfigured): X.sync({}, [job()])
        with self.assertRaises(X.NotConfigured): X.sync({"GOOGLE_SERVICE_ACCOUNT_JSON": SA}, [job()])

    def test_google_sheet_append_is_idempotent_and_creates_tab_in_same_workbook(self):
        g = FakeGoogle(X.GSHEET)
        r1 = X.sync(ENV, [job(), job("report_am:2026-12-18", "PARTIALLY_COMPLETED")], opener=g)
        self.assertEqual((r1["kind"], r1["written"]), ("google_sheet", 2)); self.assertIn("Amala Log", g.sheets)
        self.assertEqual(g.values["rows"][0], X.HEADER); self.assertEqual(len(g.values["rows"]), 3)
        r2 = X.sync(ENV, [job()], opener=g); self.assertEqual((r2["written"], r2["already_present"]), (0, 1)); self.assertEqual(len(g.values["rows"]), 3)
        self.assertFalse(any(m == "POST" and url.endswith("/files") for m, url in g.calls))     # never creates a new file

    def test_xlsx_keeps_existing_data_updates_same_file_id(self):
        g = FakeGoogle(X.XLSX, xlsx=workbook())
        r = X.sync(ENV, [job()], opener=g); self.assertEqual((r["kind"], r["written"]), ("xlsx", 1))
        wb = openpyxl.load_workbook(io.BytesIO(g.xlsx))
        self.assertEqual([c.value for c in wb["Sheet1"][1]], ["my", "existing", "data"])
        self.assertEqual(wb["Amala Log"]["A2"].value, "localweb_am:2026-12-18"); self.assertEqual(wb["Amala Log"]["A1"].value, "job_key")
        self.assertEqual([c for c in g.calls if c[0] == "PATCH"][0][1].split("?")[0].rsplit("/", 1)[1], "FILE123")
        self.assertEqual(X.sync(ENV, [job()], opener=g)["written"], 0)

    def test_xlsx_with_charts_is_refused_and_not_modified(self):
        data = workbook(extra_parts=True); g = FakeGoogle(X.XLSX, xlsx=data)
        with self.assertRaises(X.Blocked): X.sync(ENV, [job()], opener=g)
        self.assertEqual(g.xlsx, data); self.assertFalse(any(m == "PATCH" for m, _ in g.calls))

    def test_concurrent_edit_aborts_write(self):
        g = FakeGoogle(X.XLSX, xlsx=workbook()); orig = g.__call__
        n = {"c": 0}
        def flaky(req, timeout=0):
            if "fields=modifiedTime" in req.full_url:
                n["c"] += 1
                if n["c"] == 2: g.mod = "changed-by-user"
            return orig(req, timeout)
        with self.assertRaises(RuntimeError): X.sync(ENV, [job()], opener=flaky)

    def test_rows_contain_counts_only(self):
        row = X.job_row(job(summary="3 demos built, contact owner@bistro.example.org"))
        self.assertNotIn("owner@bistro.example.org", " ".join(map(str, row)))
        self.assertEqual(row[1:4], ["2026-12-18", "10:00", "localweb_am"])


if __name__ == "__main__":
    unittest.main()
