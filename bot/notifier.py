"""Notifications: log file always; optional webhook and e-mail for alerts.

Secrets (webhook URL, SMTP credentials) are read from environment variables only.
"""
from __future__ import annotations

import logging
import os
import smtplib
from email.message import EmailMessage

import requests

log = logging.getLogger("bot.notify")
LEVELS = {"INFO": 20, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}


class Notifier:
    def __init__(self, cfg: dict | None = None):
        cfg = cfg or {}
        self.min_level = LEVELS.get(cfg.get("min_level", "WARNING"), 30)
        self.webhook = os.environ.get(cfg.get("webhook_url_env", "QTR_WEBHOOK_URL"))
        self.smtp = cfg.get("smtp", {}) or {}
        self.sent: list[tuple[str, str]] = []  # kept for tests / run summaries

    def send(self, level: str, title: str, body: str = "") -> None:
        lvl = LEVELS.get(level, 20)
        log.log(lvl, "%s | %s", title, body)
        self.sent.append((level, title))
        if lvl < self.min_level:
            return
        text = f"[{level}] {title}\n{body}".strip()
        if self.webhook:
            try:  # 'text' for Slack/Teams, 'content' for Discord
                requests.post(self.webhook, json={"text": text, "content": text[:1900]}, timeout=10)
            except Exception as exc:  # notification failure must never crash the bot
                log.error("webhook failed: %s", exc)
        if self.smtp.get("enabled"):
            try:
                msg = EmailMessage()
                msg["Subject"] = f"[trading-bot {level}] {title}"
                msg["From"] = os.environ.get("QTR_SMTP_USER", "bot@localhost")
                msg["To"] = self.smtp["to"]
                msg.set_content(text)
                with smtplib.SMTP(self.smtp["host"], int(self.smtp.get("port", 587)), timeout=15) as s:
                    s.starttls()
                    user, pwd = os.environ.get("QTR_SMTP_USER"), os.environ.get("QTR_SMTP_PASSWORD")
                    if user and pwd:
                        s.login(user, pwd)
                    s.send_message(msg)
            except Exception as exc:
                log.error("email failed: %s", exc)

    def info(self, t, b=""):
        self.send("INFO", t, b)

    def warning(self, t, b=""):
        self.send("WARNING", t, b)

    def error(self, t, b=""):
        self.send("ERROR", t, b)

    def critical(self, t, b=""):
        self.send("CRITICAL", t, b)
