import re
import time

import pytest

from envvalet import fingerprint
from envvalet.files import FileKind
from envvalet.fingerprint import Fingerprinter
from envvalet.masker import mask
from envvalet.parser import parse
from tests import fakes

FP = Fingerprinter(key=b"k" * 32)


def run(text: str, kind: FileKind):
    return mask(parse(text), kind, FP)


def secrets_env() -> tuple[str, list[str]]:
    """A tricky .env and the secret values that must never appear in the output."""
    s = {
        "openai": fakes.openai(),
        "anthropic": fakes.anthropic(),
        "aws": fakes.aws_access_key(),
        "aws_secret": fakes.random_secret(),
        "github": fakes.github(),
        "stripe": fakes.stripe_live(),
        "webhook": fakes.slack_webhook(),
        "pem": fakes.private_key_block(),
        "old": fakes.openai(),
        "dbpw": "Sup3rS3cretPw",
    }
    text = (
        "# config\n"
        "PORT=8080\n"
        "DEBUG=true\n"
        f"OPENAI_API_KEY={s['openai']}\n"
        f"ANTHROPIC_API_KEY='{s['anthropic']}'\n"
        f"export AWS_ACCESS_KEY_ID={s['aws']}\n"
        f'AWS_SECRET_ACCESS_KEY="{s["aws_secret"]}" # prod\n'
        f"GITHUB_TOKEN={s['github']}\n"
        f"STRIPE_SECRET_KEY={s['stripe']}\n"
        f"DATABASE_URL=postgres://app:{s['dbpw']}@db.internal:5432/app\n"
        "DB_PASSWORD=hunter2\n"
        "ADMIN_PIN=4821\n"
        "JWT_SECRET='correct horse battery staple'\n"
        "MAX_WORKERS=4\n"
        f'PRIVATE_KEY="{s["pem"]}"\n'
        f"SLACK_WEBHOOK={s['webhook']}\n"
        f"# OLD_OPENAI_KEY={s['old']}\n"
        "EMPTY=\n"
        "this line is not an assignment\n"
    )
    values = [*s.values(), "hunter2", "4821", "correct horse battery staple", "MAX_WORKERS=4"]
    return text, values


def test_secrets_file_never_shows_a_secret():
    text, values = secrets_env()
    out = run(text, FileKind.SECRETS).text
    for v in values:
        for part in v.splitlines():
            assert part not in out, f"leaked: {part[:12]}..."


def test_secrets_file_keeps_structure():
    text, _ = secrets_env()
    out = run(text, FileKind.SECRETS).text
    assert "# config\nPORT=8080\nDEBUG=true\n" in out
    assert "export AWS_ACCESS_KEY_ID=<masked:aws-access-key fp:" in out
    assert re.search(r"OPENAI_API_KEY=<masked:openai-key fp:[0-9a-f]{6}>\n", out)
    assert re.search(r"ANTHROPIC_API_KEY=<masked:anthropic-key fp:[0-9a-f]{6}>\n", out)
    assert re.search(r"AWS_SECRET_ACCESS_KEY=<masked fp:[0-9a-f]{6}> # prod\n", out)
    assert re.search(
        r"DATABASE_URL=postgres://app:<masked fp:[0-9a-f]{6}>@db.internal:5432/app", out
    )
    assert re.search(r"PRIVATE_KEY=<masked:private-key fp:[0-9a-f]{6}>\n", out)
    assert re.search(r"# OLD_OPENAI_KEY=<masked:openai-key fp:[0-9a-f]{6}>\n", out)
    assert "EMPTY=\n" in out
    assert "<masked line>" in out


def test_key_info():
    text, _ = secrets_env()
    keys = {k.key: k for k in run(text, FileKind.SECRETS).keys}
    assert keys["PORT"].status == "clear"
    assert keys["EMPTY"].status == "empty"
    assert keys["DB_PASSWORD"].status == "masked"
    assert keys["DB_PASSWORD"].fingerprint == FP("hunter2")
    assert keys["GITHUB_TOKEN"].type == "github-token"
    assert keys["OLD_OPENAI_KEY"].commented
    assert keys["PRIVATE_KEY"].line == 15


def test_mask_does_not_reveal_length():
    short = run("A=x\n", FileKind.SECRETS).text
    long = run("A=" + "y" * 200 + "\n", FileKind.SECRETS).text
    assert len(short) == len(long)


