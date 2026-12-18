"""Email building and provider integrations (SMTP, Resend). Credentials come only from environment variables (GitHub Secrets).

Send outcome vocabulary (what the caller may truthfully record):
  ACCEPTED  the provider/server accepted the message for delivery (this is NOT delivery evidence)
  REJECTED  permanently refused before acceptance (bad recipient, policy): never retried
  TEMP_FAIL refused/unreachable BEFORE acceptance (4xx, connect/auth/timeouts before DATA): safe to retry later
  CONFIG    authentication/configuration problem: retrying will not help until credentials are fixed
  UNKNOWN   connection died while the message body was in flight: the message may or may not have been sent - NEVER auto-retried
"""
from __future__ import annotations

import base64
import json
import smtplib
import ssl
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

from ..redact import redact


@dataclass
class Outgoing:
    to: str
    subject: str
    text: str
    html: str
    message_id: str
    sender_email: str
    sender_name: str = "MultiMax"
    reply_to: str | None = None
    in_reply_to: str | None = None
    references: str | None = None
    unsubscribe_mailto: str | None = None
    attachments: list = field(default_factory=list)   # [(filename, mime_type, bytes)]
    idempotency_key: str = ""


@dataclass
class SendResult:
    outcome: str
    provider: str
    provider_id: str | None = None
    detail: str = ""


def new_message_id(sender_email: str) -> str:
    return make_msgid(idstring=uuid.uuid4().hex[:16], domain=sender_email.rsplit("@", 1)[-1])


def build_mime(msg: Outgoing) -> EmailMessage:
    m = EmailMessage()
    m["From"] = f"{msg.sender_name} <{msg.sender_email}>"
    m["To"] = msg.to
    m["Subject"] = msg.subject
    m["Date"] = formatdate(localtime=False)
    m["Message-ID"] = msg.message_id
    if msg.reply_to:
        m["Reply-To"] = msg.reply_to
    if msg.in_reply_to:
        m["In-Reply-To"] = msg.in_reply_to
        m["References"] = msg.references or msg.in_reply_to
    if msg.unsubscribe_mailto:
        m["List-Unsubscribe"] = f"<mailto:{msg.unsubscribe_mailto}?subject=unsubscribe>"
    m.set_content(msg.text)
    m.add_alternative(msg.html, subtype="html")
    for name, mime, data in msg.attachments:
        main, _, sub = mime.partition("/")
        m.add_attachment(data, maintype=main, subtype=sub or "octet-stream", filename=name)
    return m


class SmtpProvider:
    name = "smtp"

    def __init__(self, host, port, user, password, security="starttls", timeout=30, smtp_factory=None):
        self.host, self.port, self.user, self.password, self.security, self.timeout = host, int(port), user, password, security, timeout
        self.factory = smtp_factory

    def _connect(self):
        if self.factory:
            return self.factory()
        if self.security == "ssl":
            return smtplib.SMTP_SSL(self.host, self.port, timeout=self.timeout, context=ssl.create_default_context())
        s = smtplib.SMTP(self.host, self.port, timeout=self.timeout)
        s.ehlo()
        if self.security == "starttls":
            s.starttls(context=ssl.create_default_context()); s.ehlo()
        return s

    def send(self, msg: Outgoing) -> SendResult:
        raw = build_mime(msg).as_bytes()
        try:   # stage 1: nothing can have been sent yet -> failures are safe to retry
            s = self._connect()
            if self.user:
                s.login(self.user, self.password)
        except smtplib.SMTPAuthenticationError as exc:
            return SendResult("CONFIG", self.name, None, f"authentication failed ({exc.smtp_code})")
        except (smtplib.SMTPException, OSError) as exc:
            return SendResult("TEMP_FAIL", self.name, None, f"connect/login: {type(exc).__name__}")
        try:
            code, text = s.mail(msg.sender_email)
            if code >= 400:
                return SendResult("CONFIG" if code >= 500 else "TEMP_FAIL", self.name, None, f"MAIL FROM {code}")
            code, text = s.rcpt(msg.to)
            if code >= 500:
                return SendResult("REJECTED", self.name, None, f"recipient refused {code} {redact(text.decode(errors='replace'))[:120]}")
            if code >= 400:
                return SendResult("TEMP_FAIL", self.name, None, f"recipient deferred {code}")
            try:   # stage 2: the body is on the wire; a dropped connection here is ambiguous
                code, text = s.data(raw)
            except smtplib.SMTPDataError as exc:
                return SendResult("REJECTED" if exc.smtp_code >= 500 else "TEMP_FAIL", self.name, None, f"DATA {exc.smtp_code}")
            except (smtplib.SMTPServerDisconnected, OSError, smtplib.SMTPException) as exc:
                return SendResult("UNKNOWN", self.name, None, f"connection lost during DATA: {type(exc).__name__}")
            if 200 <= code < 300:
                return SendResult("ACCEPTED", self.name, text.decode(errors="replace").strip()[:120] or None, f"{code}")
            return SendResult("REJECTED" if code >= 500 else "TEMP_FAIL", self.name, None, f"DATA {code}")
        except (smtplib.SMTPServerDisconnected, OSError, smtplib.SMTPException) as exc:
            return SendResult("TEMP_FAIL", self.name, None, f"{type(exc).__name__} before DATA")
        finally:
            try:
                s.quit()
            except Exception:  # noqa: BLE001
                pass

    def delivery_status(self, provider_id: str):
        return None   # SMTP gives acceptance only; delivery evidence can come solely from bounces (inbox sync) or provider webhooks


