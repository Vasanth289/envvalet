import pytest

from envvalet import editor
from envvalet.editor import EditError
from envvalet.files import FileKind
from envvalet.fingerprint import Fingerprinter
from envvalet.masker import mask
from envvalet.parser import parse
from tests import fakes

S, RC = FileKind.SECRETS, FileKind.SHELL_RC
FP = Fingerprinter(key=b"k" * 32)


def view(text: str, kind: FileKind = S) -> str:
    return mask(parse(text), kind, FP).text


# --- add / remove / rename -------------------------------------------------------------


def test_add_key_appends_empty_key():
    assert editor.add_key("A=1\n", "NEW", S) == "A=1\nNEW=\n"


def test_add_key_to_file_without_trailing_newline_and_crlf():
    assert editor.add_key("A=1\r\nB=2", "NEW", S) == "A=1\r\nB=2\r\nNEW=\r\n"


def test_add_key_after_key_with_comment():
    text = 'A=1\nML="x\ny"\nB=2\n'
    out = editor.add_key(text, "NEW", S, comment="used by billing", after_key="ML")
    assert out == 'A=1\nML="x\ny"\n# used by billing\nNEW=\nB=2\n'


def test_add_key_shell_rc_uses_export():
    assert editor.add_key("", "NEW", RC) == "export NEW=\n"


@pytest.mark.parametrize("key", ["1BAD", "has space", "A-B", ""])
def test_add_key_rejects_bad_names(key):
    with pytest.raises(EditError, match="valid key name"):
        editor.add_key("", key, S)


def test_add_key_rejects_duplicates_and_secret_comments():
    with pytest.raises(EditError, match="already"):
        editor.add_key("A=1\n", "A", S)
    with pytest.raises(EditError, match="looks like a secret"):
        editor.add_key("", "B", S, comment=f"old value {fakes.github()}")


def test_add_key_allowed_when_only_commented_out():
    assert editor.add_key("# A=1\n", "A", S) == "# A=1\nA=\n"


def test_remove_key_including_multiline_value_and_trailing_comment():
    text = 'A=1\nPK="line1\nline2" # note\nB=2\n'
    out, n = editor.remove_key(text, "PK", S)
    assert (out, n) == ("A=1\nB=2\n", 1)


def test_remove_key_errors():
    with pytest.raises(EditError, match="isn't in the file"):
        editor.remove_key("A=1\n", "B", S)
    with pytest.raises(EditError, match="commented out"):
        editor.remove_key("# B=1\n", "B", S)


def test_rename_key_keeps_value_bytes():
    text = "export OLD='v a l' # c\r\n"
    assert editor.rename_key(text, "OLD", "NEW") == "export NEW='v a l' # c\r\n"
    with pytest.raises(EditError, match="already"):
        editor.rename_key("A=1\nB=2\n", "A", "B")


# --- set_value -------------------------------------------------------------------------


def test_set_value_allowlisted_key_in_env():
    assert editor.set_value("PORT=1\n", "PORT", "9090", S) == "PORT=9090\n"
    assert editor.set_value("", "LOG_LEVEL", "info", S) == "LOG_LEVEL=info\n"


@pytest.mark.parametrize("key", ["API_KEY", "APP_NAME", "DB_PASSWORD"])
def test_set_value_refuses_non_allowlisted_env_keys(key):
    with pytest.raises(EditError, match="request_secret"):
        editor.set_value("", key, "x", S)


def test_set_value_shell_rc():
    assert editor.set_value("export EDITOR=vi\n", "EDITOR", "nvim", RC) == "export EDITOR=nvim\n"
    out = editor.set_value("", "PATH", "$HOME/bin:$PATH", RC)
    assert out == 'export PATH="$HOME/bin:$PATH"\n'
    with pytest.raises(EditError):
        editor.set_value("", "GITHUB_TOKEN", "abc", RC)
    with pytest.raises(EditError):
        editor.set_value("", "SOME_ID", fakes.random_secret(32), RC)
    with pytest.raises(EditError):
        editor.set_value("", "EDITOR", "a\nb", RC)


@pytest.mark.parametrize(
    ("value", "written"),
    [
        ("simple-Value_1", "simple-Value_1"),
        ("has space", "'has space'"),
        ("dollar$sign", "'dollar$sign'"),
        ("it's", '"it\'s"'),
        ('it\'s $x "q" \\', '"it\'s \\$x \\"q\\" \\\\"'),
        ("multi\nline", "'multi\nline'"),
    ],
)
def test_secret_quoting_reads_back_exactly(value, written):
    out = editor.set_value("", "K", value, S, secret=True)
    assert out == f"K={written}\n"
    assert parse(out).assignments[0].value == value


def test_secret_set_replaces_existing_value_only():
    text = "# c\nK=old # note\nB=2\n"
    assert editor.set_value(text, "K", "new", S, secret=True) == "# c\nK=new # note\nB=2\n"


# --- guard -----------------------------------------------------------------------------


def test_guard_allows_moving_and_renaming_existing_values():
    old = "A=secret1\nB=2\n"
    editor.guard(old, "B=2\nRENAMED=secret1\n", S)


def test_guard_refuses_new_secret_value():
    with pytest.raises(EditError, match="NEW_KEY"):
        editor.guard("NEW_KEY=\n", "NEW_KEY=hunter2\n", S)
    editor.guard("NEW_KEY=\n", "PORT=1\nNEW_KEY=\n", S)


# --- edit_view -------------------------------------------------------------------------


