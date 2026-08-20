# -*- coding: utf-8 -*-
"""해설요약 HTML 읽기 — **결정론. 돈이 안 든다.**

자매 앱(`summaryhtml2videoscripthtml` 의 원본인 `book2summaryhtml`)의 `core/book.py`
자리다. 저쪽은 단행본 PDF 에서 글을 뽑아내느라 343줄을 썼다 — 머리글·쪽번호를 y좌표로
자르고, 폰트 크기로 제목을 찾고, 짝·홀 쪽이 뒤바뀐 여백 상자를 x좌표로 갈랐다.
**여기는 그럴 일이 없다.** 입력이 이미 `h1`/`h2`/`h3` 로 정리된 HTML 이라, 하는 일은
「원문이 이미 매긴 구조를 그대로 읽어 오는 것」뿐이다. PyMuPDF 의존도 같이 사라진다.

대신 이 파일에는 **함정 세 개**가 있다. 실제로 확인한 것만 적는다.

★ 함정 1 — **`<body>` 만 파싱한다.** 입력 파일의 `<style>` 안 CSS 주석에 `<h3>` ·
  `<script>` · `<style>` · `<label>` 이 **글자 그대로** 들어 있다:

      /* ★ JS 를 쓰지 않는다. 발행 파서는 `<style>` 과 `<body>` 만 가져가 shadow
           root 에 innerHTML 로 넣는데, 그렇게 주입된 `<script>` 는 실행되지
           않는다. … `<label>`·`<input>`·`<b>`·`<span>` 은 전부 phrasing 이라
           `<h3>` 안에 넣어도 된다. */

  파일 전체에 정규식을 걸면 이 주석에서 가짜 제목 하나가 반드시 잡힌다.

★ 함정 2 — **문번 배지에 두 가지 꼴이 있다.** 421개는 접히는 `<label class="q">`
  꼴이고, `3summary_modeling.html` 의 「2. 의사결정나무」 한 개만 구식
  `<span class="q">` 꼴이다(문항 수가 없고 `1회 42·43·44번` 처럼 번호를 압축했다).
  하나 때문에 분기를 두는 것이 아깝지만, 없으면 그 장의 제목이 통째로 깨진다.

★ 함정 3 — **DOM 중첩이 없다.** `<body>` 아래가 평평해서 `h2` 안에 `h3` 가 들어
  있지 않다(그래야 발표 쇼케이스가 장을 나눌 수 있다 — 감싸면 「몸통이 통째로 빈
  장」이 된다). 그래서 트리는 **제목 글의 점10진 번호**(`1.` / `1.1.`)로 세운다.

낱개로 돌려 볼 수 있다:

    python -m core.qdoc _context/*.html
"""
from __future__ import annotations

import html as _html
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ── 태그 씻기 (자매 앱 `pipeline/b3_write.py` 에서 그대로) ────────────────────
#
# 규약이 허용하는 인라인 태그. 이 밖은 전부 벗긴다(안쪽 글자는 남긴다).
_KEEP = {"b", "code", "br", "sub", "sup"}
_TABLE_KEEP = _KEEP | {"table", "thead", "tbody", "tr", "th", "td"}
_ANYTAG = re.compile(r"</?([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>")
_TR = re.compile(r"<tr\b", re.I)
_ARIA = re.compile(r'aria-label="([^"]*)"')


def clean_html(s: str, *, table: bool = False) -> str:
    """규약 밖 태그를 벗긴다. **글자는 안 지운다** — 태그만 없앤다."""
    keep = _TABLE_KEEP if table else _KEEP
    out = _ANYTAG.sub(lambda m: m.group(0) if m.group(1).lower() in keep else "", s or "")
    # 속성은 통째로 버린다. `class`·`style` 이 붙으면 원고 CSS 밖으로 나간다.
    out = re.sub(r"<([a-zA-Z][a-zA-Z0-9]*)\b[^>]*?(/?)>",
                 lambda m: f"<{m.group(1).lower()}{m.group(2)}>", out)
    return re.sub(r"\s+", " ", out).strip()


