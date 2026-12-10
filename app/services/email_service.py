"""Serviço de envio de e-mails transacionais via SMTP."""
from __future__ import annotations

from email.message import EmailMessage
from email.utils import formataddr
import html
import logging
import smtplib
import ssl
from urllib.parse import quote

from ..core.config import Settings, settings

log = logging.getLogger("lucia.email")


def build_password_reset_url(token: str, frontend_url: str | None = None) -> str:
    base = (frontend_url if frontend_url is not None else settings.FRONTEND_URL).strip().rstrip("/")
    if not base:
        return ""
    return f"{base}/reset-password?token={quote(token, safe='')}"


def send_email(
    *,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
    smtp_settings: Settings | None = None,
) -> bool:
    """Envia um e-mail via SMTP (STARTTLS ou SSL). Retorna False se não configurado ou em erro."""
    cfg = smtp_settings or settings
    if not cfg.smtp_configured:
        log.warning("SMTP não configurado: e-mail '%s' não enviado.", subject)
        return False

    msg = EmailMessage()
    sender_email = cfg.smtp_from_address
    sender_name = cfg.SMTP_FROM_NAME.strip()
    msg["From"] = formataddr((sender_name, sender_email)) if sender_name else sender_email
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(text_body, subtype="plain", charset="utf-8")
    if html_body:
        msg.add_alternative(html_body, subtype="html", charset="utf-8")

    host = cfg.SMTP_HOST.strip()
    port = cfg.SMTP_PORT
    timeout = cfg.SMTP_TIMEOUT_SECONDS
    tls_context = ssl.create_default_context()

    try:
        if cfg.SMTP_USE_SSL:
            with smtplib.SMTP_SSL(host, port, timeout=timeout, context=tls_context) as server:
                if cfg.SMTP_USER:
                    server.login(cfg.SMTP_USER, cfg.SMTP_PASSWORD)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=timeout) as server:
                server.ehlo()
                if cfg.SMTP_USE_TLS:
                    server.starttls(context=tls_context)
                    server.ehlo()
                if cfg.SMTP_USER:
                    server.login(cfg.SMTP_USER, cfg.SMTP_PASSWORD)
                server.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError) as exc:
        log.warning("Falha ao enviar e-mail SMTP (%s:%s): %s", host, port, exc)
        return False


def send_password_reset_email(
    *,
    to_email: str,
    nome: str,
    token: str,
    expires_minutes: int,
    smtp_settings: Settings | None = None,
) -> bool:
    """Monta e dispara o e-mail com link e código de recuperação de senha."""
    cfg = smtp_settings or settings
    reset_url = build_password_reset_url(token, cfg.FRONTEND_URL)
    saudacao = nome.strip() or "usuário"
    saudacao_html = html.escape(saudacao)
    token_html = html.escape(token)

    link_text = f"\nAcesse o link abaixo para definir uma nova senha:\n{reset_url}\n" if reset_url else ""
    text_body = (
        f"Olá, {saudacao}!\n\n"
        "Recebemos uma solicitação para redefinir a senha da sua conta no Sistema Lucía.\n"
        f"{link_text}\n"
        f"Código de recuperação: {token}\n\n"
        f"Este código expira em {expires_minutes} minuto(s) e pode ser utilizado apenas uma vez.\n"
        "Se você não fez esta solicitação, ignore este e-mail — sua senha permanecerá inalterada.\n"
    )

    link_html = ""
    if reset_url:
        url_html = html.escape(reset_url, quote=True)
        link_html = (
            f'<p style="margin:20px 0;">'
            f'<a href="{url_html}" style="display:inline-block;padding:10px 18px;'
            f'background:#2563eb;color:#ffffff;text-decoration:none;border-radius:6px;'
            f'font-weight:600;">Redefinir minha senha</a></p>'
            f'<p style="font-size:13px;color:#475569;word-break:break-all;">'
            f'Se o botão não funcionar, copie e cole este endereço no navegador:<br>{url_html}</p>'
        )

    html_body = (
        "<!DOCTYPE html><html><body style=\"font-family:Arial,sans-serif;color:#0f172a;line-height:1.5;\">"
        f"<p>Olá, <strong>{saudacao_html}</strong>!</p>"
        "<p>Recebemos uma solicitação para redefinir a senha da sua conta no <strong>Sistema Lucía</strong>.</p>"
        f"{link_html}"
        f"<p><strong>Código de recuperação:</strong> <code>{token_html}</code></p>"
        f"<p style=\"font-size:13px;color:#475569;\">Este código expira em <strong>{expires_minutes} minuto(s)</strong> "
        "e pode ser utilizado apenas uma vez.</p>"
        "<p style=\"font-size:13px;color:#64748b;\">Se você não solicitou a redefinição, ignore este e-mail.</p>"
        "</body></html>"
    )

    return send_email(
        to_email=to_email,
        subject="Recuperação de senha — Sistema Lucía",
        text_body=text_body,
        html_body=html_body,
        smtp_settings=cfg,
    )