def test_edit_view_changes_shown_text():
    text = 'export PATH="/usr/bin"\nexport HF_TOKEN=' + fakes.huggingface() + "\n"
    out = editor.edit_view(text, '"/usr/bin"', '"$HOME/bin:/usr/bin"', RC, FP)
    assert out.startswith('export PATH="$HOME/bin:/usr/bin"\n')
    assert out.endswith(text.split("\n")[1] + "\n")  # the token line is untouched


def test_edit_view_maps_positions_after_masked_values():
    secret = fakes.openai()
    text = f"KEY={secret}\n# port below\nPORT=1\n"
    out = editor.edit_view(text, "# port below", "# the port", S, FP)
    assert out == f"KEY={secret}\n# the port\nPORT=1\n"


def test_edit_view_refuses_masked_overlap():
    text = "DB_PASSWORD=hunter2\n"
    shown = view(text)
    with pytest.raises(EditError, match="overlaps a masked value"):
        editor.edit_view(text, shown.strip(), "DB_PASSWORD=x", S, FP)


def test_edit_view_refuses_mask_markers_and_tokens():
    text = "# note\nPORT=1\n"
    with pytest.raises(EditError, match="masked value"):
        editor.edit_view(text, "# note", "# <masked fp:abcdef>", S, FP)
    with pytest.raises(EditError, match="looks like a secret"):
        editor.edit_view(text, "# note", f"# {fakes.github()}", S, FP)


def test_edit_view_not_found_and_ambiguous():
    with pytest.raises(EditError, match="wasn't found"):
        editor.edit_view("A=\n", "nope", "x", S, FP)
    with pytest.raises(EditError, match="appears 2 times"):
        editor.edit_view("A=\nB=\n", "=", "x", S, FP)


def test_edit_view_value_injection_is_caught_by_guard():
    # Editing only the '=' of an empty key would set a value; guard() refuses the result.
    text = "# keys\nNEW_KEY=\n"
    new = editor.edit_view(text, "NEW_KEY=", "NEW_KEY=hunter2", S, FP)
    with pytest.raises(EditError, match="secret value for NEW_KEY"):
        editor.guard(text, new, S)


# --- make_example ----------------------------------------------------------------------


def test_make_example():
    text = (
        "# Database\n"
        "DB_URL=postgres://u:p@h/db\n"
        f"# old key {fakes.github()}\n"
        'PK="multi\nline" # note\n'
        "# OLD=value\n"
        "garbage line\n"
        "PORT=8080\n"
    )
    assert editor.make_example(text, S) == "# Database\nDB_URL=\nPK= # note\n# OLD=\nPORT=\n"


# --- secrets hidden inside commands ------------------------------------------------------


@pytest.mark.parametrize(
    "new",
    [
        "alias x=y; export API_TOKEN=hunter2",
        "declare -x DB_PASSWORD=hunter2",
        "alias db='mysql -u root -phunter2'",
        "API_KEYS=(\n  hunter2\n)",
        "# db password: hunter2",
    ],
)
def test_edit_cannot_add_an_embedded_secret(new):
    out = editor.edit_view("alias x=y\n", "alias x=y", new, RC, FP)
    with pytest.raises(EditError, match="secret value"):
        editor.guard("alias x=y\n", out, RC)


def test_edit_next_to_an_embedded_secret_is_allowed():
    text = "export A=1; export API_TOKEN=hunter2\nalias x=y\n"
    out = editor.edit_view(text, "alias x=y", "alias x=z", RC, FP)
    editor.guard(text, out, RC)
    assert out == text.replace("x=y", "x=z")


def test_example_drops_comment_with_embedded_secret():
    assert editor.make_example("# db password: hunter2\nA=1\n", S) == "A=\n"


def test_guard_is_no_oracle_for_part_of_a_secret():
    old = "export API_TOKEN=hunter2\n"
    with pytest.raises(EditError, match="secret value"):
        editor.guard(old, old + "alias x=y; export B_TOKEN=hun\n", RC)


# --- lines that hold more than one thing --------------------------------------------------


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("export A=1; export API_TOKEN=abc\n", RC),
        ("export A='1'; export API_TOKEN=abc\n", RC),
        ("export A=1 API_TOKEN=abc\n", RC),
        ("A=1 && echo hi\r\n", RC),
        ("A=(\n  one\n  two\n)\n", RC),
        ("A=one\\\ntwo\n", RC),
        ("A=$(cat <<X\nhi\nX\n)\n", RC),
        ("export A=1; export API_TOKEN=abc\n", S),
        ("export A='1'; export API_TOKEN=abc\n", S),
    ],
)
def test_edits_that_would_delete_something_else_are_refused(text, kind):
    with pytest.raises(EditError, match="Nothing was changed"):
        editor.remove_key(text, "A", kind)
    with pytest.raises(EditError, match="Nothing was changed"):
        editor.set_value(text, "A", "2", kind, secret=True)


@pytest.mark.parametrize(
    ("value", "kind"),
    [
        ("1", RC),
        ("1 # note; export B=2", RC),
        ("'a; b'c", RC),
        ("$(op read op://v/i/f)", RC),
        ('"$(op read "op://my vault/i/f")"', RC),
        ("${B:-x y}", RC),
        ("`date +%s; true`", RC),
        ("(one two)", RC),
        ('"line1\nline2"', RC),
        ("a\\ b", RC),
        ("Server=db;User=me;Password=x y", S),
        ("host=db password=x", S),
        ("'a; export B=1'", S),
    ],
)
def test_ordinary_values_can_still_be_replaced(value, kind):
    text = f"X=1\nA={value}\nY=2\n"
    assert editor.remove_key(text, "A", kind) == ("X=1\nY=2\n", 1)
    assert "\nA=2" in editor.set_value(text, "A", "2", kind, secret=True)
