"""Invitation delivery uses fake SMTP only; no external messages are sent."""
import smtplib

import pytest
from fastapi.testclient import TestClient

from conflab_api import app as api, invite_mail
from conflab_db import open_db, seed, auth, conference

BASE = "/api/admin/acl2026-fictional"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    for key in list(invite_mail.os.environ):
        if key.startswith("CONFLAB_SMTP_") or key in ("CONFLAB_PUBLIC_URL", "CONFLAB_MAIL_FROM"):
            monkeypatch.delenv(key)
    path = tmp_path / "test.db"
    with open_db(path) as conn:
        seed.seed(conn)
    conn.close()
    monkeypatch.setattr(api, "DB_PATH", str(path))
    c = TestClient(api.app)
    c.post("/api/login", json={"email": "organizer@example.com", "password": seed.PASSWORD})
    return c, path


@pytest.fixture
def smtp(setup, monkeypatch):
    calls, messages = [], []
    monkeypatch.setenv("CONFLAB_SMTP_USER", "sender@example.com")
    monkeypatch.setenv("CONFLAB_SMTP_PASSWORD", "secret-app-password")
    monkeypatch.setenv("CONFLAB_PUBLIC_URL", "https://conference.example.com")

    class FakeSMTP:
        def __init__(self, host, port, **kw): calls.append((host, port, kw))
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def ehlo(self): calls.append("ehlo")
        def starttls(self, **kw): calls.append("tls")
        def login(self, user, password): calls.append("login")
        def send_message(self, msg):
            # Delivery must happen after the account transaction commits.
            with open_db(setup[1]) as conn:
                assert conn.execute("SELECT id FROM user WHERE email = ?", (str(msg['To']),)).fetchone()
            conn.close()
            messages.append(msg)
            return {}
    monkeypatch.setattr(invite_mail.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(invite_mail.smtplib, "SMTP_SSL", FakeSMTP)
    return calls, messages, FakeSMTP


def add(c, email="invite@example.com", **extra):
    return c.post(BASE + "/members", json={"email": email, "name": "김초대", "role": "attendee", **extra})


def test_new_invitation_tls_content_and_password(setup, smtp):
    c, path = setup
    r = add(c, send_email=True)
    assert r.status_code == 200 and r.headers['cache-control'] == 'no-store'
    result = r.json()
    assert result['mail']['status'] == 'sent'
    calls, messages, _ = smtp
    assert calls[1:4] == ['ehlo', 'tls', 'ehlo'] and calls[4] == 'login'
    msg = messages[0]
    assert msg['To'] == 'invite@example.com' and 'ACL 2026' in str(msg['Subject'])
    body = msg.get_content()
    assert result['temp_password'] in body
    assert 'https://conference.example.com/app/#/c/acl2026-fictional/' in body
    with open_db(path) as conn:
        assert auth.login(conn, 'invite@example.com', result['temp_password'])
    conn.close()


def test_missing_configuration_and_opt_out(setup):
    c, _ = setup
    assert add(c, send_email=True).json()['mail']['status'] == 'not_configured'
    assert add(c, 'skip@example.com').json()['mail']['status'] == 'skipped'
    assert c.get(BASE + '/mail-status').json()['configured'] is False


def test_existing_account_keeps_password(setup, smtp):
    c, path = setup
    with open_db(path) as conn:
        auth.register(conn, 'existing@example.com', '기존', 'original-password')
    conn.close()
    r = add(c, 'existing@example.com', send_email=True).json()
    assert r['temp_password'] is None
    assert '기존 비밀번호로 로그인' in smtp[1][0].get_content()
    assert c.post(BASE + f"/members/{r['user']['id']}/invite", json={'reset_password': True}).status_code == 409


def test_csv_all_or_nothing_and_individual_delivery(setup, smtp):
    c, _ = setup
    header = 'email,name,role\n'
    r = c.post(BASE + '/members/csv', json={'send_email': True, 'text': header+'a@example.com,A,attendee\nbad,B,bad'})
    assert r.status_code == 422 and not smtp[1]
    assert not any(m['email'] == 'a@example.com' for m in c.get(BASE+'/members').json())
    r = c.post(BASE+'/members/csv', json={'send_email': True, 'text': header+'a@example.com,A,attendee\nb@example.com,B,speaker'})
    assert [x['mail']['status'] for x in r.json()] == ['sent', 'sent']
    assert [str(m['To']) for m in smtp[1]] == ['a@example.com', 'b@example.com']


def test_failure_preserves_account_and_redacts_errors(setup, smtp, monkeypatch, caplog):
    c, _ = setup
    def fail(self, *args): raise smtplib.SMTPAuthenticationError(535, b'secret-app-password')
    monkeypatch.setattr(smtp[2], 'login', fail)
    r = add(c, send_email=True)
    assert r.status_code == 200 and r.json()['mail']['status'] == 'failed'
    assert 'secret-app-password' not in r.text + caplog.text
    assert any(m['email'] == 'invite@example.com' for m in c.get(BASE+'/members').json())


def test_resend_and_explicit_reissue(setup, smtp):
    c, path = setup
    original = add(c).json()
    uid = original['user']['id']
    url = BASE + f'/members/{uid}/invite'
    r = c.post(url, json={}).json()
    assert r['temp_password'] is None and r['mail']['status'] == 'sent'
    r = c.post(url, json={'reset_password': True}).json()
    assert r['temp_password'] != original['temp_password']
    with open_db(path) as conn:
        assert auth.login(conn, 'invite@example.com', r['temp_password'])
        assert not auth.verify_password(original['temp_password'], conn.execute('SELECT password_hash FROM user WHERE id=?',(uid,)).fetchone()['password_hash'])
        other = conference.create_conference(conn, uid, slug='other', name='Other', start_date='2026-11-17', end_date='2026-11-17')
    conn.close()
    assert c.post(url, json={'reset_password': True}).status_code == 409
    assert c.post(url, json={}).json()['mail']['status'] == 'sent'


def test_permissions_and_foreign_member(setup, smtp):
    c, _ = setup
    uid = add(c).json()['user']['id']
    outsider = TestClient(api.app)
    assert outsider.post(BASE+f'/members/{uid}/invite',json={}).status_code == 401
    outsider.post('/api/login',json={'email':'attendee@example.com','password':seed.PASSWORD})
    assert outsider.post(BASE+f'/members/{uid}/invite',json={}).status_code == 403
    assert outsider.get(BASE+'/mail-status').status_code == 403
    outsider.post('/api/conferences',json={'slug':'other','name':'Other','start_date':'2026-11-17','end_date':'2026-11-17'})
    assert outsider.post(f'/api/admin/other/members/{uid}/invite',json={}).status_code == 404
    assert c.post(BASE+'/members/999999/invite',json={}).status_code == 404
    assert not smtp[1]


def test_ssl_and_configuration_errors(setup, smtp, monkeypatch):
    c, _ = setup
    monkeypatch.setenv('CONFLAB_SMTP_PORT','465')
    assert add(c,send_email=True).json()['mail']['status'] == 'sent'
    assert 'context' in smtp[0][0][2] and 'tls' not in smtp[0]
    monkeypatch.setenv('CONFLAB_SMTP_PORT','bad')
    assert add(c,'bad@example.com',send_email=True).json()['mail']['status'] == 'not_configured'
    assert 'secret-app-password' not in c.get(BASE+'/mail-status').text
