"""Optional 'new lead' email via SMTP. A failure here never fails the request."""

from __future__ import annotations

import logging
import smtplib
from email.mime.text import MIMEText
from typing import Any

from config import Config

log = logging.getLogger(__name__)


def send_new_lead_email(lead: dict[str, Any], lead_id: int) -> None:
    if not Config.email_enabled():
        return
    try:
        body = (
            f"New lead #{lead_id}\n\n"
            f"Name:      {lead.get('name') or '-'}\n"
            f"Phone:     {lead.get('phone') or '-'}\n"
            f"Address:   {lead.get('address') or '-'}\n"
            f"Job type:  {lead.get('job_type') or '-'}\n"
            f"Source:    {lead.get('_source_raw') or '-'}\n"
        )
        msg = MIMEText(body)
        msg["Subject"] = f"New Lead — {lead.get('name') or 'unknown'}"
        msg["From"] = Config.NOTIFY_FROM or Config.SMTP_USER or ""
        recipients = [r.strip() for r in (Config.NOTIFY_TO or "").split(",") if r.strip()]
        msg["To"] = ", ".join(recipients)

        with smtplib.SMTP(Config.SMTP_HOST or "", Config.SMTP_PORT, timeout=10) as s:
            s.starttls()
            if Config.SMTP_USER:
                s.login(Config.SMTP_USER, Config.SMTP_PASSWORD or "")
            s.sendmail(msg["From"], recipients, msg.as_string())
    except Exception:  # noqa: BLE001 - never let email break ingestion
        log.exception("lead saved but notification email failed")
