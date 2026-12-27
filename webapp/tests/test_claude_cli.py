"""Tests for the Claude Code CLI wrapper, run against a stand-in executable."""

import json
import sys

import pytest

import claude_cli
from claude_cli import ClaudeError, ask_claude

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="stand-in is a POSIX script")


@pytest.fixture()
def fake_claude(tmp_path, monkeypatch):
    """Install a stand-in `claude` that records how it was called."""
    seen = tmp_path / "seen.json"

    def install(stdout="", stderr="", code=0, sleep=0):
        script = tmp_path / "claude"
        script.write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys, time\n"
            f"json.dump({{'args': sys.argv[1:], 'stdin': sys.stdin.read(), 'env': dict(os.environ),"
            f" 'files': os.listdir('.')}}, open({str(seen)!r}, 'w'))\n"
            f"time.sleep({sleep})\n"
            f"sys.stdout.write({stdout!r})\n"
            f"sys.stderr.write({stderr!r})\n"
            f"sys.exit({code})\n"
        )
        script.chmod(0o755)
        monkeypatch.setenv("CODEFLUENT_CLAUDE_PATH", str(script))
        return lambda: json.loads(seen.read_text())

    return install


def reply(text, **extra):
    return json.dumps({"type": "result", "is_error": False, "result": text, **extra})


def test_returns_reply_text(fake_claude):
    fake_claude(reply('  {"ok": true}\n'))
    assert ask_claude("hi", model="m") == '{"ok": true}'


def test_prompt_goes_through_stdin_not_arguments(fake_claude):
    seen = fake_claude(reply("ok"))
    ask_claude("private; $(rm -rf /) £", model="some-model")
    call = seen()
    assert call["stdin"] == "private; $(rm -rf /) £"
    assert not any("private" in a for a in call["args"])
    assert call["args"][call["args"].index("--model") + 1] == "some-model"


def test_call_is_isolated(fake_claude):
    seen = fake_claude(reply("ok"))
    ask_claude("hi", model="m")
    call = seen()
    args = call["args"]
    assert args[args.index("--tools") + 1] == ""
    assert args[args.index("--setting-sources") + 1] == ""
    assert {"--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"} <= set(args)
    assert call["files"] == []


def test_api_keys_are_not_passed_on(fake_claude, monkeypatch):
    seen = fake_claude(reply("ok"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-value")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "test-value")
    ask_claude("hi", model="m")
    assert not {"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"} & set(seen()["env"])


def test_reported_error_keeps_status_code(fake_claude):
    fake_claude(json.dumps({"is_error": True, "result": "Usage limit", "api_error_status": 429}), code=1)
    with pytest.raises(ClaudeError, match="Usage limit") as e:
        ask_claude("hi", model="m")
    assert e.value.status_code == 429


@pytest.mark.parametrize("stdout", ["", "not json", "[]", '{"type": "result"}'])
def test_unreadable_output_reports_stderr(fake_claude, stdout):
    fake_claude(stdout, stderr="something broke", code=2)
    with pytest.raises(ClaudeError, match="exit 2.*something broke"):
        ask_claude("hi", model="m")


def test_empty_reply_is_an_error(fake_claude):
    fake_claude(reply(""))
    with pytest.raises(ClaudeError, match="empty reply"):
        ask_claude("hi", model="m")


def test_timeout(fake_claude, monkeypatch):
    fake_claude(reply("late"), sleep=5)
    monkeypatch.setattr(claude_cli, "TIMEOUT_SECONDS", 0.5)
    with pytest.raises(ClaudeError, match="did not reply"):
        ask_claude("hi", model="m")


def test_missing_cli(monkeypatch):
    monkeypatch.setenv("CODEFLUENT_CLAUDE_PATH", "/nonexistent/claude")
    assert claude_cli.find_claude() is None
    with pytest.raises(ClaudeError, match="not found"):
        ask_claude("hi", model="m")
