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
        if key.startswith("CONFLAB_SMTP_") or key in ("CONFLAB_PUBLIC_URL", "CONFLAB_MAIL_FROM", invite_mail.SENDERS_ENV):
            monkeypatch.delenv(key)
    monkeypatch.setattr(invite_mail, "_sent", {})  # 발송 횟수 제한은 테스트마다 새로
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
    monkeypatch.setenv(invite_mail.SENDERS_ENV, "someone@example.com, Organizer@Example.com")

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


def users(path):
    with open_db(path) as conn:
        n = conn.execute("SELECT COUNT(*) AS n FROM user").fetchone()['n']
    conn.close()
    return n


def test_one_address_per_member(setup, smtp):
    c, path = setup
    before = users(path)
    for bad in ("a@example.com, b@example.com", "a@example.com;b@example.com", "Name <a@example.com>",
                "a b@example.com", "a@example", "a@@example.com", ".a@example.com"):
        assert add(c, bad, send_email=True).status_code == 422, bad
    r = c.post(BASE + '/members/csv', json={'send_email': True, 'text': 'email,name,role\n"a@example.com, b@example.com",A,attendee'})
    assert r.status_code == 422 and '주소 하나만' in r.json()['detail']
    assert users(path) == before and not smtp[1]  # 계정도 메일도 없음
    assert add(c, "o'brien+conf@mail.example.co.kr", send_email=True).json()['mail']['status'] == 'sent'
    assert [str(m['To']) for m in smtp[1]] == ["o'brien+conf@mail.example.co.kr"]


def test_existing_account_with_old_style_email_can_still_join(setup, smtp):
    c, path = setup
    with open_db(path) as conn:
        auth.register(conn, 'old@localhost', '예전 계정', 'old-password')
    conn.close()
    r = add(c, 'old@localhost', send_email=True)
    assert r.status_code == 200 and r.json()['created'] is False
    assert r.json()['mail']['status'] == 'failed' and not smtp[1]  # 주소 형식이 맞지 않으면 보내지는 않는다


def test_stored_multi_address_account_is_not_mailed(setup, smtp):
    c, path = setup
    with open_db(path) as conn:  # 주소 검사가 생기기 전에 만든 계정
        uid = auth.register(conn, 'a@example.com, b@example.com', '옛 계정', 'old-password')['id']
        conf_id = conn.execute("SELECT id FROM conference WHERE slug = 'acl2026-fictional'").fetchone()['id']
        conn.execute("INSERT INTO conference_member(conference_id, user_id, role) VALUES (?, ?, 'attendee')", (conf_id, uid))
        conn.commit()
    conn.close()
    r = c.post(BASE + f'/members/{uid}/invite', json={}).json()
    assert r['mail']['status'] == 'failed' and not smtp[1]


def test_only_listed_organizers_send(setup, smtp, monkeypatch):
    c, _ = setup
    monkeypatch.setenv(invite_mail.SENDERS_ENV, 'someone@example.com')
    r = add(c, send_email=True).json()
    assert r['mail']['status'] == 'not_allowed' and r['temp_password']  # 등록은 되고 비밀번호는 화면으로
    state = c.get(BASE + '/mail-status').json()
    assert state['configured'] is False and invite_mail.SENDERS_ENV in state['message']
    monkeypatch.delenv(invite_mail.SENDERS_ENV)
    assert add(c, 'two@example.com', send_email=True).json()['mail']['status'] == 'not_allowed'
    # 로그인만 하면 누구나 학회를 만들어 주최자가 되지만, 운영자 Gmail로 메일을 보낼 수는 없다
    monkeypatch.setenv(invite_mail.SENDERS_ENV, 'organizer@example.com')
    att = TestClient(api.app)
    att.post('/api/login', json={'email': 'attendee@example.com', 'password': seed.PASSWORD})
    assert att.post('/api/conferences', json={'slug': 'mine', 'name': '내 학회', 'start_date': '2026-11-17',
                                              'end_date': '2026-11-17'}).status_code == 200
    r = att.post('/api/admin/mine/members', json={'email': 'victim@example.com', 'name': 'V', 'role': 'attendee',
                                                  'send_email': True}).json()
    assert r['mail']['status'] == 'not_allowed'
    r = att.post('/api/admin/mine/members/csv', json={'send_email': True, 'text': 'victim2@example.com,V2'}).json()
    assert [x['mail']['status'] for x in r] == ['not_allowed']
    assert att.get('/api/admin/mine/mail-status').json()['configured'] is False
    assert not smtp[1]