def test_allowlisted_value_still_has_url_password_masked():
    out = run("HOST=redis://u:pw12345@cache:6379\n", FileKind.SECRETS).text
    assert "pw12345" not in out
    assert "redis://u:<masked fp:" in out


@pytest.mark.parametrize(
    "line",
    ["A='part1'part2tail", 'A="part1" part2tail', "A=''part2tail", "export A='x'part2tail"],
)
def test_text_after_closing_quote_is_masked(line):
    out = run(line + "\n", FileKind.SECRETS).text
    assert "part2tail" not in out
    assert "part1" not in out


def test_text_after_closing_quote_of_shown_value_is_kept():
    out = run("export EDITOR='vim' -u NONE\n", FileKind.SHELL_RC).text
    assert out == "export EDITOR='vim' -u NONE\n"


def test_url_with_query_is_masked_whole():
    out = run("DATABASE_URL=postgres://u:pw@h/db?sslkey=abc\n", FileKind.SECRETS).text
    assert re.fullmatch(r"DATABASE_URL=<masked fp:[0-9a-f]{6}>\n", out)


def test_crlf_secrets_file():
    out = run("A=one\r\nPORT=1\r\n", FileKind.SECRETS).text
    assert re.fullmatch(r"A=<masked fp:[0-9a-f]{6}>\r\nPORT=1\r\n", out)


def test_shell_rc_masks_only_secrets():
    hf, gh = fakes.huggingface(), fakes.github()
    unknown = fakes.random_secret(32)
    text = (
        'export PATH="$HOME/bin:$PATH"\n'
        "export EDITOR=vim\n"
        "alias ll='ls -la'\n"
        f"export HF_TOKEN={hf}\n"
        "export MY_COMPANY_PASSWORD='CorpPass!2026'\n"
        f"export SOME_ID={unknown}\n"
        f"alias api='curl -H \"Authorization: token {gh}\"'\n"
        "export LANG=en_US.UTF-8\n"
    )
    out = run(text, FileKind.SHELL_RC).text
    for leaked in (hf, "CorpPass!2026", unknown, gh):
        assert leaked not in out
    assert 'export PATH="$HOME/bin:$PATH"\n' in out
    assert "export EDITOR=vim\n" in out
    assert "alias ll='ls -la'\n" in out
    assert "export LANG=en_US.UTF-8\n" in out
    assert "<masked:github-token fp:" in out
    assert "<masked line>" not in out


@pytest.mark.parametrize(
    ("key", "secret"),
    [
        ("API_KEY", True),
        ("GITHUB_TOKEN", True),
        ("DBPASSWORD", True),
        ("ADMIN_PIN", True),
        ("SESSION_COOKIE", True),
        ("EDITOR", False),
        ("KEYCHAIN_PATH", False),
        ("AUTHOR_NAME", False),
        ("MONKEY_MODE", False),
    ],
)
def test_secret_key_names(key, secret):
    from envvalet.detect import is_secret_key

    assert is_secret_key(key) is secret


def test_fingerprints_compare_values():
    assert FP("a") == FP("a")
    assert FP("a") != FP("b")
    assert Fingerprinter(key=b"o" * 32)("a") != FP("a")


def test_machine_key_created_once(tmp_path, monkeypatch):
    monkeypatch.setenv("ENVVALET_HOME", str(tmp_path))
    first = Fingerprinter()("value")
    key_file = tmp_path / "fingerprint.key"
    assert len(key_file.read_bytes()) == 32
    assert Fingerprinter()("value") == first
    if fingerprint.os.name == "posix":
        assert key_file.stat().st_mode & 0o777 == 0o600


# --- secrets that aren't at the start of a line ------------------------------------------

