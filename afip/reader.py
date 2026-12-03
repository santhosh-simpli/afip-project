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
_OBJSTM = re.compile(rb"/Type\s*/ObjStm\b")
_N_KEY = re.compile(rb"/N\s+(\d+)")
_FIRST_KEY = re.compile(rb"/First\s+(\d+)")

_WS = b" \t\r\n\x0c\x00"
_DELIM = b"()[]<>/%"
_ESCAPES = {ord("n"): "\n", ord("r"): "\r", ord("t"): "\t", ord("b"): "\b",
            ord("f"): "\f", ord("("): "(", ord(")"): ")", ord("\\"): "\\"}


def _unescape(raw: bytes) -> bytes:
    out = bytearray()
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
                out.append(int(digits, 8) & 0xFF)
                i = j
                continue
            out.append(ord(_ESCAPES.get(nxt, chr(nxt))))
            i += 2
        else:
            out.append(c)
            i += 1
    return bytes(out)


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
        return bytes.fromhex(digits.decode("ascii")), end + 1
    except ValueError:
        return b"", end + 1


def _content_lines(content: bytes, fonts=None):
    """Tokenise a content stream. Text between line operators is one line; text
    shown in sequence without a line operator is joined with no space. Each string is
    decoded with the font selected by the last Tf (fonts maps resource names to decoders)."""
    fonts = fonts or {}
    current = _latin1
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
                    raw, i = _hexstring(content, i)
                    parts.append(raw)
                else:
                    i += 1
            i += 1
            operands.append(("a", b"".join(parts)))
        elif c == 0x3C and i + 1 < n and content[i + 1] != 0x3C:  # hex string
            raw, i = _hexstring(content, i)
            operands.append(("s", raw))
        elif c in b"<>":  # dictionary delimiters: skip
            i += 1
        elif c == 0x2F:  # /Name
            i += 1
            start = i
            while i < n and content[i] not in _WS and content[i] not in _DELIM:
                i += 1
            operands.append(("name", content[start:i].decode("latin-1")))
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
            raw = next((v for k, v in reversed(operands) if k in ("s", "a")), None)
            if op in ("Tj", "TJ", "'", '"'):
                if raw is not None:
                    cur.append(current(raw))
            if op == "Tf":
                names = [v for k, v in operands if k == "name"]
                if names:
                    current = fonts.get(names[-1], _latin1)
            if op in ("T*", "Td", "TD", "Tm", "'", '"', "ET"):
                if cur:
                    lines.append("".join(cur))
                cur = []
            operands = []
    if cur:
        lines.append("".join(cur))
    return [line for line in lines if line.strip()]


