from email.message import EmailMessage
from unittest import TestCase, mock
import socket

import smtp_transport


class SMTPTransportTests(TestCase):
    @mock.patch("smtp_transport.IPv4SMTP_SSL")
    @mock.patch("smtp_transport.IPv4SMTP")
    def test_587_uses_tls_before_authentication(self, client, fallback):
        smtp = client.return_value.__enter__.return_value
        smtp.send_message.return_value = {}
        message = EmailMessage()
        smtp_transport.send_qq_message("test@example.com", "fake-test-only", message)
        client.assert_called_once_with("smtp.qq.com", 587, timeout=10)
        names = [call[0] for call in smtp.method_calls]
        self.assertLess(names.index("starttls"), names.index("login"))
        self.assertTrue(smtp.starttls.call_args.kwargs["context"].check_hostname)
        fallback.assert_not_called()

    @mock.patch("smtp_transport.socket.socket")
    @mock.patch("smtp_transport.socket.getaddrinfo")
    def test_ipv4_connection_closes_failed_address_and_tries_next(self, resolve, sockets):
        resolve.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.1", 587)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.2", 587)),
        ]
        bad, good = mock.Mock(), mock.Mock()
        bad.connect.side_effect = TimeoutError()
        sockets.side_effect = [bad, good]
        smtp = smtp_transport.IPv4SMTP(timeout=10)
        self.assertIs(smtp._get_socket("smtp.qq.com", 587, 10), good)
        resolve.assert_called_once_with("smtp.qq.com", 587, socket.AF_INET, socket.SOCK_STREAM)
        bad.close.assert_called_once()
        good.connect.assert_called_once_with(("192.0.2.2", 587))
