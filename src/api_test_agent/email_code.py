from __future__ import annotations

import email
import imaplib
import re
import time
from email.header import decode_header
from typing import Any, Dict, Iterable, Optional


class EmailCodeError(RuntimeError):
    pass


def fetch_email_code(config: Dict[str, Any], password: str) -> str:
    code_type = config.get("type", "imap")
    if code_type != "imap":
        raise EmailCodeError(f"不支持的 email_code.type：{code_type}")

    host = str(config.get("host", ""))
    port = int(config.get("port", 993))
    username = str(config.get("username", ""))
    mailbox = str(config.get("mailbox", "INBOX"))
    subject_keyword = str(config.get("subject_keyword", ""))
    sender_keyword = str(config.get("sender_keyword", ""))
    code_regex = str(config.get("code_regex", r"\d{6}"))
    wait_seconds = int(config.get("wait_seconds", 60))
    poll_interval_seconds = int(config.get("poll_interval_seconds", 5))
    max_messages = int(config.get("max_messages", 10))

    if not host or not username:
        raise EmailCodeError("email_code.host 和 email_code.username 必填")

    deadline = time.time() + wait_seconds
    last_error = ""
    while time.time() <= deadline:
        try:
            code = _try_fetch_code(
                host=host,
                port=port,
                username=username,
                password=password,
                mailbox=mailbox,
                subject_keyword=subject_keyword,
                sender_keyword=sender_keyword,
                code_regex=code_regex,
                max_messages=max_messages,
            )
            if code:
                return code
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        time.sleep(poll_interval_seconds)
    raise EmailCodeError(f"等待 {wait_seconds}s 后仍未读取到邮箱验证码。{last_error}")


def _try_fetch_code(
    host: str,
    port: int,
    username: str,
    password: str,
    mailbox: str,
    subject_keyword: str,
    sender_keyword: str,
    code_regex: str,
    max_messages: int,
) -> Optional[str]:
    with imaplib.IMAP4_SSL(host, port) as client:
        client.login(username, password)
        client.select(mailbox)
        status, data = client.search(None, "ALL")
        if status != "OK" or not data or not data[0]:
            return None
        ids = data[0].split()
        for message_id in reversed(ids[-max_messages:]):
            status, message_data = client.fetch(message_id, "(RFC822)")
            if status != "OK" or not message_data:
                continue
            raw = _first_message_bytes(message_data)
            if not raw:
                continue
            message = email.message_from_bytes(raw)
            subject = _decode_text(message.get("Subject", ""))
            sender = _decode_text(message.get("From", ""))
            if subject_keyword and subject_keyword not in subject:
                continue
            if sender_keyword and sender_keyword not in sender:
                continue
            body = _message_body(message)
            match = re.search(code_regex, subject + "\n" + body)
            if match:
                return match.group(1) if match.groups() else match.group(0)
    return None


def _first_message_bytes(message_data: Iterable[Any]) -> Optional[bytes]:
    for item in message_data:
        if isinstance(item, tuple) and isinstance(item[1], bytes):
            return item[1]
    return None


def _decode_text(value: str) -> str:
    chunks = []
    for text, charset in decode_header(value):
        if isinstance(text, bytes):
            chunks.append(text.decode(charset or "utf-8", errors="replace"))
        else:
            chunks.append(text)
    return "".join(chunks)


def _message_body(message: email.message.Message) -> str:
    parts = []
    if message.is_multipart():
        for part in message.walk():
            content_type = part.get_content_type()
            if content_type not in {"text/plain", "text/html"}:
                continue
            payload = part.get_payload(decode=True)
            if payload:
                parts.append(payload.decode(part.get_content_charset() or "utf-8", errors="replace"))
    else:
        payload = message.get_payload(decode=True)
        if payload:
            parts.append(payload.decode(message.get_content_charset() or "utf-8", errors="replace"))
    return "\n".join(parts)