EMBEDDED = [
    "export A=1; export API_TOKEN={}",
    "export EDITOR=vim API_TOKEN={}",
    "if true; then export DB_PASSWORD={}; fi",
    "declare -x API_TOKEN={}",
    "typeset -x DB_PASSWORD='{}'",
    'readonly DB_PASSWORD="{}"',
    "API_TOKEN+={}",
    'declare -x DB_PASSWORD="line1\n{}"',
    "alias api='curl -H \"Authorization: Bearer {}\" https://x.io'",
    "alias api='curl -H \"Authorization: Basic {}\" https://x.io'",
    "alias api='curl -H \"X-Api-Key: {}\" https://x.io'",
    "alias api='curl -u admin:{} https://x.io'",
    "alias db='mysql -u root -p{}'",
    "alias db='PGPASSWORD={} psql'",
    "alias t='tool --password {} run'",
    "alias t='tool --api-key={} run'",
    "alias s='sshpass -p {} ssh host'",
    "cat <<X\npassword: {}\nX",
    'cat <<X\n{{"password": "{}"}}\nX',
    'echo "{{\\"password\\": \\"{}\\"}}"',
    "API_KEYS=({} other)",
    "API_KEYS=(\n  {}\n  other\n)",
    "declare -a API_KEYS=(\n  {}\n)",
    "API_KEY=abc\\\n{}\\\ndef",
    "API_KEYS={}",
    "GITHUB_PAT={}",
    "MY_PASSPHRASE={}",
    "accessKey={}",
    'echo "${{API_TOKEN:-{}}}"',
    "# db password: {}",
]


@pytest.mark.parametrize("kind", list(FileKind))
@pytest.mark.parametrize("template", EMBEDDED)
def test_embedded_secret_is_masked(template, kind):
    for nl in ("\n", "\r\n"):
        text = (template.format("hunter2") + "\nexport EDITOR=vim\n").replace("\n", nl)
        out = run(text, kind).text
        assert "hunter2" not in out
        if kind is FileKind.SHELL_RC:
            assert out.endswith(f"{nl}export EDITOR=vim{nl}")


def test_embedded_secret_after_allowlisted_key_is_masked():
    assert "hunter2" not in run("PORT=80; export DB_PASSWORD=hunter2\n", FileKind.SECRETS).text


def test_unknown_token_in_a_command_is_masked():
    token = fakes.rand(32) + "a1B"
    assert token not in run(f"alias d='deploy {token}'\n", FileKind.SHELL_RC).text


def test_embedded_fingerprint_matches_plain_assignment():
    out = run("DB_PASSWORD=hunter2\ndeclare -x DB_PASSWORD='hunter2'\n", FileKind.SHELL_RC).text
    assert out.count(f"<masked fp:{FP('hunter2')}>") == 2


def test_ordinary_shell_rc_is_shown_unchanged():
    text = r"""# API key: ask the platform team
export PATH="$HOME/.nvm/versions/node/v18.2.0/bin:/opt/homebrew/opt/python@3.11/bin:$PATH"
export NVM_DIR="$([ -z "${XDG_CONFIG_HOME-}" ] && printf %s "${HOME}/.nvm")"
[ -s "$NVM_DIR/nvm.sh" ] && \. "$NVM_DIR/nvm.sh"  # loads nvm
eval "$(ssh-agent -s)"; bindkey '^R' history-incremental-search-backward
plugins=(
  git
  zsh-syntax-highlighting
)
zstyle ':completion:*:*:kill:*' menu yes select
alias api='curl -H "Authorization: Bearer $API_TOKEN" https://api.example.com/v1/items'
alias dk='docker run -u 1000:1000 -p 8080:80 -v $PWD:/app node:18-bullseye-slim'
if [ "$TERM" == "xterm" ]; then export COLORTERM=truecolor; fi
source /usr/local/share/zsh-autosuggestions/zsh-autosuggestions.zsh
export LESS='-R --mouse'; export PAGER=less
deploy() { local token="$1"; DB_PASSWORD="$(op read op://v/i/f)" run "$@"; }
PS1='\u@\h:\w\$ '
"""
    assert run(text, FileKind.SHELL_RC).text == text


def test_segments_cover_the_text_exactly():
    for template in EMBEDDED:
        text = template.format("hunter2") + "\n"
        pos = 0
        for seg in run(text, FileKind.SHELL_RC).segments:
            assert seg.start == pos
            assert seg.masked or seg.text == text[seg.start : seg.end]
            pos = seg.end
        assert pos == len(text)


@pytest.mark.parametrize("unit", ["a", "a-", "mysql-", "curl -u ", "KEY=(", 'a_key="'])
def test_masking_stays_fast_on_odd_input(unit):
    start = time.perf_counter()
    run(": " + unit * (20_000 // len(unit)), FileKind.SHELL_RC)
    assert time.perf_counter() - start < 5