class ResendProvider:
    name = "resend"
    API = "https://api.resend.com"

    def __init__(self, api_key: str, opener=None):
        self.key, self.opener = api_key, opener or urllib.request.urlopen

    def _req(self, method, path, payload=None, extra=None):
        req = urllib.request.Request(self.API + path, json.dumps(payload).encode() if payload is not None else None, method=method,
                                     headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json", "User-Agent": "Amala-MultiMax/1.0", **(extra or {})})
        with self.opener(req, timeout=30) as resp:
            return json.loads(resp.read().decode() or "{}")

    def send(self, msg: Outgoing) -> SendResult:
        headers = {"Message-ID": msg.message_id}
        if msg.in_reply_to:
            headers.update({"In-Reply-To": msg.in_reply_to, "References": msg.references or msg.in_reply_to})
        if msg.unsubscribe_mailto:
            headers["List-Unsubscribe"] = f"<mailto:{msg.unsubscribe_mailto}?subject=unsubscribe>"
        payload = {"from": f"{msg.sender_name} <{msg.sender_email}>", "to": [msg.to], "subject": msg.subject, "html": msg.html, "text": msg.text,
                   "headers": headers, **({"reply_to": msg.reply_to} if msg.reply_to else {}),
                   "attachments": [{"filename": n, "content": base64.b64encode(d).decode()} for n, _, d in msg.attachments]}
        try:   # Resend de-duplicates on Idempotency-Key, so retrying an ambiguous failure cannot double-send
            data = self._req("POST", "/emails", payload, {"Idempotency-Key": msg.idempotency_key or msg.message_id})
            return SendResult("ACCEPTED", self.name, data.get("id"), "200")
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                return SendResult("CONFIG", self.name, None, f"HTTP {exc.code} (API key/domain not authorised)")
            if exc.code in (429, 500, 502, 503, 504):
                return SendResult("TEMP_FAIL", self.name, None, f"HTTP {exc.code}")
            return SendResult("REJECTED", self.name, None, f"HTTP {exc.code}")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return SendResult("TEMP_FAIL", self.name, None, f"{type(exc).__name__}")

    def delivery_status(self, provider_id: str):
        try:
            data = self._req("GET", f"/emails/{provider_id}")
        except Exception:  # noqa: BLE001
            return None
        return {"delivered": "DELIVERED", "bounced": "BOUNCED", "complained": "COMPLAINED", "delivery_delayed": "DELAYED", "sent": "SENT"}.get(data.get("last_event"), data.get("last_event"))


class SinkProvider:
    """Records instead of sending: used for rehearsals and tests. Never reports ACCEPTED, so nothing can be mistaken for a real send."""
    name = "sink"

    def __init__(self):
        self.messages: list[Outgoing] = []

    def send(self, msg: Outgoing) -> SendResult:
        self.messages.append(msg)
        return SendResult("TEMP_FAIL", self.name, None, "sink provider: not sent")

    def delivery_status(self, provider_id): return None


REQUIRED_HELP = ("Set either OUTREACH_SMTP_HOST + OUTREACH_SMTP_USER + OUTREACH_SMTP_PASS (+ OUTREACH_SMTP_PORT, OUTREACH_SMTP_SECURITY=starttls|ssl) "
                 "or RESEND_API_KEY, plus OUTREACH_FROM_EMAIL.")


def provider_from_env(env) -> object | None:
    if env.get("OUTREACH_SMTP_HOST") and env.get("OUTREACH_SMTP_USER") and env.get("OUTREACH_SMTP_PASS"):
        return SmtpProvider(env["OUTREACH_SMTP_HOST"], env.get("OUTREACH_SMTP_PORT") or 587, env["OUTREACH_SMTP_USER"], env["OUTREACH_SMTP_PASS"],
                            env.get("OUTREACH_SMTP_SECURITY") or "starttls")
    if env.get("RESEND_API_KEY"):
        return ResendProvider(env["RESEND_API_KEY"])
    return None


def sender_from_env(env) -> str | None:
    addr = parseaddr(env.get("OUTREACH_FROM_EMAIL", ""))[1]
    return addr if "@" in addr else None
