# -*- coding: utf-8 -*-
"""B7 실측 검증 — **이 앱의 값어치가 여기 있다.**

규약을 지켰는지 말로 확인하지 않는다. 원고를 진짜 브라우저에 띄우고 장마다 높이를
잰다. 규약의 숫자가 전부 픽셀이라, 재지 않은 「지켰습니다」는 믿을 것이 못 된다.

여기서 안 잡으면 발표 쇼케이스가 받아서 조용히 이상해진다 — 넘친 장은 그 장만
축소되어 장을 넘길 때마다 글자 크기가 튀고, 빈 장은 제목만 덩그러니 남는다.
저쪽에서 알게 되면 이미 늦다.

★ **`bare`(표도 그림도 없는 장)가 여기서는 규약 위반이다.** 자매 앱에서는 위반이
  아니었다 — 거기서 그림은 「있으면 좋은 것」이고, 그림 단계를 안 돌린 원고를 재면
  스물한 장이 통째로 위반으로 떠서 진짜 위반이 그 사이에 묻혔기 때문이다.
  이 앱은 **장마다 시각물이 하나씩 있어야 한다**(2026-08-20 지시). 그러니 없는 것은
  「아직 안 그린 것」이 아니라 **어긋난 것**이다.

★ 픽셀만 재지 않는다. **파일을 글자로도 검사한다** — `vh`·`@import`·`position:fixed`
  같은 것은 브라우저에서 멀쩡히 보이지만 저쪽 파이프라인에서 터진다. 조립기가
  구조로 못 박아 두었으니 나올 일이 없지만, 나올 일이 없는 것을 확인하는 것이
  검사기의 일이다.

★ Claude 를 안 부른다. 돈이 안 들고, 몇 번을 돌려도 된다.
★ playwright 가 없으면 **멈추지 않고 건너뛴다.** 잴 수 없다는 것과 어긋났다는
  것은 다른 말이다 — `status="skipped"` 로 남겨서 화면이 그 차이를 보여 준다.
  다만 글자 검사는 node 없이도 되므로 그것만은 한다.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List

from core import config, narration as nr, workspace as ws
from pipeline.registry import STAGES, cached_data, write_cache

APP = Path(__file__).resolve().parent.parent
SCRIPT = APP / "tools" / "measure.mjs"
TIMEOUT = 300

# 어긋남의 종류 → 사람에게 할 말. **무엇을 하라고**까지 적는다.
WHY = {
    "over": ("한 화면을 넘쳤습니다", "h3 를 하나 더 만들어 나누세요 (내용은 그대로)"),
    "longer": ("줄이 너무 많습니다", "여섯 줄 안쪽으로 줄이거나 장을 나누세요"),
    "empty": ("몸통이 없습니다", "원문에 그 장의 본문이 있는지 보세요"),
    "bare": ("표도 그림도 없습니다", "3번의 그림 단계를 다시 돌리세요"),
}

# 파일에 있으면 안 되는 것. **저쪽에서 터지는 것들**이다.
#
#   vh·vw          배치가 944px 상자에서 일어난 뒤 확대되는데, 뷰포트 단위는
#                  1920×1080 덱을 기준으로 풀려서 장 높이가 통째로 달라진다
#   @import        완성본은 파일 한 장으로 나가서 바깥 것이 안 따라간다
#   position:fixed 장을 넘겨도 그 자리에 붙어 있는다
#   <img src=      같은 이유. 그림은 인라인 <svg> 로만
#   <script>       저쪽이 <script> 를 전부 제거하고 innerHTML 로 넣는다.
#                  스크립트로 만든 것은 화면에 안 나타난다
FORBID = [
    ("vh 단위", re.compile(r"[\d.]+vh\b")),
    ("vw 단위", re.compile(r"[\d.]+vw\b")),
    ("@import", re.compile(r"@import")),
    ("position:fixed", re.compile(r"position\s*:\s*fixed")),
    ("바깥 이미지", re.compile(r"<img\b", re.I)),
    ("script 태그", re.compile(r"<script\b", re.I)),
    ("바깥 링크", re.compile(r'<link\b|url\s*\(\s*[\'"]?https?:', re.I)),
]


# 검사 전에 걷어 낼 것 — **주석.** 원고 CSS 에 이런 주석이 있다:
#
#     /* JS 를 쓰지 않는다: 이 원고를 받는 쪽이 <script> 를 전부 제거하고
#        innerHTML 로 넣기 때문에 … */
#
# 글자로만 보면 이것과 진짜 `<script>` 태그를 구별할 수 없다. 실제로 마른 실행에서
# 「script 태그 1곳」이 떴는데 원고에는 실행되는 것이 하나도 없었다. **주석은
# 실행되지도, 배치에 끼어들지도 않는다** — 세지 않는 것이 맞다.
_STRIP = [
    re.compile(r"<!--.*?-->", re.S),      # HTML 주석 (원고 머리말이 여기 있다)
    re.compile(r"/\*.*?\*/", re.S),       # CSS 주석 (DOC_CSS 안의 설명)
]


def bare_text(path: Path) -> str:
    """주석을 걷어 낸 파일 글자. **세는 것과 찾는 것이 같은 글을 봐야 한다.**"""
    raw = path.read_text(encoding="utf-8", errors="replace")
    for rx in _STRIP:
        raw = rx.sub(" ", raw)
    return raw


def text_check(raw: str) -> List[str]:
    """파일을 글자로 훑는다. 브라우저 없이도 되는 검사다."""
    out: List[str] = []
    for name, rx in FORBID:
        if hits := rx.findall(raw):
            out.append(f"{name} {len(hits)}곳")
    return out


def run(job, pid: int, slug: str, project: Dict[str, Any], *, force: bool = False):
    stage = STAGES["b7-check"]
    cfg = config.load()["manuscript"]
    built = cached_data(pid, slug, "b6-assemble") or {}
    path = Path(built.get("file") or "")
    if not path.is_file():
        raise RuntimeError("원고 조립(b6-assemble)을 먼저 돌리세요")

    # ── 글자 검사 — node 가 없어도 한다 ────────────────────────────────────
    raw = bare_text(path)
    forbidden = text_check(raw)
    # ★ **주석을 걷어 낸 글에서 센다.** 원고 CSS 의 주석에 「`<h3>` 안에 넣어도
    #   된다」가 있어서, 파일 전체를 세면 장이 하나 더 있는 것으로 나온다. 마른
    #   실행에서 「h3 는 96개인데 장은 95개」가 그것이었다 — 입력 파일을 파싱할
    #   때 막은 함정(`core/qdoc.py` 함정 1)이 **우리 산출물에서 되돌아온** 것이다.
    n_h3 = len(re.findall(r"<h3\b", raw))
    if forbidden:
        job.add_log("금지 문법: " + " · ".join(forbidden))
    else:
        job.add_log("금지 문법 없음 (vh·vw·@import·fixed·img·script·바깥 링크)")

    node = shutil.which("node")
    if not node or not SCRIPT.is_file():
        job.add_log("node 나 measure.mjs 가 없어 픽셀 실측을 건너뜁니다")
        job.add_log("setup.bat 을 다시 돌리면 playwright 가 깔립니다")
        warn = ["실측하지 못했습니다 — 한 판에 들어가는지 모릅니다"]
        return write_cache(pid, slug, "b7-check",
                           input_hash=stage.input_hash(pid, slug, project),
                           data={"measured": False, "slides": n_h3,
                                 "violations": [], "forbidden": forbidden},
                           code_version=stage.code_version, status="skipped",
                           warnings=warn + forbidden)

    job.progress(0, 1, "브라우저에 띄워 재는 중")
    cmd = [node, str(SCRIPT), str(path),
           "--width", str(int(cfg["box_w"]) + 16),      # UA body margin 8px × 2
           "--box", str(cfg["box_h"]),
           "--max-blocks", str(cfg["max_blocks"])]
    try:
        r = subprocess.run(cmd, cwd=str(APP), capture_output=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"실측이 {TIMEOUT}초 안에 안 끝났습니다") from None
    if r.returncode != 0:
        tail = (r.stderr or b"").decode("utf-8", "replace").strip()
        # ★ **playwright 가 안 깔린 것은 실패가 아니다.** node 는 있는데 모듈이
        #   없는 경우다(setup 을 아직 안 돌렸거나, npm 이 없어서 그 단계가 건너뛰
        #   어졌다). 「잴 수 없다」와 「어긋났다」는 다른 말이라, 여기서 터지면
        #   멀쩡한 원고를 두고 사람이 무엇이 잘못됐는지 찾게 된다.
        if "ERR_MODULE_NOT_FOUND" in tail or "Cannot find module" in tail:
            job.add_log("playwright 가 없어 픽셀 실측을 건너뜁니다")
            job.add_log("setup.bat 을 다시 돌리거나 `npm install` 후 "
                        "`npx playwright install chromium` 을 하세요")
            return write_cache(pid, slug, "b7-check",
                               input_hash=stage.input_hash(pid, slug, project),
                               data={"measured": False, "slides": n_h3,
                                     "violations": [], "forbidden": forbidden},
                               code_version=stage.code_version, status="skipped",
                               warnings=["실측하지 못했습니다 — playwright 가 없습니다"]
                                        + forbidden)
        raise RuntimeError(f"실측이 실패했습니다 ({r.returncode})\n{tail[-400:]}")

    try:
        report = json.loads((r.stdout or b"").decode("utf-8"))
    except json.JSONDecodeError:
        raise RuntimeError("실측 결과를 못 읽었습니다") from None

    slides: List[Dict[str, Any]] = report.get("slides") or []
    if not slides:
        raise RuntimeError("장을 하나도 못 찾았습니다 — 원고의 h3 구조를 확인하세요")

    bad: List[Dict[str, Any]] = []
    for s in slides:
        flags = [k for k in WHY if s.get(k)]
        if flags:
            bad.append({"id": s.get("id") or "", "title": s.get("title") or "",
                        "height": s.get("height"), "lines": s.get("lines"),
                        "flags": flags})

    heights = [s.get("height") or 0 for s in slides]
    line_list = [s.get("lines") or 0 for s in slides]
    n_say = sum(1 for s in slides if s.get("say"))
    n_svg = sum(1 for s in slides if s.get("svg"))
    n_tab = sum(1 for s in slides if s.get("table"))
    n_bare = sum(1 for s in slides if s.get("bare"))
    lines = sum(line_list)

    # 실측은 **되짚을 때만** 보는 값이라 넘기는 칸에 두지 않는다 — `bak/` 으로.
    ws.write_json(ws.step_dir(pid, slug, "export") / "bak" / "실측.json", report)

    # 규약 편지의 「붙임」과 같은 꼴로 찍는다 — 사람이 그 편지와 나란히 읽는다.
    job.add_log(f"{len(slides)}장 · 줄 {lines}개 "
                f"(장당 최소 {min(line_list)} · 평균 {lines / len(slides):.1f} · "
                f"최대 {max(line_list)})")
    job.add_log(f"높이 최대 {max(heights)}px / {cfg['box_h']}px · "
                f"한 화면을 넘친 장 {sum(1 for s in slides if s.get('over'))}개")
    # ★ 이 앱에서 사람이 가장 자주 확인할 줄이다. 규약이 「장마다 하나」라서.
    job.add_log(f"시각물: 그림 {n_svg}장 · 표 {n_tab}장 · "
                f"**없는 장 {n_bare}개** ({len(slides) - n_bare}/{len(slides)})")
    # ★ 대본 글자 수가 곧 영상 길이라, 원고에 실제로 박힌 `data-say` 를 여기서
    #   센다. **판정하지 않는다** — 목표가 없다(까닭은 core/narration.py 머리말).
    said = (sum(int(s.get("say") or 0) for s in slides)
            + int(report.get("intro") or 0) + int(report.get("outro") or 0))
    thin = sorted((s for s in slides if s.get("say")),
                  key=lambda s: int(s.get("say") or 0))[:5]
    job.add_log(f"data-say {n_say}/{len(slides)}장 · {said:,}자 → 약 {nr.clock(said)}")
    if thin:
        job.add_log("가장 짧은 장: "
                    + ", ".join(f"{s.get('id')}({s.get('say')}자)" for s in thin))

    warn: List[str] = list(forbidden)
    if n_h3 != len(slides):
        # h3 개수 = 슬라이드 개수가 규약이다. 어긋나면 저쪽에서 장이 밀린다.
        warn.append(f"h3 는 {n_h3}개인데 장은 {len(slides)}개로 잡혔습니다")
        job.add_log(warn[-1])
    if report.get("wide"):
        warn.append("가로로 밀렸습니다 — 표나 그림이 944px 을 넘습니다")
        job.add_log(warn[-1])
    for b in bad[:12]:
        what, fix = WHY[b["flags"][0]]
        job.add_log(f"{b['id']} {b['title'][:28]} — {what} "
                    f"({b['height']}px · {b['lines']}줄) → {fix}")
    if len(bad) > 12:
        job.add_log(f"… 그 밖에 {len(bad) - 12}개. bak/실측.json 에 전부 있습니다")
    if bad:
        warn.append(f"규약에 어긋난 장 {len(bad)}개")
    if not warn:
        job.add_log("규약에 어긋난 장 없음 — 그대로 발표 쇼케이스에 넣어도 됩니다")

    return write_cache(pid, slug, "b7-check",
                       input_hash=stage.input_hash(pid, slug, project),
                       data={"measured": True, "slides": len(slides), "lines": lines,
                             "max_height": max(heights), "violations": bad,
                             "wide": bool(report.get("wide")),
                             "forbidden": forbidden, "h3": n_h3,
                             "svg": n_svg, "table": n_tab, "bare": n_bare,
                             "say": n_say, "say_chars": said,
                             "clock": nr.clock(said)},
                       code_version=stage.code_version,
                       status="degraded" if warn else "ok", warnings=warn)


STAGES["b7-check"].run = run
