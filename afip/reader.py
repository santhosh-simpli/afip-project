"""AG-01 Reader: text of each page, numbered from 1 (R3).

Standard library only. Handles uncompressed and FlateDecode content streams,
nested page trees, content arrays, literal and hex strings, nested
parentheses, and text shown with Tj, TJ and the line operators. Anything else
that cannot be read is an ingestion error.
"""
import re
import zlib
from pathlib import Path

from afip.errors import IngestionError
from afip.models import Page

_OBJ = re.compile(rb"(\d+) 0 obj(.*?)endobj", re.S)
_STREAM = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.S)
_KIDS = re.compile(rb"/Kids\s*\[(.*?)\]", re.S)
_REF = re.compile(rb"(\d+) 0 R")
_CONTENTS = re.compile(rb"/Contents\s*(\[[^\]]*\]|\d+ 0 R)", re.S)
_PAGES_ROOT = re.compile(rb"/Pages\s+(\d+) 0 R")
_IS_PAGE = re.compile(rb"/Type\s*/Page\b")
_IS_PAGES = re.compile(rb"/Type\s*/Pages\b")
_IS_CATALOG = re.compile(rb"/Type\s*/Catalog\b")
_FLATE = re.compile(rb"/Filter\s*(\[[^\]]*\]|/FlateDecode)")
_NUMBER = re.compile(rb"[+-]?(\d+\.?\d*|\.\d+)$")

_WS = b" \t\r\n\x0c\x00"
_DELIM = b"()[]<>/%"
_ESCAPES = {ord("n"): "\n", ord("r"): "\r", ord("t"): "\t", ord("b"): "\b",
            ord("f"): "\f", ord("("): "(", ord(")"): ")", ord("\\"): "\\"}


def _unescape(raw: bytes) -> str:
    out = []
    i = 0
    while i < len(raw):
        c = raw[i]
        if c == 0x5C and i + 1 < len(raw):  # backslash
            nxt = raw[i + 1]
            if 0x30 <= nxt <= 0x37:  # octal escape, up to three digits
                j = i + 1
                digits = b""
                while j < len(raw) and len(digits) < 3 and 0x30 <= raw[j] <= 0x37:
                    digits += raw[j:j + 1]
                    j += 1
                out.append(chr(int(digits, 8)))
                i = j
                continue
            out.append(_ESCAPES.get(nxt, chr(nxt)))
            i += 2
        else:
            out.append(chr(c))
            i += 1
    return "".join(out)


def _literal(content: bytes, i: int):
    """Read a literal string starting at '(' with nested parentheses. Returns (raw, next index)."""
    depth = 0
    start = i + 1
    j = i
    n = len(content)
    while j < n:
        c = content[j]
        if c == 0x5C:  # backslash: skip the escaped byte
            j += 2
            continue
        if c == 0x28:  # (
            depth += 1
        elif c == 0x29:  # )
            depth -= 1
            if depth == 0:
                return content[start:j], j + 1
        j += 1
    return content[start:], n


def _hexstring(content: bytes, i: int):
    end = content.find(b">", i)
    end = len(content) if end < 0 else end
    digits = re.sub(rb"\s", b"", content[i + 1:end])
    if len(digits) % 2:
        digits += b"0"
    try:
        return bytes.fromhex(digits.decode("ascii")).decode("latin-1"), end + 1
    except ValueError:
        return "", end + 1


