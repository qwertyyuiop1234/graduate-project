"""SMTP invitation delivery. Never log credentials, message bodies, or raw SMTP errors."""
import os
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import urlsplit

ROLE_KO = {"organizer": "주최자", "host": "세션 호스트", "speaker": "발표자", "attendee": "참가자"}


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


def status() -> dict:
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


def send_invitation(conf: dict, member: dict, temp_password: str | None = None) -> dict:
    state = status()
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


def deliver(conf: dict, result: dict, enabled: bool) -> dict:
    member = {**result.get("user", result), "role": result["role"]}
    result["mail"] = (send_invitation(conf, member, result.get("temp_password")) if enabled
                      else {"status": "skipped", "message": "메일을 보내지 않았어요."})
    return result
