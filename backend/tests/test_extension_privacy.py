"""The browser extension must never send what you type: only counts, timing and lengths."""
import pathlib
import re

CONTENT = (pathlib.Path(__file__).resolve().parents[2] / "extension" / "content.js").read_text()


def sends(js):
    """The payload text of every send(...) call."""
    out, i = [], 0
    while (i := js.find("send(", i)) != -1:
        depth, j = 0, i + 4
        while j < len(js):
            depth += {"(": 1, ")": -1}.get(js[j], 0)
            if depth == 0:
                break
            j += 1
        out.append(js[i + 5:j])
        i = j
    return out


TEXT_SOURCES = r"(?:getSelection\(\)[^;]*toString\(\)|\.value\b|getData\(|toString\(\))"


def text_variables(js):
    """Names that hold typed, copied, pasted or selected text."""
    return set(re.findall(r"(?:const|let|var)\s+(\w+)\s*=[^;]*" + TEXT_SOURCES, js))


def values(payload):
    """The value expressions of a send payload's {key: value, ...} object."""
    body = payload[payload.find("{") + 1: payload.rfind("}")] if "{" in payload else ""
    parts, depth, cur = [], 0, ""
    for ch in body:
        depth += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(ch, 0)
        if ch == "," and depth == 0:
            parts.append(cur); cur = ""
        else:
            cur += ch
    parts.append(cur)
    return [p.split(":", 1)[1].strip() for p in parts if ":" in p and not p.strip().startswith("...")]


def test_typed_copied_pasted_and_selected_text_is_only_measured():
    """Text from fields, the clipboard or a selection may leave only as a length."""
    names = text_variables(CONTENT)
    assert {"s", "t"} <= names       # the copy and selection handlers keep text in s and t
    checked = 0
    for payload in sends(CONTENT):
        for v in values(payload):
            reads_text = re.search(TEXT_SOURCES, v) or re.fullmatch(rf"({'|'.join(names)})(\.(trim|slice|substring|toString)\(.*)?", v)
            if reads_text:
                checked += 1
                assert v.endswith(".length"), f"sends text itself: {v!r}"
    assert checked >= 2


def test_keys_are_only_counted_except_shortcuts():
    # e.key is read only to name a shortcut like Cmd+C, never for plain typing.
    for line in CONTENT.splitlines():
        if "e.key" in line:
            assert "ctrlKey||e.metaKey" in line, line


def test_page_text_is_written_by_trackerr_never_read():
    """textContent and innerHTML appear only to draw Trackerr's own reminder box."""
    for m in re.finditer(r"\.(innerText|textContent|innerHTML)\b(\s*=(?!=))?", CONTENT):
        assert m.group(2), f"reads page text: {CONTENT[max(0, m.start()-40):m.end()+20]!r}"
