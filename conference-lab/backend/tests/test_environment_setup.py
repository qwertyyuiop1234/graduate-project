"""Shared launcher paths and optional mail sender configuration."""
import importlib.util
from pathlib import Path

from conflab_api import invite_mail


def test_relative_paths_use_repository_root_and_preserve_keys():
    path = Path(__file__).resolve().parents[2] / 'run.py'
    spec = importlib.util.spec_from_file_location('conflab_launcher', path)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    env = {'CONFLAB_DB': 'conference-lab/backend/test.db', 'CONFLAB_DATA': '/tmp/data', 'GEMINI_API_KEY': 'fake-key'}
    result = runner.normalized_env(env)
    assert result['CONFLAB_DB'] == str(runner.ROOT / env['CONFLAB_DB'])
    assert result['CONFLAB_DATA'] == '/tmp/data'
    assert result['GEMINI_API_KEY'] == 'fake-key'
    assert env['CONFLAB_DB'] == 'conference-lab/backend/test.db'


def test_blank_optional_sender_uses_smtp_user(monkeypatch):
    monkeypatch.setenv('CONFLAB_MAIL_FROM', '')
    monkeypatch.setenv('CONFLAB_SMTP_USER', 'test@example.com')
    monkeypatch.setenv('CONFLAB_SMTP_PORT', '587')
    monkeypatch.setenv('CONFLAB_PUBLIC_URL', 'http://localhost:8000')
    assert invite_mail.settings()['sender'] == 'test@example.com'