def block_lines(b: Dict[str, Any]) -> int:
    """이 블록이 화면에서 **몇 줄로 세어지는가.**

    발표 쇼케이스의 `markBlocks()` 와 같은 셈법이다: `ul`/`ol` 은 `li` 낱개로,
    `table` 은 `tr` 낱개로 쪼개져 한 줄씩 나타난다. `p` 와 `svg` 는 통째로 한 줄이다.
    """
    if b.get("kind") == "table":
        return len(_TR.findall(b.get("html") or "")) or 1
    return 1


def text_of(s: str) -> str:
    """태그를 다 떼고 글자만. 글자 수를 세는 자리에서만 쓴다."""
    return re.sub(r"\s+", " ", _html.unescape(_ANYTAG.sub(" ", s or ""))).strip()


def svg_label(svg: str) -> str:
    m = _ARIA.search(svg or "")
    return m.group(1) if m else ""


# ── 평평한 <body> 를 top-level 요소로 자르기 ─────────────────────────────────
#
# `html.parser` 로 트리를 만들면 **원문 HTML 을 되돌릴 수 없다**(`<b>`·`&gt;`·`<svg>`
# 안의 속성이 다 흐트러진다). 우리가 원하는 것은 트리가 아니라 **원문 조각**이라,
# 태그를 세면서 깊이 0 의 요소만 슬라이스한다.
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
         "meta", "param", "source", "track", "wbr"}
_TAGSCAN = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9]*)\b([^>]*?)(/?)>", re.S)
_COMMENT = re.compile(r"<!--.*?-->", re.S)


def body_of(raw: str) -> str:
    """`<body>` 안쪽만. **함정 1의 방어선이다** — 여기를 통과한 글에는 `<style>` 이 없다.

    ★ `find("<body")` 로는 안 된다. CSS 주석의 「`<style>` 과 `<body>` 만 가져가」가
      **파일에서 먼저 나오기 때문에** 거기서 잘리고, 그러면 `<style>` 뒷부분이 몸통에
      섞여 들어와 태그 깊이가 영영 0 으로 안 돌아온다(장이 0개로 나온다. 실제로 그랬다).
      `</head>` **뒤에서** 찾는다.
    """
    lo = raw.lower()
    at = lo.find("</head>")
    start = at + len("</head>") if at >= 0 else 0
    i = lo.find("<body", start)
    if i < 0:
        i = lo.rfind("<body")          # <head> 가 없는 조각 파일
    if i < 0:
        return raw[start:]
    i = raw.index(">", i) + 1
    j = lo.rfind("</body>")
    return raw[i:j if j > i else len(raw)]


def top_level(body: str) -> List[Tuple[str, str]]:
    """`[(태그이름, 원문조각), …]`. 깊이 0 의 요소만 낸다.

    ★ 여는 태그를 셀 때 **self-closing 과 void 를 깊이에서 뺀다.** `<input>` 이나
      `<polygon … />` 를 세면 깊이가 영원히 안 돌아와서, 그 뒤 문서가 통째로 한
      요소로 잡힌다.
    """
    body = _COMMENT.sub("", body)
    out: List[Tuple[str, str]] = []
    depth = 0
    start = -1
    name = ""
    for m in _TAGSCAN.finditer(body):
        closing, tag, selfclose = m.group(1), m.group(2).lower(), m.group(4)
        if bool(selfclose) or tag in _VOID:
            continue
        if closing:
            if depth > 0:
                depth -= 1
                if depth == 0 and start >= 0:
                    out.append((name, body[start:m.end()]))
                    start = -1
            continue
        if depth == 0:
            start, name = m.start(), tag
        depth += 1
    return out


# ── 제목 한 줄 뜯기 ─────────────────────────────────────────────────────────
#
# 접히는 배지. 421/422 가 이 꼴이다.
_BADGE = re.compile(
    r'<label\s+class="q">\s*<input\s+type="checkbox"\s*/?>\s*'
    r'<b>(?P<n>\d+)</b>\s*<span\s+class="qn">(?P<refs>.*?)</span>\s*</label>', re.S)