_TOUNI_BF = re.compile(rb"beginbfchar(.*?)endbfchar", re.S)
_TOUNI_BFR = re.compile(rb"beginbfrange(.*?)endbfrange", re.S)
_HEXPAIR = re.compile(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>")
_HEXRANGE = re.compile(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(\[[^\]]*\]|<[0-9A-Fa-f]+>)")
_HEX = re.compile(rb"<([0-9A-Fa-f]+)>")
_TOUNI_REF = re.compile(rb"/ToUnicode\s+(\d+)\s+0\s+R")
_TYPE0 = re.compile(rb"/Subtype\s*/Type0\b")
_WINANSI = re.compile(rb"/Encoding\s*/WinAnsiEncoding\b")
_NO_ENCODING = re.compile(rb"/Encoding")
_FONT_REF = re.compile(rb"/(\w+)\s+(\d+)\s+0\s+R")
_FONT_DICT = re.compile(rb"/Font\s*<<([^>]*)>>")
_FONT_OBJ = re.compile(rb"/Font\s+(\d+)\s+0\s+R")
_RES_REF = re.compile(rb"/Resources\s+(\d+)\s+0\s+R")
_PARENT_REF = re.compile(rb"/Parent\s+(\d+)\s+0\s+R")


def _latin1(raw: bytes) -> str:
    return raw.decode("latin-1")


def _cp1252(raw: bytes) -> str:
    return raw.decode("cp1252", errors="replace")


def _utf16(hexdigits: bytes) -> str:
    if len(hexdigits) % 2:
        hexdigits += b"0"
    return bytes.fromhex(hexdigits.decode("ascii")).decode("utf-16-be", errors="replace")


def _parse_tounicode(data: bytes) -> dict:
    """A ToUnicode CMap as {(byte width, code): text}."""
    table = {}
    for block in _TOUNI_BF.findall(data):
        for src, dst in _HEXPAIR.findall(block):
            table[(len(src) // 2, int(src, 16))] = _utf16(dst)
    for block in _TOUNI_BFR.findall(data):
        for lo, hi, dst in _HEXRANGE.findall(block):
            width, start, stop = len(lo) // 2, int(lo, 16), int(hi, 16)
            if dst.startswith(b"["):
                values = [_utf16(h) for h in _HEX.findall(dst)]
                for k, code in enumerate(range(start, stop + 1)):
                    if k < len(values):
                        table[(width, code)] = values[k]
            else:
                base = bytes.fromhex(dst[1:-1].decode("ascii"))
                for k, code in enumerate(range(start, stop + 1)):
                    value = int.from_bytes(base, "big") + k
                    table[(width, code)] = _utf16(format(value, "0%dx" % (len(base) * 2)).encode())
    return table


def _decoder_for_font(objects, font_body):
    """A function from string bytes to text for one font dictionary. Type0 (Identity-H)
    fonts read 2-byte codes; simple fonts read 1-byte codes. /ToUnicode wins when present."""
    table = {}
    tu = _TOUNI_REF.search(font_body)
    if tu and int(tu.group(1)) in objects:
        sb = objects[int(tu.group(1))]
        try:
            table = _parse_tounicode(_stream_bytes(sb, sb))
        except (IngestionError, ValueError):
            table = {}
    cid = _TYPE0.search(font_body) is not None
    fallback = _cp1252 if (_WINANSI.search(font_body) or not _NO_ENCODING.search(font_body)) else _latin1

    def decode(raw: bytes) -> str:
        if cid:
            return "".join(table.get((2, int.from_bytes(raw[i:i + 2], "big")), "�")
                           for i in range(0, len(raw) - 1, 2))
        out = []
        for b in raw:
            out.append(table[(1, b)] if (1, b) in table else fallback(bytes([b])))
        return "".join(out)
    return decode


def _font_entries(objects, body):
    """Font resources visible in one dictionary (page or Resources), or None if it has none."""
    bodies = [body]
    r = _RES_REF.search(body)
    if r and int(r.group(1)) in objects:
        bodies.append(objects[int(r.group(1))])
    for b in bodies:
        entries = None
        fd = _FONT_DICT.search(b)
        if fd:
            entries = fd.group(1)
        else:
            fo = _FONT_OBJ.search(b)
            if fo and int(fo.group(1)) in objects:
                entries = objects[int(fo.group(1))]
        if entries is not None:
            fonts = {}
            for name, num in _FONT_REF.findall(entries):
                if int(num) in objects:
                    fonts[name.decode("latin-1")] = _decoder_for_font(objects, objects[int(num)])
            return fonts
    return None


def _page_fonts(objects, page_body):
    """Font decoders for a page, inherited from parent Pages nodes when the page has none."""
    body, hops = page_body, 0
    while body is not None and hops < 32:
        found = _font_entries(objects, body)
        if found is not None:
            return found
        p = _PARENT_REF.search(body)
        body = objects.get(int(p.group(1))) if p else None
        hops += 1
    return {}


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


def _expand_object_streams(objects):
    """Objects stored inside compressed /ObjStm streams (PDF 1.5+), keyed by object number.
    The stream holds N pairs "number offset" followed by the objects; each object runs
    from its offset (relative to /First) to the next one."""
    found = {}
    for body in objects.values():
        if not _OBJSTM.search(body):
            continue
        n, first = _N_KEY.search(body), _FIRST_KEY.search(body)
        if not n or not first:
            continue
        data = _stream_bytes(body, body)
        count, first_at = int(n.group(1)), int(first.group(1))
        nums = data[:first_at].split()
        pairs = [(int(nums[i]), int(nums[i + 1])) for i in range(0, min(2 * count, len(nums) - 1), 2)]
        for k, (num, off) in enumerate(pairs):
            end = pairs[k + 1][1] if k + 1 < len(pairs) else len(data) - first_at
            found.setdefault(num, data[first_at + off:first_at + end])
    return found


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
    for num, body in _expand_object_streams(objects).items():
        objects.setdefault(num, body)  # a top-level object wins over a stored copy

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
        fonts = _page_fonts(objects, body)
        cm = _CONTENTS.search(body)
        lines = []
        if cm:
            for ref in (int(r.group(1)) for r in _REF.finditer(cm.group(1))):
                if ref not in objects:
                    raise IngestionError(f"{name}: page {number} content is missing")
                sb = objects[ref]
                lines.extend(_content_lines(_stream_bytes(sb, sb), fonts))
        pages.append(Page(number, "\n".join(lines)))

    if not any(p.text.strip() for p in pages):
        raise IngestionError(f"{name}: no text found on any page (scanned or image-only)")
    return pages
