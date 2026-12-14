import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import gemini_key  # noqa: E402


def fake_security(code: int, out: str):
    def run(cmd, **kw):
        assert cmd[:2] == ["security", "find-generic-password"] and gemini_key.SERVICE in cmd
        return subprocess.CompletedProcess(cmd, code, stdout=out, stderr="")
    return run


def test_env_wins_over_keychain(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", " env-key \n")
    monkeypatch.setattr(subprocess, "run", fake_security(0, "chain-key\n"))
    assert gemini_key.gemini_key() == "env-key"


def test_keychain_when_no_env(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(subprocess, "run", fake_security(0, "chain-key\n"))
    assert gemini_key.gemini_key() == "chain-key"


@pytest.mark.parametrize("code,out", [(44, ""), (0, "  \n")])
def test_missing_key_stops_with_how_to(monkeypatch, code, out):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(subprocess, "run", fake_security(code, out))
    with pytest.raises(SystemExit, match="security add-generic-password"):
        gemini_key.gemini_key()


def test_claude_key_reads_its_own_keychain_entry(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    seen = []

    def run(cmd, **kw):
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="claude-key\n", stderr="")
    monkeypatch.setattr(subprocess, "run", run)
    assert gemini_key.claude_key() == "claude-key" and gemini_key.CLAUDE_SERVICE in seen[0]


def test_no_keychain_tool_on_windows_asks_for_the_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    def missing(cmd, **kw):
        raise FileNotFoundError("security")
    monkeypatch.setattr(subprocess, "run", missing)
    with pytest.raises(SystemExit, match="키가 없습니다"):
        gemini_key.claude_key()