# 구식 배지 — 문항 수가 없다(함정 2).
_BADGE_OLD = re.compile(r'<span\s+class="q">(?P<refs>.*?)</span>', re.S)
# 제목 글 앞의 점10진 번호. `1.` · `13.21.` · `5)` 를 받는다.
_LEAD_NO = re.compile(r"^\s*(?P<no>\d{1,3}(?:\.\d{1,3})*)[.)]?\s+")
_INNER = re.compile(r"^<h[1-6]\b[^>]*>(?P<inner>.*)</h[1-6]>\s*$", re.S)
_REF_SPLIT = re.compile(r"\s*·\s*")
_MOUI = re.compile(r"^모의\s*")
_ROUND = re.compile(r"^(\d+회)\s")


def head_parts(chunk: str) -> Dict[str, Any]:
    """`<h2>…</h2>` 한 조각 → `{no, title, n, refs, legacy}`.

    `n` 은 **그 개념을 물은 문항 수**다. 이 교재에서 가장 값진 신호다 — 사람이
    아홉 회차 모의고사를 세어 붙여 둔 중요도 가중치이고, 대본을 쓸 때(`b2-say`)
    「어디에 힘을 줄까」의 근거가 된다.

    ★ 구식 배지에는 문항 수가 없다. 참조 목록에서 셀 수도 있지만(`1회 42·43·44번`
      은 세 문항이다) 표기가 압축돼 있어 정확하지 않다. **짐작한 수를 사실처럼
      두지 않는다** — 0 으로 두고 `legacy` 로 알린다.
    """
    m = _INNER.match(chunk.strip())
    inner = m.group("inner") if m else chunk
    n, refs = 0, ""

    if b := _BADGE.search(inner):
        n, refs = int(b.group("n")), b.group("refs")
        inner = inner[:b.start()] + inner[b.end():]
    elif b := _BADGE_OLD.search(inner):
        refs = b.group("refs")
        inner = inner[:b.start()] + inner[b.end():]

    title = text_of(inner)
    no = ""
    if lead := _LEAD_NO.match(title):
        no = lead.group("no")
        title = title[lead.end():].strip()
    return {"no": no, "title": title, "n": n,
            "refs": ref_list(refs), "legacy": bool(refs) and not n}


def ref_list(refs: str) -> List[str]:
    """`모의 1회 61번 · 2회 63번` → `["1회 61번", "2회 63번"]`.

    ★ **머리의 「모의」를 뗀다.** 목록의 첫 항목에만 붙어 있어서, 떼지 않으면
      「모의 1회 61번」과 「1회 61번」이 서로 다른 문항으로 세어진다. 파일마다
      문번이 180개(9회 × 20문항)인데 198개로 나왔던 이유가 이것이다.
    """
    out: List[str] = []
    rnd = ""
    for x in _REF_SPLIT.split(text_of(refs)):
        x = _MOUI.sub("", x).strip()
        if not x:
            continue
        if m := _ROUND.match(x):
            rnd = m.group(1)                      # 「2회」 — 뒤 항목이 물려받는다
        elif rnd:
            # ★ 회차를 생략한 항목이 있다 — `1회 39번 · 40번`. 2과목에 다섯 개.
            #   그대로 두면 「40번」이 회차 없는 문항으로 따로 세어져, 파일마다
            #   180개(9회 × 20문항)인 문번이 185개로 나온다. 앞의 회차를 물린다.
            x = f"{rnd} {x}"
        out.append(x)
    return out


# ── 몸통 블록 ───────────────────────────────────────────────────────────────
_LI = re.compile(r"<li\b[^>]*>(.*?)</li>", re.S)
_P_STRIP = re.compile(r"^<p\b[^>]*>|</p>$", re.I)


