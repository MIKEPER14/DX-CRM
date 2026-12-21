"""Email do sistema (ex.: recuperação de palavra-passe). Sem SMTP_HOST configurado não envia nada."""
import logging
import smtplib
import ssl
from email.message import EmailMessage

from ..config import get_settings

log = logging.getLogger("dx.mailer")


def configured() -> bool:
    s = get_settings()
    return bool(s.smtp_host and s.smtp_from)


def _smtp(host: str, port: int):  # substituído nos testes
    return smtplib.SMTP(host, port, timeout=20) if port != 465 else smtplib.SMTP_SSL(
        host, port, timeout=20, context=ssl.create_default_context())


def send(to: str, subject: str, text: str) -> bool:
    s = get_settings()
    if not configured():
        log.info("Email do sistema não configurado: mensagem para %s não enviada.", to)
        return False
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject
    msg.set_content(text)
    with _smtp(s.smtp_host, s.smtp_port) as smtp:
        if s.smtp_port != 465 and s.smtp_starttls:
            smtp.starttls(context=ssl.create_default_context())
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password)
        smtp.send_message(msg)
    return True
