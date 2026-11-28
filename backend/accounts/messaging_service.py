"""
Swappable Transactional Email (Resend) & Ghana SMS (Arkesel) Messaging Services.
Falls back to console/logger in local development when API keys are not set.
Never logs OTP codes or full email/phone addresses in production.
"""

from dataclasses import dataclass
import json
import logging
import os
import re
import urllib.request
import urllib.error
from typing import Protocol

from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)
USER_AGENT = "AttendX-Backend/1.0"


@dataclass
class DeliveryResult:
    ok: bool
    provider: str
    message_id: str = ""
    status: str = "FAILED"
    error: str = ""


def _mask_email(email: str) -> str:
    if not email or "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    prefix = local[:2] if len(local) >= 2 else local[:1]
    return f"{prefix}***@{domain}"


def _mask_phone(phone: str) -> str:
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) < 4:
        return "***"
    return f"{'*' * (len(digits) - 4)}{digits[-4:]}"


def normalize_ghana_phone_for_sms(phone: str) -> str:
    """
    Normalizes Ghana phone numbers to 233XXXXXXXXX (12 digits) required by Arkesel.
    Accepts 0XXXXXXXXX, +233XXXXXXXXX, and 233XXXXXXXXX. Returns '' if invalid.
    """
    compact = re.sub(r"[\s\-()]+", "", (phone or "").strip())
    if not compact:
        return ""
    if compact.startswith("+"):
        compact = compact[1:]
    if not compact.isdigit():
        return ""
    if compact.startswith("0") and len(compact) == 10:
        return "233" + compact[1:]
    if compact.startswith("233") and len(compact) == 12:
        return compact
    return ""


def _record_delivery_log(
    *,
    channel: str,
    provider: str,
    masked_destination: str,
    purpose: str,
    result: DeliveryResult,
) -> None:
    try:
        from .models import MessagingDeliveryLog

        MessagingDeliveryLog.objects.create(
            channel=channel,
            provider=provider,
            masked_destination=masked_destination,
            purpose=purpose,
            provider_message_id=(result.message_id or "")[:120],
            status="SENT" if result.ok else "FAILED",
            error_message=(result.error or "")[:1000],
        )
    except Exception:
        pass


class EmailProvider(Protocol):
    def send_html_with_result(
        self, to_email: str, subject: str, html_body: str, text_body: str, purpose: str = "GENERAL"
    ) -> DeliveryResult:
        ...

    def send_html(self, to_email: str, subject: str, html_body: str, text_body: str) -> bool:
        ...


class ResendEmailProvider:
    def __init__(self, api_key: str, from_email: str):
        self.api_key = api_key
        self.from_email = from_email

    def send_html_with_result(
        self, to_email: str, subject: str, html_body: str, text_body: str, purpose: str = "GENERAL"
    ) -> DeliveryResult:
        payload = json.dumps(
            {
                "from": self.from_email,
                "to": [to_email],
                "subject": subject,
                "html": html_body,
                "text": text_body,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://api.resend.com/emails",
            data=payload,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            },
            method="POST",
        )
        masked = _mask_email(to_email)
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw) if raw else {}
                msg_id = str(data.get("id") or "")
                res = DeliveryResult(ok=200 <= resp.status < 300, provider="resend", message_id=msg_id, status="SENT")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:300]
            err = f"HTTP {exc.code}: {body}"
            logger.warning("Resend email delivery failed (%s): %s", masked, err)
            res = DeliveryResult(ok=False, provider="resend", status="FAILED", error=err)
        except Exception as exc:
            err = str(exc)[:300]
            logger.warning("Resend email delivery error (%s): %s", masked, err)
            res = DeliveryResult(ok=False, provider="resend", status="FAILED", error=err)

        _record_delivery_log(
            channel="EMAIL",
            provider="resend",
            masked_destination=masked,
            purpose=purpose,
            result=res,
        )
        return res

    def send_html(self, to_email: str, subject: str, html_body: str, text_body: str) -> bool:
        return self.send_html_with_result(to_email, subject, html_body, text_body).ok


class DjangoMailFallbackProvider:
    def __init__(self, from_email: str):
        self.from_email = from_email

    def send_html_with_result(
        self, to_email: str, subject: str, html_body: str, text_body: str, purpose: str = "GENERAL"
    ) -> DeliveryResult:
        masked = _mask_email(to_email)
        try:
            send_mail(
                subject=subject,
                message=text_body,
                from_email=self.from_email,
                recipient_list=[to_email],
                html_message=html_body,
                fail_silently=False,
            )
            res = DeliveryResult(ok=True, provider="console", status="SENT")
        except Exception as exc:
            res = DeliveryResult(ok=False, provider="console", status="FAILED", error=str(exc)[:300])
        _record_delivery_log(
            channel="EMAIL",
            provider="console",
            masked_destination=masked,
            purpose=purpose,
            result=res,
        )
        return res

    def send_html(self, to_email: str, subject: str, html_body: str, text_body: str) -> bool:
        return self.send_html_with_result(to_email, subject, html_body, text_body).ok