def _blocks_of(tag: str, chunk: str) -> List[Dict[str, Any]]:
    """top-level 요소 하나 → 블록 0개 이상.

    `ul`/`ol` 은 **`li` 낱개로 쪼갠다.** 규약이 「한 줄 = 한 순간」이고, 쇼케이스가
    `li` 하나씩 나타내기 때문이다. 다시 `<ul>` 로 묶는 것은 조립기
    (`render/manuscript.py::_body`)가 한다 — 낱개마다 `<ul>` 을 씌우면 목록 사이
    여백이 줄마다 붙어 장 높이가 30~40px 커진다.
    """
    if tag == "p":
        h = clean_html(_P_STRIP.sub("", chunk.strip()))
        return [{"kind": "p", "html": h}] if h else []
    if tag in ("ul", "ol"):
        out: List[Dict[str, Any]] = []
        for m in _LI.finditer(chunk):
            h = clean_html(m.group(1))
            if not h:
                continue
            one: Dict[str, Any] = {"kind": "li", "html": h}
            # 「예:」로 시작하는 줄은 **풀어 놓은 계산 예시**다. 이 교재에 100개 넘게
            # 있다. 대본을 쓰는 쪽이 「여기서 숫자를 짚어라」를 알아야 한다.
            if h.startswith("예:"):
                one["example"] = True
            out.append(one)
        return out
    if tag == "table":
        return [{"kind": "table", "html": clean_html(chunk, table=True)}]
    return []


# ── 읽기 ───────────────────────────────────────────────────────────────────
def parse(path: Path, *, id_prefix: str = "s") -> Dict[str, Any]:
    """해설요약 HTML 한 파일 → 묶음(`h2`)과 장(`h3`).

    `data_id` 는 **원문이 매긴 번호에서 만든다** — `bda1-01-03`. 자매 앱은 모델이
    지어낸 `data_id` 를 충돌 복구(`repair()`)했는데, 여기는 출처에 안 바뀌는 번호가
    있다. 다시 돌려도 같은 이름표가 나오고, 사람이 원문과 대조할 수 있다.
    """
    raw = path.read_text(encoding="utf-8", errors="replace")
    body = body_of(raw)
    title = ""
    if t := re.search(r"<title\b[^>]*>(.*?)</title>", raw, re.S | re.I):
        title = text_of(t.group(1))

    groups: List[Dict[str, Any]] = []
    slides: List[Dict[str, Any]] = []
    warn: List[str] = []
    cur: Optional[Dict[str, Any]] = None          # 지금 담고 있는 장
    gnum = 0                                       # 묶음 순번 (번호가 없을 때 대비)
    inum = 0                                       # 묶음 안 장 순번
    seen: Dict[str, int] = {}

    def close() -> None:
        nonlocal cur
        if cur is not None:
            slides.append(cur)
            cur = None

    def new_id(g: str, i: str) -> str:
        did = f"{id_prefix}-{g}-{i}"
        if did in seen:                            # 원문 번호가 겹치면 알리고 비킨다
            seen[did] += 1
            warn.append(f"번호가 겹칩니다: {did} → {did}x{seen[did]}")
            return f"{did}x{seen[did]}"
        seen[did] = 1
        return did

    def two(s: str, fallback: int) -> str:
        """`1` → `01`, `13` → `13`. 번호가 없으면 순번으로."""
        return f"{int(s):02d}" if s.isdigit() else f"{fallback:02d}"

    for tag, chunk in top_level(body):
        if tag == "h1":
            if not title:
                title = head_parts(chunk)["title"]
            continue

        if tag == "h2":
            close()
            gnum += 1
            inum = 0
            h = head_parts(chunk)
            if h["legacy"]:
                warn.append(f"구식 문번 배지 — 「{h['title']}」 의 문항 수가 없어 0 으로 둡니다")
            groups.append({"num": h["no"] or str(gnum), "seq": gnum,
                           "title": h["title"], "n": h["n"], "refs": h["refs"]})
            continue

        if tag == "h3":
            close()
            if not groups:                        # h2 없이 h3 가 먼저 나온 파일
                gnum += 1
                groups.append({"num": str(gnum), "seq": gnum, "title": "",
                               "n": 0, "refs": []})
                warn.append("묶음(h2) 없이 장(h3)이 먼저 나왔습니다")
            inum += 1
            g = groups[-1]
            h = head_parts(chunk)
            # `1.3.` 의 뒷자리를 장 번호로 쓴다. 없으면 묶음 안 순번.
            sub = h["no"].split(".")[-1] if "." in h["no"] else ""
            cur = {"data_id": new_id(two(g["num"], g["seq"]), two(sub, inum)),
                   "group": g["num"], "no": h["no"], "title": h["title"],
                   "n": h["n"], "refs": h["refs"], "blocks": [], "svg": ""}
            continue

        if tag == "svg":
            # ★ 원문에 이미 있는 그림은 **그대로 쓴다.** 이 교재에 다섯 개 있고,
            #   전부 원고 팔레트(#1F4E79 · #2E75B6 · #9DC3E6 · #DEEBF7)를 쓰고
            #   `viewBox` 로 그려져 있다. 다시 그릴 이유가 없다.
            if cur is None:
                warn.append("장(h3) 밖에 있는 그림을 버렸습니다")
                continue
            if cur["svg"]:
                warn.append(f"{cur['data_id']}: 그림이 둘 이상이라 첫 것만 씁니다")
                continue
            cur["svg"] = re.sub(r"\s+", " ", chunk).strip()
            continue

        blocks = _blocks_of(tag, chunk)
        if not blocks:
            continue
        if cur is None:
            # 묶음 머리말. **버린다** — 장에 속하지 않은 줄은 쇼케이스에서 갈 자리가
            # 없다(제목 바로 다음 형제만 그 장의 몸통이 된다). 버렸다고 말해 준다.
            if groups:
                warn.append(f"묶음 「{groups[-1]['title']}」 머리말 {len(blocks)}줄을 "
                            f"버렸습니다 — 장(h3) 밖의 글은 실을 자리가 없습니다")
            continue
        cur["blocks"] += blocks
    close()

    return {
        "file": str(path),
        "title": title,
        "groups": groups,
        "slides": slides,
        "chars": sum(len(text_of(b["html"])) for s in slides for b in s["blocks"]),
        "tables": sum(1 for s in slides
                      if any(b["kind"] == "table" for b in s["blocks"])),
        "svgs": sum(1 for s in slides if s["svg"]),
        "qn": len({r for s in slides for r in s["refs"]}),
        "n_total": sum(s["n"] for s in slides),
        "examples": sum(1 for s in slides for b in s["blocks"] if b.get("example")),
        "warnings": warn,
    }


