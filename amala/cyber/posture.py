"""Passive posture check of an explicitly authorized deployment: one HTTPS GET, one HTTP request (redirect check) and a normal TLS
handshake - the same things a browser does. No crawling, fuzzing, port scanning or payloads. Hosts must be listed in config/cyber.json."""
from __future__ import annotations

import datetime as dt
import http.client
import ipaddress
import socket
import ssl
import urllib.parse
import urllib.request

from ..qa.checks import finding

HEADERS = [("strict-transport-security", "medium", "Missing HSTS header", "Add Strict-Transport-Security: max-age=31536000; includeSubDomains."),
           ("content-security-policy", "medium", "Missing Content-Security-Policy", "Add a CSP (start with default-src 'self') to limit script injection."),
           ("x-content-type-options", "low", "Missing X-Content-Type-Options", "Send X-Content-Type-Options: nosniff."),
           ("referrer-policy", "low", "Missing Referrer-Policy", "Send Referrer-Policy: strict-origin-when-cross-origin."),
           ("permissions-policy", "low", "Missing Permissions-Policy", "Restrict powerful browser features with Permissions-Policy.")]
STATIC_HOST_NOTE = " (GitHub Pages cannot set custom headers: use <meta http-equiv> where supported or put Cloudflare in front.)"


class ScopeError(Exception):
    pass


def assert_authorized(url: str, authorized: dict) -> str:
    host = urllib.parse.urlsplit(url).hostname or ""
    if url not in authorized.values():
        raise ScopeError("target is not listed in config/cyber.json authorized_targets")
    try:
        ip = ipaddress.ip_address(host)
        raise ScopeError(f"IP-literal targets are not allowed ({'private' if ip.is_private else 'public'})")
    except ValueError:
        pass
    if host in ("localhost",) or host.endswith((".local", ".internal")):
        raise ScopeError("local targets are out of scope for the scheduled job")
    return host


def _fetch(url: str, timeout: int = 15) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Amala-MultiMax-Cyber/1.0 (authorized self-check)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        resp.read(1024)
        return {"status": resp.status, "headers": {k.lower(): v for k, v in resp.headers.items()}, "final_url": resp.geturl()}


def _http_redirect(host: str, timeout: int = 10) -> dict:
    conn = http.client.HTTPConnection(host, 80, timeout=timeout)
    try:
        conn.request("GET", "/", headers={"User-Agent": "Amala-MultiMax-Cyber/1.0"})
        r = conn.getresponse()
        return {"status": r.status, "location": r.getheader("Location", "")}
    finally:
        conn.close()


def _tls(host: str, timeout: int = 10) -> dict:
    ctx = ssl.create_default_context()
    with socket.create_connection((host, 443), timeout=timeout) as sock, ctx.wrap_socket(sock, server_hostname=host) as tls:
        cert = tls.getpeercert()
        return {"not_after": cert["notAfter"], "version": tls.version()}


def check_target(repo: str, url: str, authorized: dict, now=None, fetch=_fetch, redirect=_http_redirect, tls=_tls) -> tuple[list[dict], dict]:
    now = now or dt.datetime.now(dt.timezone.utc)
    host = assert_authorized(url, authorized)
    findings, info = [], {"url": url}
    try:
        page = fetch(url)
        info["status"] = page["status"]
        for header, sev, title, fix in HEADERS:
            if header not in page["headers"]:
                findings.append(finding(repo, "deployment-security", sev, title, fix + (STATIC_HOST_NOTE if host.endswith(".github.io") else ""), url))
    except Exception as exc:  # noqa: BLE001
        info["status"] = None
        findings.append(finding(repo, "deployment-security", "high", f"Authorized target unreachable ({type(exc).__name__})", "Check hosting and DNS.", url))
        return findings, info
    try:
        red = redirect(host)
        info["http_redirect"] = red["status"]
        if not (red["status"] in (301, 302, 307, 308) and red["location"].startswith("https://")):
            findings.append(finding(repo, "deployment-security", "medium", "Plain HTTP is not redirected to HTTPS", "Enforce HTTPS at the host/CDN.", url))
    except Exception:  # noqa: BLE001
        info["http_redirect"] = "unavailable"
    try:
        t = tls(host)
        expires = dt.datetime.strptime(t["not_after"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=dt.timezone.utc)
        days = (expires - now).days
        info["tls"] = {"days_left": days, "version": t["version"]}
        if days < 0:
            findings.append(finding(repo, "tls", "high", "TLS certificate expired", "Renew the certificate immediately.", url))
        elif days < 14:
            findings.append(finding(repo, "tls", "high", f"TLS certificate expires in {days} days", "Renew; check auto-renewal.", url))
        elif days < 30:
            findings.append(finding(repo, "tls", "medium", f"TLS certificate expires in {days} days", "Confirm auto-renewal works.", url))
        if t["version"] in ("TLSv1", "TLSv1.1"):
            findings.append(finding(repo, "tls", "medium", f"Legacy TLS version negotiated ({t['version']})", "Require TLS 1.2+.", url))
    except ssl.SSLError as exc:
        findings.append(finding(repo, "tls", "high", "TLS handshake/verification failed", type(exc).__name__, url))
    except Exception:  # noqa: BLE001
        info["tls"] = "unavailable"
    return findings, info
