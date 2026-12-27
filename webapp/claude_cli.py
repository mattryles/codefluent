"""Ask Claude through the installed Claude Code CLI, using its own login.

This is the webapp's only route to a model. It needs no API key: usage counts
against whatever account `claude` is signed in to.
"""

import json
import os
import shutil
import subprocess
import tempfile

TIMEOUT_SECONDS = 180
SYSTEM_PROMPT = "You are a JSON API. Reply with only the output the user message asks for."

# With either of these set, the CLI bills the key instead of using its login.
_BILLING_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")

_FLAGS = [
    "--print",
    "--output-format", "json",
    "--system-prompt", SYSTEM_PROMPT,
    # Prompts contain untrusted session text, so the model gets no tools.
    "--tools", "",
    "--strict-mcp-config",
    # Skip the user's hooks, CLAUDE.md and skills: they would skew the scores.
    "--setting-sources", "",
    "--disable-slash-commands",
    # Otherwise each call would show up as a session for CodeFluent to analyse.
    "--no-session-persistence",
]


class ClaudeError(Exception):
    """A failed call. `status_code` mirrors the API's, when there was one."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def find_claude() -> str | None:
    """Return the path to the CLI, or None if it is not installed."""
    return shutil.which(os.environ.get("CODEFLUENT_CLAUDE_PATH") or "claude")


def ask_claude(prompt: str, model: str) -> str:
    """Send one prompt and return the reply text."""
    claude = find_claude()
    if not claude:
        raise ClaudeError(
            "Claude Code was not found. Install it, or set CODEFLUENT_CLAUDE_PATH to its full path."
        )

    env = {k: v for k, v in os.environ.items() if k not in _BILLING_VARS}
    env["MAX_THINKING_TOKENS"] = "0"

    # An empty working directory keeps project files and settings out of the call.
    with tempfile.TemporaryDirectory(prefix="codefluent-") as cwd:
        try:
            done = subprocess.run(
                [claude, *_FLAGS, "--model", model],
                # stdin, not an argument: arguments are visible in the process list.
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=TIMEOUT_SECONDS,
                cwd=cwd,
                env=env,
            )
        except subprocess.TimeoutExpired:
            raise ClaudeError(f"Claude Code did not reply within {TIMEOUT_SECONDS} seconds") from None

    return _read_reply(done)


def _read_reply(done: subprocess.CompletedProcess) -> str:
    try:
        reply = json.loads(done.stdout.strip().splitlines()[-1])
        text = reply["result"].strip()
    except (IndexError, KeyError, TypeError, AttributeError, json.JSONDecodeError):
        detail = done.stderr.strip()[-300:] or "no output"
        raise ClaudeError(f"Claude Code failed (exit {done.returncode}): {detail}") from None

    if reply.get("is_error") or done.returncode != 0:
        raise ClaudeError(text or "Claude Code reported an error", reply.get("api_error_status"))
    if not text:
        raise ClaudeError("Claude Code returned an empty reply")
    return text