def id_prefix_of(title: str) -> str:
    """제목 → 이름표 앞머리. `1과목 · 빅데이터 분석 기획` → `q1`.

    ★ **한 곳에서만 정한다.** 새 원고 화면(`static/js/start.js`)과 프로젝트를 만드는
      곳(`server.py`)이 서로 다른 규칙을 쓰면, 화면에 `q1` 이 보이는데 만들어진
      이름표는 `1` 이 된다 — 그 이름표에 그림 파일이 매달리므로 나중에 못 고친다.
      그래서 화면은 이 값을 `/api/peek` 에서 받아 간다.

    ★ 왜 `ws.ascii_slug(title)` 을 안 쓰는가: 이 교재의 제목은 한글이라 ascii 만
      남기면 「1」 한 글자가 된다. `1-01-03` 은 이름표처럼 안 읽힌다. `q` 는
      문제집(question)이고, 그 뒤의 수가 과목 번호다.
    """
    m = re.search(r"(\d+)\s*과목", title or "")
    if m:
        return f"q{int(m.group(1))}"
    if m := re.match(r"\s*(\d+)", title or ""):
        return f"q{int(m.group(1))}"
    # 번호가 없으면 라틴 낱말에서 딴다. 그것도 없으면 `q`.
    w = re.findall(r"[A-Za-z]{2,}", title or "")
    return (w[0][:8].lower() if w else "q")


