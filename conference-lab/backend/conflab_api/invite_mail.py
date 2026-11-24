"""SMTP invitation delivery. Never log credentials, message bodies, or raw SMTP errors.

The SMTP account belongs to the operator, and anyone who logs in can create a conference and become
its organizer. So only accounts the operator lists in CONFLAB_MAIL_SENDERS may send. An account made
by an invitation never counts as a sender even when listed, because whoever invited it saw (or can
reset) its password, and the invitation routes refuse to create accounts for listed addresses.
Sends are capped per sending account, per recipient and for the whole SMTP account (in memory,
reset when the API restarts). A send that fails gives its slot back.
"""
import os
import re
import smtplib
import ssl
import threading
import time
from collections import deque
from email.message import EmailMessage
from urllib.parse import urlsplit

from conflab_db.members import valid_email

ROLE_KO = {"organizer": "주최자", "host": "세션 호스트", "speaker": "발표자", "attendee": "참가자"}
SENDERS_ENV = "CONFLAB_MAIL_SENDERS"
SMTP_DAILY_LIMIT = 400      # SMTP 계정 전체가 24시간에 (Gmail 개인 계정 하루 한도 약 500통보다 낮게)
SENDER_DAILY_LIMIT = 200    # 보내는 주최자 계정 하나가 24시간에
RECIPIENT_HOURLY_LIMIT = 3  # 한 수신 주소에 한 시간에
_DAY, _HOUR = 24 * 3600, 3600
_sent: dict[tuple[str, str], deque] = {}
_sent_lock = threading.Lock()


def settings() -> dict:
    user = os.environ.get("CONFLAB_SMTP_USER", "").strip()
    password = os.environ.get("CONFLAB_SMTP_PASSWORD", "")
    url = os.environ.get("CONFLAB_PUBLIC_URL", "http://localhost:8000").rstrip("/")
    host = os.environ.get("CONFLAB_SMTP_HOST", "smtp.gmail.com").strip()
    sender = (os.environ.get("CONFLAB_MAIL_FROM") or user).strip()
    port = int(os.environ.get("CONFLAB_SMTP_PORT", "587"))
    parsed = urlsplit(url)
    if (port not in (465, 587) or parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or any(c in user + sender + host + url for c in "\r\n")):
        raise ValueError("invalid mail settings")
    return dict(user=user, password=password, url=url, host=host, sender=sender, port=port)


def allowed_senders() -> set[str]:
    return {e.lower() for e in re.split(r"[,\s]+", os.environ.get(SENDERS_ENV, "")) if e}


def _smtp_status() -> dict:
    try:
        cfg = settings()
    except (ValueError, TypeError):
        return {"configured": False, "message": "메일 환경 변수 설정을 확인해 주세요."}
    configured = bool(cfg["user"] and cfg["password"] and cfg["sender"])
    local = urlsplit(cfg["url"]).hostname in ("localhost", "127.0.0.1", "::1")
    return {"configured": configured, "public_url": cfg["url"], "local_url": local,
            "message": ("메일 설정이 없어 발송할 수 없어요. 로그인 정보를 직접 전달하세요." if not configured
                        else "초대 링크가 localhost라 다른 컴퓨터에서는 열 수 없어요." if local
                        else "초대 메일을 보낼 수 있어요.")}


def status(sender: dict) -> dict:
    """Whether this organizer can send invitations now. sender = {"email", "invited"} of the logged-in user."""
    state = _smtp_status()
    if state["configured"] and (sender["invited"] or sender["email"].strip().lower() not in allowed_senders()):
        state = {**state, "configured": False, "allowed": False,
                 "message": f"운영자가 허용한 계정({SENDERS_ENV}, 초대로 만든 계정 제외)만 초대 메일을 보낼 수 있어요."
                            " 로그인 정보를 직접 전달하세요."}
    return state


def _admit(sender_email: str, recipient: str) -> tuple[list, str | None]:
    """Take one send from every limit. Returns (slots to give back on failure, None) or ([], why not)."""
    now = time.monotonic()
    smtp_user = os.environ.get("CONFLAB_SMTP_USER", "").strip().lower()
    windows = ((("smtp", smtp_user), _DAY, SMTP_DAILY_LIMIT,
                "오늘 보낼 수 있는 초대 메일을 모두 보냈어요. 내일 다시 보내세요."),
               (("sender", sender_email.strip().lower()), _DAY, SENDER_DAILY_LIMIT,
                f"이 계정은 24시간에 초대 메일 {SENDER_DAILY_LIMIT}통까지 보낼 수 있어요. 나중에 다시 보내세요."),
               (("to", recipient.lower()), _HOUR, RECIPIENT_HOURLY_LIMIT,
                f"같은 주소에는 한 시간에 {RECIPIENT_HOURLY_LIMIT}번까지 보낼 수 있어요. 나중에 다시 보내세요."))
    with _sent_lock:
        for key, span, limit, message in windows:
            q = _sent.get(key)
            while q and now - q[0] >= span:
                q.popleft()
            if q is not None and not q:
                del _sent[key]
            elif q is not None and len(q) >= limit:
                return [], message
        for key, *_ in windows:
            _sent.setdefault(key, deque()).append(now)
    return [(key, now) for key, *_ in windows], None


