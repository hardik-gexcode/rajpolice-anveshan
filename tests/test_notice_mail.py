import base64
import os
import unittest
from unittest.mock import patch

from anveshan.notice_mail import send_notice


class NoticeMailTests(unittest.TestCase):
    def test_outlook_submits_reviewed_notice_without_smtp(self):
        data = {"confirmed": True, "to": "recipient@example.org", "cc": "bank@example.org",
                "subject": "Draft for review", "body": "Synthetic case"}
        with patch("anveshan.notice_mail.submit_to_outlook") as submit:
            result = send_notice(data, "outlook")
            with self.assertRaises(ValueError):
                send_notice(data | {"confirmed": False}, "outlook")
        submit.assert_called_once_with(["recipient@example.org"], ["bank@example.org"],
                                       "Draft for review", "Synthetic case", b"")
        self.assertEqual(result, {"accepted": 2, "refused": [], "transport": "outlook"})

    def test_reviewed_notice_hands_off_to_tls_relay(self):
        settings = {"ANVESHAN_SMTP_HOST": "relay.example", "ANVESHAN_SMTP_USER": "officer@example.org",
                    "ANVESHAN_SMTP_PASSWORD": "fixture-secret"}
        data = {"confirmed": True, "to": "recipient@example.org", "cc": "bank@example.org, recipient@example.org",
                "subject": "Draft for review", "body": "Synthetic case",
                "pdf": base64.b64encode(b"%PDF-1.4\nfixture").decode()}
        with (
            patch.dict(os.environ, settings, clear=True),
            patch("anveshan.notice_mail.ssl.create_default_context") as tls,
            patch("anveshan.notice_mail.smtplib.SMTP_SSL") as smtp,
        ):
            relay = smtp.return_value.__enter__.return_value
            relay.send_message.return_value = {}
            result = send_notice(data)
        smtp.assert_called_once()
        self.assertEqual(smtp.call_args.args, ("relay.example", 465))
        self.assertIs(smtp.call_args.kwargs["context"], tls.return_value)
        message = relay.send_message.call_args.args[0]
        self.assertEqual(str(message["Cc"]), "bank@example.org")
        self.assertEqual(next(message.iter_attachments()).get_payload(decode=True), b"%PDF-1.4\nfixture")
        self.assertEqual(result, {"accepted": 2, "refused": []})

    def test_confirmation_and_header_validation_are_required(self):
        with patch("anveshan.notice_mail.smtplib.SMTP_SSL") as smtp:
            with self.assertRaises(ValueError):
                send_notice({"confirmed": False})
            with self.assertRaises(ValueError):
                send_notice({"confirmed": True, "to": "recipient@example.org\r\nBcc: extra@example.org"})
        smtp.assert_not_called()
