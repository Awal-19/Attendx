import logging
import os
from django.apps import AppConfig
from django.conf import settings

logger = logging.getLogger(__name__)


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"

    def ready(self):
        if getattr(settings, "DEBUG", True):
            return
        missing = []
        if not os.getenv("RESEND_API_KEY", "").strip():
            missing.append("RESEND_API_KEY")
        if not os.getenv("ARKESEL_API_KEY", "").strip():
            missing.append("ARKESEL_API_KEY")
        if not os.getenv("EMAIL_FROM", "").strip():
            missing.append("EMAIL_FROM")
        if missing:
            logger.error(
                "PRODUCTION MESSAGING CONFIG MISSING: %s. OTP emails/SMS will fail until configured.",
                ", ".join(missing),
            )