def _give_back(slots: list) -> None:
    with _sent_lock:
        for key, stamp in slots:
            q = _sent.get(key)
            if q is not None:
                try:
                    q.remove(stamp)
                except ValueError:
                    pass
                if not q:
                    del _sent[key]


def send_invitation(conf: dict, member: dict, temp_password: str | None = None) -> dict:
    state = _smtp_status()
    if not state["configured"]:
        return {"status": "not_configured", "message": state["message"]}
    try:
        cfg = settings()
        msg = EmailMessage()
        msg["From"], msg["To"] = cfg["sender"], member["email"]
        msg["Subject"] = f"[Conference Lab] {conf['name']} 초대"
        credentials = (f"임시 비밀번호: {temp_password}\n이전에 받은 임시 비밀번호가 있다면 새 비밀번호를 사용하세요."
                       if temp_password else "기존 비밀번호로 로그인하세요. 비밀번호는 변경되지 않았습니다.")
        msg.set_content(
            f"{member['name']}님, {conf['name']}에 초대합니다.\n\n"
            f"기간: {conf['start_date']} ~ {conf['end_date']}\n"
            f"장소: {conf.get('venue') or '미정'} {conf.get('address') or ''}\n"
            f"역할: {ROLE_KO.get(member['role'], member['role'])}\n"
            f"접속: {cfg['url']}/app/#/c/{conf['slug']}/\n"
            f"로그인 이메일: {member['email']}\n{credentials}\n\n"
            "이 메일에는 로그인 정보가 포함될 수 있으니 다른 사람에게 전달하지 마세요.\n")
        context = ssl.create_default_context()
        factory = smtplib.SMTP_SSL if cfg["port"] == 465 else smtplib.SMTP
        kwargs = {"timeout": 10}
        if cfg["port"] == 465:
            kwargs["context"] = context
        with factory(cfg["host"], cfg["port"], **kwargs) as smtp:
            if cfg["port"] == 587:
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
            smtp.login(cfg["user"], cfg["password"])
            refused = smtp.send_message(msg)
            if refused:
                return {"status": "failed", "message": "수신 주소가 거부됐어요. 이메일 주소를 확인해 주세요."}
        return {"status": "sent", "message": "메일 서버가 발송을 접수했어요. 받은편지함과 스팸함을 확인하세요."}
    except smtplib.SMTPAuthenticationError:
        return {"status": "failed", "message": "메일 서버 인증 실패. 발신 계정과 앱 비밀번호를 확인해 주세요."}
    except (smtplib.SMTPException, OSError, ValueError, TypeError):
        return {"status": "failed", "message": "메일 발송을 확인하지 못했어요. 서버 설정과 수신 주소를 확인한 뒤 다시 보내세요."}


def _checked_send(conf: dict, member: dict, temp_password: str | None, sender: dict) -> dict:
    state = status(sender)
    if not state["configured"]:
        return {"status": "not_allowed" if state.get("allowed") is False else "not_configured",
                "message": state["message"]}
    if not valid_email(member["email"]):  # 주소 검사 전에 만든 계정의 '주소 여러 개' 이메일
        return {"status": "failed", "message": "수신 주소가 주소 하나가 아니라 보내지 않았어요. 이메일을 고친 뒤 다시 보내세요."}
    slots, limited = _admit(sender["email"], member["email"])
    if limited:
        return {"status": "limited", "message": limited}
    result = send_invitation(conf, member, temp_password)
    if result["status"] != "sent":
        _give_back(slots)  # 보내지 못했으면 횟수에서 빼지 않는다 (앱 비밀번호를 고친 뒤 바로 다시 보낼 수 있게)
    return result


def deliver(conf: dict, result: dict, enabled: bool, sender: dict) -> dict:
    member = {**result.get("user", result), "role": result["role"]}
    result["mail"] = (_checked_send(conf, member, result.get("temp_password"), sender) if enabled
                      else {"status": "skipped", "message": "메일을 보내지 않았어요."})
    return result
