from datetime import timedelta
import os
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminUserRole
from .messaging_service import get_arkesel_balance, get_email_provider, get_sms_provider, refresh_delivery_status
from .models import MessagingDeliveryLog


def _percentile(sorted_vals: list[int], pct: float) -> int | None:
    if not sorted_vals:
        return None
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


def _window_metrics(since_dt) -> dict:
    qs = MessagingDeliveryLog.objects.filter(created_at__gte=since_dt)
    sms_latencies = sorted(
        qs.filter(channel="SMS", delivery_latency_ms__isnull=False).values_list("delivery_latency_ms", flat=True)
    )
    email_latencies = sorted(
        qs.filter(channel="EMAIL", delivery_latency_ms__isnull=False).values_list("delivery_latency_ms", flat=True)
    )
    by_provider: dict[str, dict] = {}
    for row in qs.values("provider", "status"):
        prov = row["provider"] or "unknown"
        bucket = by_provider.setdefault(prov, {"total": 0, "failed": 0, "dropped": 0, "failure_rate_pct": 0.0})
        bucket["total"] += 1
        if row["status"] == "FAILED":
            bucket["failed"] += 1
        elif row["status"] == "DROPPED":
            bucket["dropped"] += 1
    for bucket in by_provider.values():
        if bucket["total"] > 0:
            bucket["failure_rate_pct"] = round((bucket["failed"] / bucket["total"]) * 100.0, 1)

    return {
        "sms_median_ms": _percentile(sms_latencies, 50.0),
        "sms_p95_ms": _percentile(sms_latencies, 95.0),
        "email_median_ms": _percentile(email_latencies, 50.0),
        "email_p95_ms": _percentile(email_latencies, 95.0),
        "failure_rate_by_provider": by_provider,
    }


class MessagingHealthView(APIView):
    permission_classes = [IsAdminUserRole]

    def get(self, request):
        now = timezone.now()
        metrics_24h = _window_metrics(now - timedelta(hours=24))
        metrics_7d = _window_metrics(now - timedelta(days=7))
        balance_info = get_arkesel_balance()

        alerts = []
        sms_p95 = metrics_24h.get("sms_p95_ms")
        sms_med = metrics_24h.get("sms_median_ms")
        if (sms_p95 is not None and sms_p95 > 60000) or (sms_med is not None and sms_med > 60000):
            alerts.append("SMS delivery latency exceeded 60 seconds in the last 24 hours.")
        bal = balance_info.get("sms_balance")
        if isinstance(bal, (int, float)) and bal < 20:
            alerts.append(f"Low Arkesel SMS balance: {bal} credits remaining ({balance_info.get('main_balance') or ''}). Top up soon.")

        logs = MessagingDeliveryLog.objects.all()[:20]
        return Response(
            {
                "email_configured": bool(os.getenv("RESEND_API_KEY", "").strip()),
                "email_provider": "resend" if os.getenv("RESEND_API_KEY", "").strip() else "console",
                "email_from": os.getenv("EMAIL_FROM", ""),
                "sms_configured": bool(os.getenv("ARKESEL_API_KEY", "").strip() or os.getenv("MNOTIFY_API_KEY", "").strip()),
                "sms_provider": (
                    "arkesel+mnotify"
                    if os.getenv("ARKESEL_API_KEY", "").strip() and os.getenv("MNOTIFY_API_KEY", "").strip()
                    else ("arkesel" if os.getenv("ARKESEL_API_KEY", "").strip() else ("mnotify" if os.getenv("MNOTIFY_API_KEY", "").strip() else "console"))
                ),
                "sms_fallback_configured": bool(os.getenv("MNOTIFY_API_KEY", "").strip()),
                "sms_sender_id": os.getenv("ARKESEL_SENDER_ID", "AttendX"),
                "sms_balance": balance_info,
                "alerts": alerts,
                "metrics_24h": metrics_24h,
                "metrics_7d": metrics_7d,
                "logs": [
                    {
                        "id": str(log.id),
                        "channel": log.channel,
                        "provider": log.provider,
                        "route_type": log.route_type,
                        "masked_destination": log.masked_destination,
                        "purpose": log.purpose,
                        "provider_message_id": log.provider_message_id,
                        "status": log.status,
                        "error_message": log.error_message,
                        "otp_created_at": log.otp_created_at.isoformat() if log.otp_created_at else None,
                        "handed_to_provider_at": log.handed_to_provider_at.isoformat() if log.handed_to_provider_at else None,
                        "provider_accepted_at": log.provider_accepted_at.isoformat() if log.provider_accepted_at else None,
                        "provider_delivered_at": log.provider_delivered_at.isoformat() if log.provider_delivered_at else None,
                        "delivery_latency_ms": log.delivery_latency_ms,
                        "created_at": log.created_at.isoformat(),
                    }
                    for log in logs
                ],
            }
        )


class MessagingTestSendView(APIView):
    permission_classes = [IsAdminUserRole]

    def post(self, request):
        channel = (request.data.get("channel") or "EMAIL").strip().upper()
        destination = (request.data.get("destination") or "").strip()
        if not destination:
            return Response({"error": "Destination email or phone is required."}, status=status.HTTP_400_BAD_REQUEST)

        if channel == "SMS":
            res = get_sms_provider().send_sms_with_result(
                destination,
                "AttendX UCC Messaging Health Test: SMS delivery is working.",
                purpose="ADMIN_TEST",
            )
        else:
            res = get_email_provider().send_html_with_result(
                destination,
                "AttendX UCC Messaging Health Test",
                "<p><strong>AttendX UCC:</strong> Email delivery is working.</p>",
                "AttendX UCC: Email delivery is working.",
                purpose="ADMIN_TEST",
            )

        return Response(
            {
                "ok": res.ok,
                "provider": res.provider,
                "message_id": res.message_id,
                "status": res.status,
                "error": res.error,
            },
            status=status.HTTP_200_OK if res.ok else status.HTTP_502_BAD_GATEWAY,
        )


class MessagingRefreshStatusView(APIView):
    permission_classes = [IsAdminUserRole]

    def post(self, request, pk):
        log_entry = MessagingDeliveryLog.objects.filter(id=pk).first()
        if not log_entry:
            return Response({"error": "Log entry not found."}, status=status.HTTP_404_NOT_FOUND)
        new_status = refresh_delivery_status(log_entry)
        return Response({"id": str(log_entry.id), "status": new_status})