def _content_lines(content: bytes):
    """Tokenise a content stream. Text between line operators is one line; text
    shown in sequence without a line operator is joined with no space."""
    lines, cur, operands = [], [], []
    i, n = 0, len(content)
    while i < n:
        c = content[i]
        if c in _WS:
            i += 1
        elif c == 0x25:  # % comment
            while i < n and content[i] not in b"\r\n":
                i += 1
        elif c == 0x28:  # (
            raw, i = _literal(content, i)
            operands.append(("s", _unescape(raw)))
        elif c == 0x5B:  # [ array of strings and numbers, as in TJ
            i += 1
            parts = []
            while i < n and content[i] != 0x5D:
                if content[i] == 0x28:
                    raw, i = _literal(content, i)
                    parts.append(_unescape(raw))
                elif content[i] == 0x3C and (i + 1 >= n or content[i + 1] != 0x3C):
                    text, i = _hexstring(content, i)
                    parts.append(text)
                else:
                    i += 1
            i += 1
            operands.append(("a", "".join(parts)))
        elif c == 0x3C and i + 1 < n and content[i + 1] != 0x3C:  # hex string
            text, i = _hexstring(content, i)
            operands.append(("s", text))
        elif c in b"<>":  # dictionary delimiters: skip
            i += 1
        elif c == 0x2F:  # /Name: skip the name
            i += 1
            while i < n and content[i] not in _WS and content[i] not in _DELIM:
                i += 1
        else:
            j = i
            while j < n and content[j] not in _WS and content[j] not in _DELIM:
                j += 1
            token = content[i:j] if j > i else content[i:i + 1]
            i = j if j > i else i + 1
            if _NUMBER.match(token):
                operands.append(("n", token))
                continue
            op = token.decode("latin-1")
            text = next((v for k, v in reversed(operands) if k in ("s", "a")), None)
            if op in ("Tj", "TJ", "'", '"'):
                if text is not None:
                    cur.append(text)
            if op in ("T*", "Td", "TD", "Tm", "'", '"', "ET"):
                if cur:
                    lines.append("".join(cur))
                cur = []
            operands = []
    if cur:
        lines.append("".join(cur))
    return [line for line in lines if line.strip()]


def _stream_bytes(obj_body: bytes, stream_body: bytes) -> bytes:
    m = _STREAM.search(stream_body)
    if not m:
        return b""
    data = m.group(1)
    if _FLATE.search(obj_body):
        try:
            return zlib.decompress(data)
        except zlib.error:
            raise IngestionError("a page's content could not be decompressed")
    return data


def read_pages(path) -> list[Page]:
    path = Path(path)
    name = path.name
    try:
        data = path.read_bytes()
    except OSError:
        raise IngestionError(f"{name}: file could not be opened")
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data:
        raise IngestionError(f"{name}: file is damaged or cut off")

    objects = {int(m.group(1)): m.group(2) for m in _OBJ.finditer(data)}

    root_pages = None
    for body in objects.values():
        if _IS_CATALOG.search(body):
            m = _PAGES_ROOT.search(body)
            if m:
                root_pages = int(m.group(1))
                break
    if root_pages is None:
        for num, body in objects.items():
            if _IS_PAGES.search(body):
                root_pages = num
                break
    if root_pages is None:
        raise IngestionError(f"{name}: no pages found")

    page_objs = []
    seen = set()

    def walk(num):
        if num in seen or num not in objects:
            return
        seen.add(num)
        body = objects[num]
        if _IS_PAGE.search(body) and not _IS_PAGES.search(body):
            page_objs.append(num)
            return
        km = _KIDS.search(body)
        if km:
            for r in _REF.finditer(km.group(1)):
                walk(int(r.group(1)))

    walk(root_pages)
    if not page_objs:
        raise IngestionError(f"{name}: no pages found")

    pages = []
    for number, page_num in enumerate(page_objs, start=1):
        body = objects[page_num]
        cm = _CONTENTS.search(body)
        lines = []
        if cm:
            for ref in (int(r.group(1)) for r in _REF.finditer(cm.group(1))):
                if ref not in objects:
                    raise IngestionError(f"{name}: page {number} content is missing")
                sb = objects[ref]
                lines.extend(_content_lines(_stream_bytes(sb, sb)))
        pages.append(Page(number, "\n".join(lines)))

    if not any(p.text.strip() for p in pages):
        raise IngestionError(f"{name}: no text found on any page (scanned or image-only)")
    return pages
