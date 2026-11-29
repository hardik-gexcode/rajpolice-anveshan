"""Opt-in delivery of reviewed notice drafts through an operator's SMTP relay."""
import base64
import os
import re
import smtplib
import ssl
import json
import subprocess
from email.message import EmailMessage
from getpass import getpass, GetPassWarning
from pathlib import Path
from tempfile import TemporaryDirectory
import warnings

ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")

def options():
    return all(os.environ.get("ANVESHAN_SMTP_" + key) for key in ("HOST", "USER", "PASSWORD"))

def delivery_mode(local):
    if options():
        return "smtp"
    if local and os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Outlook.Application\CLSID"):
                return "outlook"
        except OSError:
            pass
    return ""

def submit_to_outlook(to, cc, subject, body, attachment):
    command = r"""
$ErrorActionPreference = 'Stop'
$reader = [IO.StreamReader]::new([Console]::OpenStandardInput(), [Text.Encoding]::UTF8)
$draft = $reader.ReadToEnd() | ConvertFrom-Json
$outlook = New-Object -ComObject Outlook.Application
if ($outlook.Session.Accounts.Count -lt 1) { throw 'Outlook has no sending account.' }
$item = $outlook.CreateItem(0)
$item.To = $draft.to
$item.CC = $draft.cc
$item.Subject = $draft.subject
$item.Body = $draft.body
if ($draft.attachment) { $null = $item.Attachments.Add([string]$draft.attachment) }
$item.Send()
"""
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    with TemporaryDirectory(prefix="anveshan-notice-") as directory:
        path = Path(directory) / "notice-draft.pdf"
        if attachment:
            path.write_bytes(attachment)
        data = json.dumps({"to": "; ".join(to), "cc": "; ".join(cc), "subject": subject,
                           "body": body, "attachment": str(path) if attachment else ""})
        subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
                       input=data.encode("utf-8"), capture_output=True, timeout=14, check=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

def prompt_settings():
    if not os.isatty(0):
        raise ValueError("Run mail setup in an interactive terminal.")
    host = input("SMTP hostname: ").strip()
    port = input("SMTP implicit TLS port [465]: ").strip() or "465"
    user = input("SMTP login: ").strip()
    sender = input("Verified From address [SMTP login]: ").strip() or user
    if not re.fullmatch(r"[A-Za-z0-9.-]+", host) or not port.isascii() or not port.isdigit() or not 1 <= int(port) <= 65535:
        raise ValueError("Enter an SMTP hostname and implicit TLS port.")
    if not user or not ADDRESS.fullmatch(sender):
        raise ValueError("Enter the SMTP login and one verified From email address.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = getpass("SMTP password or provider app password: ")
    except GetPassWarning as error:
        raise ValueError("This terminal cannot securely prompt for the SMTP password.") from error
    if not password:
        raise ValueError("An SMTP password is required.")
    os.environ.update(ANVESHAN_SMTP_HOST=host, ANVESHAN_SMTP_PORT=port, ANVESHAN_SMTP_USER=user,
                      ANVESHAN_SMTP_FROM=sender, ANVESHAN_SMTP_PASSWORD=password)

def send_notice(data, mode="smtp"):
    if not isinstance(data, dict) or data.get("confirmed") is not True:
        raise ValueError("Confirm the recipient and message before sending.")
    def addresses(value):
        if not isinstance(value, str) or len(value) > 800 or any(c in value for c in "\r\n"):
            raise ValueError("Enter valid email addresses separated by commas.")
        items = list(dict.fromkeys(item.strip() for item in re.split(r"[,;]", value) if item.strip()))
        if any(not ADDRESS.fullmatch(item) for item in items):
            raise ValueError("Enter valid email addresses separated by commas.")
        return items
    to = addresses(data.get("to", ""))
    cc = [item for item in addresses(data.get("cc", "")) if item not in to]
    if not to or len(to) + len(cc) > 8:
        raise ValueError("Enter a recipient and no more than eight addresses in total.")
    subject, body = data.get("subject"), data.get("body")
    if not isinstance(subject, str) or not subject.strip() or len(subject) > 180 or any(c in subject for c in "\r\n"):
        raise ValueError("Enter a one-line subject up to 180 characters.")
    if not isinstance(body, str) or not body.strip() or len(body) > 12000:
        raise ValueError("Enter a message up to 12,000 characters.")
    attachment = data.get("pdf")
    binary = b""
    if attachment:
        if not isinstance(attachment, str) or len(attachment) > 2800000:
            raise ValueError("Attach a PDF up to 2 MB.")
        binary = base64.b64decode(attachment, validate=True)
        if len(binary) > 2 * 1024 * 1024 or not binary.startswith(b"%PDF-"):
            raise ValueError("Attach a PDF up to 2 MB.")
    if mode == "outlook":
        try:
            submit_to_outlook(to, cc, subject.strip(), body, binary)
        except (OSError, subprocess.SubprocessError) as error:
            raise RuntimeError("Outlook did not confirm submission. Check its Outbox and security prompts before retrying.") from error
        return {"accepted": len(to) + len(cc), "refused": [], "transport": "outlook"}
    if mode != "smtp" or not options():
        raise RuntimeError("Direct delivery needs an authorized sending account.")
    user = os.environ["ANVESHAN_SMTP_USER"]
    sender = addresses(os.environ.get("ANVESHAN_SMTP_FROM", user))
    if len(sender) != 1:
        raise ValueError("Configure one verified SMTP sender address.")
    message = EmailMessage()
    message["From"] = sender[0]
    message["To"] = ", ".join(to)
    if cc:
        message["Cc"] = ", ".join(cc)
    message["Subject"] = subject.strip()
    message.set_content(body)
    if binary:
        message.add_attachment(binary, maintype="application", subtype="pdf", filename="notice-draft.pdf")
    port = int(os.environ.get("ANVESHAN_SMTP_PORT", "465"))
    context = ssl.create_default_context()
    with smtplib.SMTP_SSL(os.environ["ANVESHAN_SMTP_HOST"], port, context=context, timeout=12) as relay:
        relay.login(user, os.environ["ANVESHAN_SMTP_PASSWORD"])
        refused = relay.send_message(message, to_addrs=to + cc)
    return {"accepted": len(to) + len(cc) - len(refused), "refused": list(refused)}