def get_email_provider() -> EmailProvider:
    from_email = os.getenv("EMAIL_FROM", getattr(settings, "DEFAULT_FROM_EMAIL", "AttendX UCC <noreply@ucc.edu.gh>"))
    resend_key = os.getenv("RESEND_API_KEY", "").strip()
    if resend_key:
        return ResendEmailProvider(api_key=resend_key, from_email=from_email)
    return DjangoMailFallbackProvider(from_email=from_email)


class SMSProvider(Protocol):
    def send_sms_with_result(self, phone_number: str, message: str, purpose: str = "GENERAL") -> DeliveryResult:
        ...

    def send_sms(self, phone_number: str, message: str) -> bool:
        ...


class ArkeselSMSProvider:
    """
    Arkesel SMS v2 API adapter (Ghana-friendly).
    Requires ARKESEL_API_KEY and ARKESEL_SENDER_ID env vars.
    """

    def __init__(self, api_key: str, sender_id: str):
        self.api_key = api_key
        self.sender_id = (sender_id or "AttendX")[:11]

    def send_sms_with_result(self, phone_number: str, message: str, purpose: str = "GENERAL") -> DeliveryResult:
        normalized = normalize_ghana_phone_for_sms(phone_number)
        masked = _mask_phone(phone_number)
        if not normalized:
            res = DeliveryResult(ok=False, provider="arkesel", status="FAILED", error="Invalid Ghana phone number.")
            _record_delivery_log(channel="SMS", provider="arkesel", masked_destination=masked, purpose=purpose, result=res)
            return res

        payload = json.dumps(
            {
                "sender": self.sender_id,
                "message": message,
                "recipients": [normalized],
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://sms.arkesel.com/api/v2/sms/send",
            data=payload,
            headers={
                "api-key": self.api_key,
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw) if raw else {}
                ok = 200 <= resp.status < 300 and str(data.get("status", "")).lower() != "error"
                msg_id = ""
                items = data.get("data")
                if isinstance(items, list) and items:
                    msg_id = str(items[0].get("id") or "")
                err = "" if ok else str(data.get("message") or raw[:200])
                res = DeliveryResult(ok=ok, provider="arkesel", message_id=msg_id, status="SENT" if ok else "FAILED", error=err)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:300]
            err = f"HTTP {exc.code}: {body}"
            logger.warning("Arkesel SMS delivery failed (%s): %s", masked, err)
            res = DeliveryResult(ok=False, provider="arkesel", status="FAILED", error=err)
        except Exception as exc:
            err = str(exc)[:300]
            logger.warning("Arkesel SMS delivery error (%s): %s", masked, err)
            res = DeliveryResult(ok=False, provider="arkesel", status="FAILED", error=err)

        _record_delivery_log(
            channel="SMS",
            provider="arkesel",
            masked_destination=masked,
            purpose=purpose,
            result=res,
        )
        return res

    def send_sms(self, phone_number: str, message: str) -> bool:
        return self.send_sms_with_result(phone_number, message).ok


class ConsoleSMSFallbackProvider:
    def send_sms_with_result(self, phone_number: str, message: str, purpose: str = "GENERAL") -> DeliveryResult:
        masked = _mask_phone(phone_number)
        if getattr(settings, "DEBUG", False):
            logger.info("[DEV SMS -> %s] %s", masked, message)
        else:
            logger.info("[DEV SMS -> %s] (suppressed in prod)", masked)
        res = DeliveryResult(ok=True, provider="console", status="SENT")
        _record_delivery_log(
            channel="SMS",
            provider="console",
            masked_destination=masked,
            purpose=purpose,
            result=res,
        )
        return res

    def send_sms(self, phone_number: str, message: str) -> bool:
        return self.send_sms_with_result(phone_number, message).ok


def get_sms_provider() -> SMSProvider:
    arkesel_key = os.getenv("ARKESEL_API_KEY", "").strip()
    sender_id = os.getenv("ARKESEL_SENDER_ID", "AttendX").strip() or "AttendX"
    if arkesel_key:
        return ArkeselSMSProvider(api_key=arkesel_key, sender_id=sender_id)
    return ConsoleSMSFallbackProvider()


def refresh_delivery_status(log_entry) -> str:
    """Queries Resend or Arkesel for the latest delivery status of a MessagingDeliveryLog."""
    if not log_entry.provider_message_id:
        return log_entry.status
    try:
        if log_entry.provider == "arkesel":
            key = os.getenv("ARKESEL_API_KEY", "").strip()
            if not key:
                return log_entry.status
            req = urllib.request.Request(
                f"https://sms.arkesel.com/api/v2/sms/{log_entry.provider_message_id}",
                headers={"api-key": key, "User-Agent": USER_AGENT},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                st = str((data.get("data") or {}).get("status") or "").upper()
                if "DELIVER" in st:
                    log_entry.status = "DELIVERED"
                elif "FAIL" in st or "REJECT" in st:
                    log_entry.status = "FAILED"
                log_entry.save(update_fields=["status", "updated_at"])
        elif log_entry.provider == "resend":
            key = os.getenv("RESEND_API_KEY", "").strip()
            if not key:
                return log_entry.status
            req = urllib.request.Request(
                f"https://api.resend.com/emails/{log_entry.provider_message_id}",
                headers={"Authorization": f"Bearer {key}", "User-Agent": USER_AGENT},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                st = str(data.get("last_event") or "").upper()
                if "DELIVER" in st:
                    log_entry.status = "DELIVERED"
                elif "BOUNC" in st or "FAIL" in st:
                    log_entry.status = "FAILED"
                log_entry.save(update_fields=["status", "updated_at"])
    except Exception:
        pass
    return log_entry.status


def send_password_reset_email(to_email: str, full_name: str, reset_url: str, expiry_minutes: int = 30) -> bool:
    subject = "AttendX UCC – Reset Your Password"
    expiry_label = f"{expiry_minutes} minutes" if expiry_minutes < 60 else f"{expiry_minutes // 60} hours"
    text_body = (
        f"Hello {full_name},\n\n"
        f"A password reset was requested for your AttendX (University of Cape Coast) account.\n"
        f"Open the link below within {expiry_label} to choose a new password:\n{reset_url}\n\n"
        "If you didn't request this, ignore this email. Your password has not changed.\n"
    )
    html_body = f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;padding:24px;background:#061430;color:#ffffff;border-radius:16px;">
      <div style="border-bottom:1px solid rgba(255,255,255,0.15);padding-bottom:16px;margin-bottom:20px;">
        <span style="font-size:12px;font-weight:700;letter-spacing:1.5px;color:#93c5fd;text-transform:uppercase;">University of Cape Coast</span>
        <h1 style="margin:6px 0 0;font-size:22px;color:#ffffff;">AttendX Password Reset</h1>
      </div>
      <p style="font-size:14px;line-height:1.6;color:#e2e8f0;">Hello {full_name},</p>
      <p style="font-size:14px;line-height:1.6;color:#e2e8f0;">
        We received a request to reset your AttendX password. Click the button below within <strong>{expiry_label}</strong> to set a new password:
      </p>
      <div style="margin:24px 0;text-align:center;">
        <a href="{reset_url}" style="display:inline-block;padding:14px 28px;background:#2563eb;color:#ffffff;text-decoration:none;font-weight:700;border-radius:10px;font-size:15px;">
          Reset password
        </a>
      </div>
      <p style="font-size:12px;color:#94a3b8;line-height:1.5;">
        This link expires in {expiry_label} and can only be used once.<br/>
        If you didn't request this, ignore this email.
      </p>
      <hr style="border:none;border-top:1px solid rgba(255,255,255,0.12);margin:20px 0;" />
      <p style="font-size:11px;color:#64748b;">AttendX • University of Cape Coast Automated Attendance Platform</p>
    </div>
    """
    return get_email_provider().send_html_with_result(
        to_email, subject, html_body, text_body, purpose="PASSWORD_RESET"
    ).ok


def send_password_changed_email(to_email: str, full_name: str) -> bool:
    subject = "AttendX UCC – Your Password Was Changed"
    text_body = (
        f"Hello {full_name},\n\n"
        "Your AttendX (University of Cape Coast) account password was just changed.\n"
        "If you did not make this change, contact your administrator immediately.\n"
    )
    html_body = (
        f"<p>Hello {full_name},</p>"
        "<p>Your AttendX (University of Cape Coast) account password was just changed.</p>"
        "<p>If you did not make this change, contact your administrator immediately.</p>"
    )
    return get_email_provider().send_html_with_result(
        to_email, subject, html_body, text_body, purpose="PASSWORD_CHANGED"
    ).ok


def send_email_change_verification(to_email: str, full_name: str, verify_url: str) -> bool:
    subject = "AttendX UCC – Confirm Your New Email Address"
    text_body = (
        f"Hello {full_name},\n\n"
        f"Confirm your new AttendX email address by opening this link (valid for 30 minutes):\n{verify_url}\n"
    )
    html_body = (
        f"<p>Hello {full_name},</p>"
        f"<p>Confirm your new AttendX email address by clicking below (valid for 30 minutes):</p>"
        f"<p><a href='{verify_url}'>Confirm Email Address</a></p>"
    )
    return get_email_provider().send_html_with_result(
        to_email, subject, html_body, text_body, purpose="EMAIL_CHANGE"
    ).ok
