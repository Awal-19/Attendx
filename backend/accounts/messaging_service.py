"""
Transactional Email Service (Resend HTTP API with Django mail fallback in dev).
Never logs OTP codes or full email addresses in production.
"""

from dataclasses import dataclass
from datetime import timedelta
import json
import logging
import os
import urllib.error
import urllib.request
from typing import Optional, Protocol

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

logger = logging.getLogger(__name__)
USER_AGENT = "AttendX-Backend/1.0"
OTP_MAX_AGE_SECONDS = 600  # 10 minutes
PROVIDER_TIMEOUT_SECONDS = 7


@dataclass
class DeliveryResult:
    ok: bool
    provider: str
    message_id: str = ""
    status: str = "FAILED"
    error: str = ""
    log_id: str = ""
    route_type: str = "TRANSACTIONAL"


def _mask_email(email: str) -> str:
    if not email or "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    prefix = local[:2] if len(local) >= 2 else local[:1]
    return f"{prefix}***@{domain}"


def _is_stale_otp(otp_created_at) -> bool:
    if otp_created_at is None:
        return False
    return (timezone.now() - otp_created_at) > timedelta(seconds=OTP_MAX_AGE_SECONDS)


def _record_delivery_log(
    *,
    provider: str,
    masked_destination: str,
    purpose: str,
    result: DeliveryResult,
    otp_created_at=None,
    handed_to_provider_at=None,
    provider_accepted_at=None,
    provider_delivered_at=None,
) -> str:
    try:
        from .models import MessagingDeliveryLog

        start_ts = otp_created_at or handed_to_provider_at
        end_ts = provider_delivered_at or provider_accepted_at
        latency_ms: Optional[int] = None
        if start_ts and end_ts:
            latency_ms = max(0, int((end_ts - start_ts).total_seconds() * 1000))

        entry = MessagingDeliveryLog.objects.create(
            channel="EMAIL",
            provider=provider,
            route_type=result.route_type or "TRANSACTIONAL",
            masked_destination=masked_destination,
            purpose=purpose,
            provider_message_id=(result.message_id or "")[:120],
            status=result.status if result.status in ("SENT", "DELIVERED", "FAILED", "DROPPED") else ("SENT" if result.ok else "FAILED"),
            error_message=(result.error or "")[:1000],
            otp_created_at=otp_created_at,
            handed_to_provider_at=handed_to_provider_at,
            provider_accepted_at=provider_accepted_at,
            provider_delivered_at=provider_delivered_at,
            delivery_latency_ms=latency_ms,
        )
        return str(entry.id)
    except Exception:
        return ""


class EmailProvider(Protocol):
    def send_html_with_result(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str,
        purpose: str = "GENERAL",
        otp_created_at=None,
    ) -> DeliveryResult:
        ...

    def send_html(self, to_email: str, subject: str, html_body: str, text_body: str) -> bool:
        ...


class ResendEmailProvider:
    def __init__(self, api_key: str, from_email: str):
        self.api_key = api_key
        self.from_email = from_email

    def send_html_with_result(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str,
        purpose: str = "GENERAL",
        otp_created_at=None,
    ) -> DeliveryResult:
        masked = _mask_email(to_email)
        if _is_stale_otp(otp_created_at):
            res = DeliveryResult(ok=False, provider="resend", status="DROPPED", error="OTP expired (>10 min) before send; dropped.")
            res.log_id = _record_delivery_log(
                provider="resend", masked_destination=masked, purpose=purpose, result=res, otp_created_at=otp_created_at
            )
            return res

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
        handed_at = timezone.now()
        accepted_at = None
        try:
            with urllib.request.urlopen(req, timeout=PROVIDER_TIMEOUT_SECONDS) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw) if raw else {}
                msg_id = str(data.get("id") or "")
                accepted_at = timezone.now()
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

        res.log_id = _record_delivery_log(
            provider="resend",
            masked_destination=masked,
            purpose=purpose,
            result=res,
            otp_created_at=otp_created_at,
            handed_to_provider_at=handed_at,
            provider_accepted_at=accepted_at,
        )
        return res

    def send_html(self, to_email: str, subject: str, html_body: str, text_body: str) -> bool:
        return self.send_html_with_result(to_email, subject, html_body, text_body).ok


class DjangoMailFallbackProvider:
    def __init__(self, from_email: str):
        self.from_email = from_email

    def send_html_with_result(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str,
        purpose: str = "GENERAL",
        otp_created_at=None,
    ) -> DeliveryResult:
        masked = _mask_email(to_email)
        if _is_stale_otp(otp_created_at):
            res = DeliveryResult(ok=False, provider="console", status="DROPPED", error="OTP expired (>10 min) before send; dropped.")
            res.log_id = _record_delivery_log(
                provider="console", masked_destination=masked, purpose=purpose, result=res, otp_created_at=otp_created_at
            )
            return res

        handed_at = timezone.now()
        accepted_at = None
        try:
            send_mail(
                subject=subject,
                message=text_body,
                from_email=self.from_email,
                recipient_list=[to_email],
                html_message=html_body,
                fail_silently=False,
            )
            accepted_at = timezone.now()
            res = DeliveryResult(ok=True, provider="console", status="SENT")
        except Exception as exc:
            res = DeliveryResult(ok=False, provider="console", status="FAILED", error=str(exc)[:300])
        res.log_id = _record_delivery_log(
            provider="console",
            masked_destination=masked,
            purpose=purpose,
            result=res,
            otp_created_at=otp_created_at,
            handed_to_provider_at=handed_at,
            provider_accepted_at=accepted_at,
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


def refresh_delivery_status(log_entry) -> str:
    """Queries Resend for the latest delivery status of a MessagingDeliveryLog."""
    if not log_entry.provider_message_id or log_entry.provider != "resend":
        return log_entry.status
    try:
        key = os.getenv("RESEND_API_KEY", "").strip()
        if not key:
            return log_entry.status
        req = urllib.request.Request(
            f"https://api.resend.com/emails/{log_entry.provider_message_id}",
            headers={"Authorization": f"Bearer {key}", "User-Agent": USER_AGENT},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            st = str(data.get("last_event") or "").upper()
            new_status = log_entry.status
            if "DELIVER" in st:
                new_status = "DELIVERED"
            elif "BOUNC" in st or "FAIL" in st:
                new_status = "FAILED"
            if new_status != log_entry.status:
                log_entry.status = new_status
                fields = ["status", "updated_at"]
                if new_status == "DELIVERED" and not log_entry.provider_delivered_at:
                    now_ts = timezone.now()
                    log_entry.provider_delivered_at = now_ts
                    start_ts = log_entry.otp_created_at or log_entry.handed_to_provider_at or log_entry.created_at
                    log_entry.delivery_latency_ms = max(0, int((now_ts - start_ts).total_seconds() * 1000))
                    fields.extend(["provider_delivered_at", "delivery_latency_ms"])
                log_entry.save(update_fields=fields)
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
