import os
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminUserRole
from .messaging_service import get_email_provider, get_sms_provider, refresh_delivery_status
from .models import MessagingDeliveryLog


class MessagingHealthView(APIView):
    permission_classes = [IsAdminUserRole]

    def get(self, request):
        logs = MessagingDeliveryLog.objects.all()[:20]
        return Response(
            {
                "email_configured": bool(os.getenv("RESEND_API_KEY", "").strip()),
                "email_provider": "resend" if os.getenv("RESEND_API_KEY", "").strip() else "console",
                "email_from": os.getenv("EMAIL_FROM", ""),
                "sms_configured": bool(os.getenv("ARKESEL_API_KEY", "").strip()),
                "sms_provider": "arkesel" if os.getenv("ARKESEL_API_KEY", "").strip() else "console",
                "sms_sender_id": os.getenv("ARKESEL_SENDER_ID", "AttendX"),
                "logs": [
                    {
                        "id": str(log.id),
                        "channel": log.channel,
                        "provider": log.provider,
                        "masked_destination": log.masked_destination,
                        "purpose": log.purpose,
                        "provider_message_id": log.provider_message_id,
                        "status": log.status,
                        "error_message": log.error_message,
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

