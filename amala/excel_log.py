"""Appends one row per finished department job to the owner's EXISTING Google Drive workbook. Never creates a workbook.

Auth: a Google service account (secret GOOGLE_SERVICE_ACCOUNT_JSON) that the owner shared the workbook with as Editor.
Workbook: secret/variable AMALA_WORKBOOK_FILE_ID (the id in the Drive URL). Tab used: AMALA_WORKBOOK_TAB (default "Amala Log"); created inside the same workbook if absent.
Works on a native Google Sheet (Sheets API append, lossless) and on an uploaded .xlsx (download, append with openpyxl, upload to the SAME file id),
but refuses .xlsx files that hold charts, drawings, pivots or macros because rewriting them would destroy those parts.
Rows hold counts and statuses only (no client names, addresses or emails). Idempotent: a job_key already in column A is never written twice.
"""
from __future__ import annotations

import base64
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from .redact import redact
from .timeutil import to_ist

SCOPE = "https://www.googleapis.com/auth/drive"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
GSHEET = "application/vnd.google-apps.spreadsheet"
HEADER = ["job_key", "date_ist", "time_ist", "department", "status", "summary", "prototypes_built", "emails_attempted", "accepted_by_provider", "send_failures",
          "replies", "opt_outs", "followups_scheduled", "commit_url", "recorded_at_ist"]
DESTRUCTIVE_PARTS = ("xl/charts/", "xl/drawings/", "xl/pivotTables/", "xl/pivotCache/", "xl/vbaProject.bin", "xl/slicers/", "xl/media/")



def _google_reason(exc: urllib.error.HTTPError) -> str:
    """Google's short reason (e.g. 'insufficientFilePermissions', 'accessNotConfigured'), so a 403 is actionable."""
    try:
        err = json.loads(exc.read(4000).decode("utf-8", "replace")).get("error", {})
    except (ValueError, OSError, AttributeError):
        return ""
    reasons = [e.get("reason") for e in err.get("errors", []) if isinstance(e, dict) and e.get("reason")]
    reasons += [d.get("reason") for d in err.get("details", []) if isinstance(d, dict) and d.get("reason")]
    text = ", ".join(dict.fromkeys(r for r in reasons if r)) or err.get("status", "")
    message = re.sub(r"\S+@\S+", "[account]", str(err.get("message", "")))[:160]
    return f" ({text}: {message})" if text or message else ""

class NotConfigured(Exception):
    pass


class Blocked(Exception):
    pass


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def access_token(sa: dict, opener=urllib.request.urlopen, now=time.time) -> str:
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
    except ImportError as exc:
        raise RuntimeError("cryptography package required (pip install cryptography)") from exc
    t = int(now())
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claim = _b64(json.dumps({"iss": sa["client_email"], "scope": SCOPE, "aud": "https://oauth2.googleapis.com/token", "iat": t, "exp": t + 3000}).encode())
    key = serialization.load_pem_private_key(sa["private_key"].encode(), password=None)
    sig = key.sign(f"{head}.{claim}".encode(), padding.PKCS1v15(), hashes.SHA256())
    body = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": f"{head}.{claim}.{_b64(sig)}"}).encode()
    with opener(urllib.request.Request("https://oauth2.googleapis.com/token", body), timeout=30) as r:
        return json.loads(r.read())["access_token"]


class Api:
    def __init__(self, token: str, opener=urllib.request.urlopen):
        self.token, self.opener = token, opener

    def call(self, method, url, body=None, ctype="application/json", raw=False):
        data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
        req = urllib.request.Request(url, data, {"Authorization": f"Bearer {self.token}", **({"Content-Type": ctype} if data is not None else {})}, method=method)
        try:
            with self.opener(req, timeout=60) as r:
                payload = r.read()
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"Google API HTTP {exc.code} for {method} {url.split('?')[0].rsplit('/', 2)[-2]}"
                               f"{_google_reason(exc)}") from None
        return payload if raw else (json.loads(payload) if payload else {})


def job_row(job: dict) -> list:
    res = json.loads(job.get("result") or "{}")
    fin = job.get("finished_at") or job["scheduled_at"]
    num = lambda k: res.get(k) if isinstance(res.get(k), (int, float)) else ""
    fut = to_ist(__import__("datetime").datetime.fromisoformat(fin))
    sched = to_ist(__import__("datetime").datetime.fromisoformat(job["scheduled_at"]))
    summary = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "[addr]", redact(str(res.get("summary") or job.get("error") or "")))[:240]
    return [job["job_key"], sched.date().isoformat(), sched.strftime("%H:%M"), job["department"], job["status"], summary, num("prototypes"), num("emails_attempted"),
            num("accepted"), num("failed"), num("replies"), num("opt_outs"), num("followups_scheduled"), job.get("commit_url") or "", fut.strftime("%Y-%m-%d %H:%M")]