def peek(path: Path) -> Dict[str, Any]:
    """새 원고 화면이 파일을 넣기 **전에** 보여 줄 것. 파싱 전체를 돌리고 숫자만 낸다.

    (파싱이 밀리초 단위라 미리 보기와 본 실행에서 셈법이 갈릴 이유가 없다. 자매 앱의
    `/api/peek` 이 PDF 앞뒤 몇 쪽만 읽었던 것은 PDF 가 느려서였다.)
    """
    d = parse(path)
    return {
        "title": d["title"],
        "id_prefix": id_prefix_of(d["title"]),
        "groups": len(d["groups"]),
        "slides": len(d["slides"]),
        "tables": d["tables"],
        "svgs": d["svgs"],
        "qn": d["qn"],
        "chars": d["chars"],
        "examples": d["examples"],
        # ★ **시각물을 얼마나 만들어야 하는가.** 이 앱에서 돈이 드는 자리가 그것이라
        #   (장마다 표 아니면 그림 하나 — 2026-08-20 지시), 넣기 전에 알려 준다.
        #   b4 가 여섯 장씩 묶어 부르니 이 수 ÷ 6 이 호출 횟수다.
        "need_figure": len(d["slides"]) - d["tables"] - d["svgs"],
        "warnings": d["warnings"][:6],
        # 묶음 목록 — 어느 묶음이 큰지가 여기서 보인다(4과목 「데이터 시각화」가 21장이다)
        "outline": [{"num": g["num"], "title": g["title"], "n": g["n"],
                     "slides": sum(1 for s in d["slides"] if s["group"] == g["num"])}
                    for g in d["groups"]],
    }


def to_markdown(doc: Dict[str, Any]) -> str:
    """사람이 눈으로 훑는 자리. 파이프라인은 이걸 안 읽는다(`sections.json` 을 읽는다)."""
    out = [f"# {doc['title']}", ""]
    gseen = None
    for s in doc["slides"]:
        if s["group"] != gseen:
            gseen = s["group"]
            g = next((x for x in doc["groups"] if x["num"] == gseen), {})
            out += [f"## {gseen}. {g.get('title', '')}", ""]
        head = f"### {s['no']} {s['title']}"
        if s["n"]:
            head += f"  〔문항 {s['n']}〕"
        out += [head, f"`{s['data_id']}`", ""]
        for b in s["blocks"]:
            out.append(("- " if b["kind"] == "li" else "") + text_of(b["html"]))
        if s["svg"]:
            out.append(f"(그림 — {svg_label(s["svg"])})")
        out.append("")
    return "\n".join(out) + "\n"


if __name__ == "__main__":                        # python -m core.qdoc _context/*.html
    import sys

    for arg in sys.argv[1:]:
        d = parse(Path(arg), id_prefix="x")
        print(f"\n{'=' * 70}\n{Path(arg).name}  —  {d['title']}")
        print(f"  묶음 {len(d['groups'])} · 장 {len(d['slides'])} · 표 {d['tables']} · "
              f"그림 {d['svgs']} · 문번 {d['qn']} · 문항합 {d['n_total']} · "
              f"예시 {d['examples']} · 본문 {d['chars']:,}자")
        lines = [sum(block_lines(b) for b in s["blocks"]) + (1 if s["svg"] else 0)
                 for s in d["slides"]]
        over = [(s["data_id"], n) for s, n in zip(d["slides"], lines) if n > 6]
        bare = [s["data_id"] for s in d["slides"]
                if not s["svg"] and not any(b["kind"] == "table" for b in s["blocks"])]
        empty = [s["data_id"] for s in d["slides"] if not s["blocks"]]
        print(f"  줄: 최소 {min(lines)} · 중간 {sorted(lines)[len(lines) // 2]} · "
              f"최대 {max(lines)} · 6줄 초과 {len(over)}장")
        print(f"  시각물 없는 장 {len(bare)} · 몸통 빈 장 {len(empty)}")
        if over:
            print(f"    넘침: {', '.join(f'{a}({b})' for a, b in over[:8])}")
        if empty:
            print(f"    빈 장: {', '.join(empty[:8])}")
        for w in d["warnings"]:
            print(f"  ! {w}")
