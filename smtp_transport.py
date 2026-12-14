"""QQ SMTP with verified TLS; never retry an ambiguous message submission."""
from __future__ import annotations

import smtplib
import socket
import ssl
from email.message import EmailMessage


class IPv4SMTP(smtplib.SMTP):
    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        addresses = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
        last_error: OSError | None = None
        for family, kind, protocol, _, address in addresses:
            connection = socket.socket(family, kind, protocol)
            connection.settimeout(timeout)
            try:
                connection.connect(address)
                return connection
            except OSError as exc:
                last_error = exc
                connection.close()
        raise last_error or OSError("QQ SMTP has no usable IPv4 address")


class IPv4SMTP_SSL(smtplib.SMTP_SSL, IPv4SMTP):
    pass


def send_qq_message(address: str, auth_code: str, message: EmailMessage) -> None:
    context = ssl.create_default_context()
    # Fallback only during connection setup, not after authentication or DATA.
    connected = False
    accepted = False
    try:
        with IPv4SMTP("smtp.qq.com", 587, timeout=10) as smtp:
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
            connected = True
            smtp.login(address, auth_code)
            if smtp.send_message(message):
                raise RuntimeError("One or more recipients were refused")
            accepted = True
        return
    except (smtplib.SMTPException, OSError) as exc:
        if accepted:
            return
        if connected:
            raise RuntimeError("QQ SMTP authentication or submission failed") from None
        print(f"QQ SMTP port 587 failed ({type(exc).__name__}); trying port 465", flush=True)

    try:
        with IPv4SMTP_SSL("smtp.qq.com", 465, context=context, timeout=10) as smtp:
            smtp.login(address, auth_code)
            if smtp.send_message(message):
                raise RuntimeError("One or more recipients were refused")
            accepted = True
    except (smtplib.SMTPException, OSError) as exc:
        if accepted:
            return
        raise RuntimeError(f"QQ SMTP failed on ports 587 and 465 ({type(exc).__name__})") from None