def sync_sheet(api: Api, file_id: str, tab: str, rows: list[list]) -> dict:
    base = f"https://sheets.googleapis.com/v4/spreadsheets/{file_id}"
    meta = api.call("GET", base + "?fields=sheets.properties.title")
    if tab not in [s["properties"]["title"] for s in meta.get("sheets", [])]:
        api.call("POST", base + ":batchUpdate", {"requests": [{"addSheet": {"properties": {"title": tab}}}]})
    q = urllib.parse.quote
    existing = api.call("GET", f"{base}/values/{q(tab)}!A:A").get("values", [])
    have = {r[0] for r in existing if r}
    out = ([HEADER] if not existing else []) + [r for r in rows if r[0] not in have]
    if out:
        api.call("POST", f"{base}/values/{q(tab)}!A1:append?valueInputOption=RAW&insertDataOption=INSERT_ROWS", {"values": out})
    return {"written": len(out) - (0 if existing else 1), "already_present": len(rows) - (len(out) - (0 if existing else 1))}


def sync_xlsx(api: Api, file_id: str, tab: str, rows: list[list]) -> dict:
    import openpyxl
    meta = api.call("GET", f"https://www.googleapis.com/drive/v3/files/{file_id}?fields=modifiedTime&supportsAllDrives=true")
    blob = api.call("GET", f"https://www.googleapis.com/drive/v3/files/{file_id}?alt=media&supportsAllDrives=true", raw=True)
    bad = [n for n in zipfile.ZipFile(io.BytesIO(blob)).namelist() if n.startswith(DESTRUCTIVE_PARTS)]
    if bad:
        raise Blocked("workbook contains charts/drawings/pivots/macros/images that rewriting would destroy; in Drive use File > Save as Google Sheets and give me that file id")
    wb = openpyxl.load_workbook(io.BytesIO(blob))
    ws = wb[tab] if tab in wb.sheetnames else wb.create_sheet(tab)
    if ws.max_row == 1 and ws.cell(1, 1).value is None:
        for i, h in enumerate(HEADER, 1):
            ws.cell(1, i, h)
    have = {ws.cell(i, 1).value for i in range(1, ws.max_row + 1)}
    new = [r for r in rows if r[0] not in have]
    for r in new:
        n = ws.max_row + 1
        for i, v in enumerate(r, 1):
            ws.cell(n, i, v)
    if new:
        buf = io.BytesIO(); wb.save(buf)
        again = api.call("GET", f"https://www.googleapis.com/drive/v3/files/{file_id}?fields=modifiedTime&supportsAllDrives=true")
        if again["modifiedTime"] != meta["modifiedTime"]:
            raise RuntimeError("workbook changed while syncing; will retry next run")
        api.call("PATCH", f"https://www.googleapis.com/upload/drive/v3/files/{file_id}?uploadType=media&supportsAllDrives=true", buf.getvalue(), XLSX)
    return {"written": len(new), "already_present": len(rows) - len(new)}


def sync(env, jobs: list[dict], opener=urllib.request.urlopen, token=None) -> dict:
    sa_raw, fid = env.get("GOOGLE_SERVICE_ACCOUNT_JSON"), (env.get("AMALA_WORKBOOK_FILE_ID") or "").strip()
    if not sa_raw or not fid:
        raise NotConfigured("needs secret GOOGLE_SERVICE_ACCOUNT_JSON and AMALA_WORKBOOK_FILE_ID")
    tab = env.get("AMALA_WORKBOOK_TAB") or "Amala Log"
    rows = [job_row(j) for j in jobs if j["status"] not in ("RUNNING", "PENDING")]
    api = Api(token or access_token(json.loads(sa_raw), opener), opener)
    mime = api.call("GET", f"https://www.googleapis.com/drive/v3/files/{fid}?fields=mimeType&supportsAllDrives=true").get("mimeType")
    if mime == GSHEET:
        return {"kind": "google_sheet", **sync_sheet(api, fid, tab, rows)}
    if mime == XLSX:
        return {"kind": "xlsx", **sync_xlsx(api, fid, tab, rows)}
    raise Blocked(f"unsupported file type {mime}; expected a Google Sheet or .xlsx")