def test_invited_accounts_never_send_even_if_listed(setup, smtp, monkeypatch):
    c, path = setup
    att = TestClient(api.app)
    att.post('/api/login', json={'email': 'attendee@example.com', 'password': seed.PASSWORD})
    att.post('/api/conferences', json={'slug': 'mine', 'name': '내 학회', 'start_date': '2026-11-17',
                                       'end_date': '2026-11-17'})
    monkeypatch.setenv(invite_mail.SENDERS_ENV, 'organizer@example.com, ops@example.org')
    before = users(path)
    # 허용된 주소로 계정을 만들면 그 비밀번호를 초대한 사람이 받는다 → 막는다 (한 명이든 CSV든)
    r = att.post('/api/admin/mine/members', json={'email': 'OPS@example.org', 'name': 'O', 'role': 'attendee'})
    assert r.status_code == 409 and 'temp_password' not in r.text
    r = att.post('/api/admin/mine/members/csv', json={'text': 'a@example.com,A\nops@example.org,O'})
    assert r.status_code == 409 and users(path) == before
    # 허용 목록에 들기 전에 초대로 만들어진 계정: 비밀번호를 아는 사람이 있으므로 보내지 못한다
    monkeypatch.setenv(invite_mail.SENDERS_ENV, 'organizer@example.com')
    made = add(c, 'later@example.org').json()
    monkeypatch.setenv(invite_mail.SENDERS_ENV, 'organizer@example.com, later@example.org')
    later = TestClient(api.app)
    assert later.post('/api/login', json={'email': 'later@example.org', 'password': made['temp_password']}).status_code == 200
    later.post('/api/conferences', json={'slug': 'later-conf', 'name': 'L', 'start_date': '2026-11-17',
                                         'end_date': '2026-11-17'})
    assert later.get('/api/admin/later-conf/mail-status').json()['configured'] is False
    r = later.post('/api/admin/later-conf/members', json={'email': 'x@example.com', 'name': 'X', 'role': 'attendee',
                                                          'send_email': True}).json()
    assert r['mail']['status'] == 'not_allowed' and not smtp[1]


def test_send_limits(setup, smtp, monkeypatch):
    c, _ = setup
    uid = add(c, send_email=True).json()['user']['id']
    url = BASE + f'/members/{uid}/invite'
    assert [c.post(url, json={}).json()['mail']['status'] for _ in range(3)] == ['sent', 'sent', 'limited']
    assert len(smtp[1]) == invite_mail.RECIPIENT_HOURLY_LIMIT
    monkeypatch.setattr(invite_mail, 'SENDER_DAILY_LIMIT', 5)
    r = c.post(BASE + '/members/csv', json={'send_email': True,
                                            'text': 'email,name,role\nb@example.com,B,attendee\nc@example.com,C,attendee\nd@example.com,D,attendee'})
    assert [x['mail']['status'] for x in r.json()] == ['sent', 'sent', 'limited']
    assert len(smtp[1]) == 5
    monkeypatch.setattr(invite_mail, 'SENDER_DAILY_LIMIT', 100)
    monkeypatch.setattr(invite_mail, 'SMTP_DAILY_LIMIT', 6)  # Gmail 계정 전체 상한
    statuses = [add(c, f'z{i}@example.com', send_email=True).json()['mail'] for i in range(2)]
    assert [m['status'] for m in statuses] == ['sent', 'limited'] and '오늘' in statuses[1]['message']


def test_failed_send_gives_its_slot_back(setup, smtp, monkeypatch):
    c, _ = setup
    login = smtp[2].login
    def fail(self, *args): raise smtplib.SMTPAuthenticationError(535, b'bad')
    monkeypatch.setattr(smtp[2], 'login', fail)
    uid = add(c, send_email=True).json()['user']['id']
    url = BASE + f'/members/{uid}/invite'
    assert [c.post(url, json={}).json()['mail']['status'] for _ in range(4)] == ['failed'] * 4
    monkeypatch.setattr(smtp[2], 'login', login)  # 앱 비밀번호를 고친 뒤
    assert c.post(url, json={}).json()['mail']['status'] == 'sent'


def test_limit_window_moves_on(setup, smtp, monkeypatch):
    c, _ = setup
    now = [1000.0]
    monkeypatch.setattr(invite_mail.time, 'monotonic', lambda: now[0])
    uid = add(c, send_email=True).json()['user']['id']
    url = BASE + f'/members/{uid}/invite'
    assert [c.post(url, json={}).json()['mail']['status'] for _ in range(3)] == ['sent', 'sent', 'limited']
    now[0] += 3600
    assert c.post(url, json={}).json()['mail']['status'] == 'sent'
