# -*- coding: utf-8 -*-
"""스테이지 레지스트리 — DAG · 입력 해시 · 캐시 · resume.

**재실행 가능성이 이 파일의 존재 이유다.** Claude 호출은 비싸다. 한 스테이지를
다시 돌린다고 앞뒤가 같이 돌면 안 되고, 프롬프트를 고쳤을 때는 정확히 그
스테이지와 하위만 stale 이 되어야 한다.

캐시 봉투는 스테이지마다 같다:

    { "stage": "b3-say", "code_version": 1, "input_hash": "sha256:…",
      "model": "claude-opus-5", "cost_usd": 0.184,
      "status": "ok|degraded|skipped", "warnings": [], "data": {…} }

`input_hash` = (상위 스테이지 data + 읽는 project.json 서브셋 + **프롬프트 파일
원문** + code_version) 의 canonical JSON sha256. 프롬프트를 고치면 그 스테이지가
stale 이 된다 — 코드를 안 고쳤어도.

★ 규칙: **Claude 스테이지는 stale 이어도 자동 실행하지 않는다.** 돈은 명시적
  클릭에만 쓴다. 결정론 스테이지(ffmpeg·gh·조립·렌더)만 자동 실행 대상이다.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core import workspace as ws

PROMPTS = Path(__file__).resolve().parent.parent / "llm" / "prompts"


# ── 캐시 ───────────────────────────────────────────────────────────────────
def cache_path(pid: int, slug: str, stage: str) -> Path:
    return ws.cache_dir(pid, slug) / f"{stage}.json"


def read_cache(pid: int, slug: str, stage: str) -> Optional[Dict[str, Any]]:
    return ws.read_json(cache_path(pid, slug, stage), None)


def write_cache(pid: int, slug: str, stage: str, *, input_hash: str, data: Any,
                code_version: int, model: str = "", cost_usd: float = 0.0,
                status: str = "ok", warnings: Optional[List[str]] = None) -> Dict[str, Any]:
    env = {
        "stage": stage,
        "code_version": int(code_version),
        "input_hash": input_hash,
        # ★ 언제 돌았는가. 파일 시각(mtime)으로도 알 수 있지만 복사·백업 한 번에
        #   흐트러진다. "최근 한 일" 목록이 이걸 읽는다 — 무엇을 이미 했고 무엇을
        #   다시 해야 하는지가 이 툴에서 가장 자주 잃는 감각이라(2026-08-14 지적:
        #   "영상을 렌더링한 건지 그 앞선 슬라이드를 렌더링한 건지 모르겠다"),
        #   기록을 남기는 쪽이 맞다.
        "at": datetime.now().isoformat(timespec="seconds"),
        "model": model,
        "cost_usd": round(float(cost_usd), 4),
        "status": status,
        "warnings": warnings or [],
        "data": data,
    }
    ws.write_json(cache_path(pid, slug, stage), env)
    return env


def cached_data(pid: int, slug: str, stage: str) -> Any:
    env = read_cache(pid, slug, stage)
    return (env or {}).get("data")


def outline_of(pid: int, slug: str) -> Dict[str, Any]:
    """**실제로 쓸** 목차 — b2 가 낸 것 위에 사람 손편집을 얹는다.

    ★ 목차 자체는 **모델이 만들지 않는다.** 원문 HTML 의 `h2`/`h3` 가 이미 목차이고
      (`core/qdoc.py`), 여섯 줄을 넘는 장을 쪼개는 것까지가 b2 다 — 둘 다 결정론이다.
      모델이 얹는 것은 장마다 「말할 글(`say`)」과 「그릴 것」이며 그것은 b3 다.
      사람이 얹는 것은 제목 손질과 장 빼기이고, 그것이 아래 `overrides` 다.

    그래서 대본을 쓰는 곳(b3)도, 그림을 그리는 곳(b4)도, 조립하는 곳(b6)도 b2 캐시를
    직접 읽지 않고 여기를 읽는다. 한 곳에서만 병합해야 화면에 보이는 목차와 원고에
    박히는 목차가 안 갈린다.

    손편집은 **`data_id` 를 키로 하는 dict** 다(배열이 아니다). 배열이면 제목 하나만
    고쳐도 나머지 전부를 같이 보내야 하고, 그 사이에 장이 바뀌면 남의 값을 덮어쓴다.
    """
    base = dict(cached_data(pid, slug, "b2-fit") or {})
    slides: List[Dict[str, Any]] = [dict(s) for s in (base.get("slides") or [])]
    ov = ws.load_overrides(pid, slug)
    patch: Dict[str, Any] = ov.get("slides") or {}
    dropped = set(ov.get("dropped") or [])

    out: List[Dict[str, Any]] = []
    for s in slides:
        did = s.get("data_id")
        if did in dropped:                     # 사람이 뺀 장 — 원장에는 남는다
            continue
        for k, v in (patch.get(did) or {}).items():
            s[k] = v
        out.append(s)

    # 사람이 새로 만든 장은 목차 뒤가 아니라 **`after` 가 가리키는 자리**에 꽂는다
    for did, add in (ov.get("added") or {}).items():
        one = dict(add or {})
        one["data_id"] = did
        after = one.pop("after", None)
        idx = next((i + 1 for i, s in enumerate(out) if s.get("data_id") == after),
                   len(out))
        out.insert(idx, one)

    base["slides"] = out
    for k in ("title", "book", "groups"):
        if k in ov:
            base[k] = ov[k]
    return base


# ── 해시 ───────────────────────────────────────────────────────────────────
def _canonical(obj: Any) -> str:
    """키 정렬 + 고정 구분자. dict 순서가 바뀌었다고 stale 이 되면 안 된다."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _prompt_text(name: Optional[str]) -> str:
    if not name:
        return ""
    p = PROMPTS / name
    try:
        return p.read_text(encoding="utf-8")
    except OSError:
        return f"<missing:{name}>"


@dataclass
class Stage:
    key: str                      # "b3-say"
    label: str                    # "장 나누기"
    step: str                     # workspace.STEPS 키
    kind: str                     # "det"(결정론) | "claude" | "ext"(외부 프로세스)
    deps: List[str] = field(default_factory=list)
    prompt: Optional[str] = None          # llm/prompts/<name>
    reads: List[str] = field(default_factory=list)   # project.json 에서 읽는 키
    code_version: int = 1
    run: Optional[Callable[..., Any]] = None         # None = 아직 구현 전

    @property
    def is_claude(self) -> bool:
        return self.kind == "claude"

    def input_hash(self, pid: int, slug: str, project: Dict[str, Any]) -> str:
        payload = {
            "code_version": self.code_version,
            "prompt": _prompt_text(self.prompt),
            "project": {k: project.get(k) for k in sorted(self.reads)},
            "deps": {d: cached_data(pid, slug, d) for d in sorted(self.deps)},
        }
        return "sha256:" + hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()[:32]


# ── 스테이지 정의 ──────────────────────────────────────────────────────────
# 순서 = 화면에 보이는 순서 = 실행 순서.
#
#   b1 글 읽기 → b2 대본 → b3 줄 맞추기 → b4 그림 → b6 조립 → b7 실측
#
# ★ 자매 앱(book2summaryhtml)과 키를 맞춰 뒀다. `b5`·`b8` 이 비어 있는 것도 그대로다
#   — 캐시 파일 이름이 곧 스테이지 키라서, 번호를 다시 매기면 두 앱을 나란히 놓고
#   비교할 수 없게 된다. 바뀐 것은 `b1`(pdf→html)과 `b3`(write→fit) 둘이다.
#
# ★ **`target_min` 을 읽는 스테이지가 하나도 없다.** 자매 앱은 b2·b6·b7 이 목표 영상
#   길이를 읽었다(목표를 바꾸면 그 단계가 낡아야 했다). 여기는 목표를 안 걸기 때문에
#   낡음의 이유에서도 사라졌다 — 자세한 까닭은 `core/narration.py` 머리말에 있다.
#
# ★ 마지막이 실측이다. 규약을 어긴 원고를 넘기면 발표 쇼케이스가 받아서 장이 통째로
#   비거나 글자 크기가 장마다 들쭉날쭉해진다. 그 사실을 저쪽에서 알게 되면 이미
#   늦다 — 여기서 걸러야 한다.
_DEFS: List[Stage] = [
    # 해설요약 HTML 은 안 바뀐다. 그래서 결정론이고, 다시 돌려도 돈이 안 든다.
    # ★ 자매 앱의 b1 은 PDF 에서 글을 **뽑아냈다**(폰트 크기로 제목을 찾는 짐작이
    #   섞인 일이다). 여기 b1 은 원문이 이미 매긴 구조를 **읽어 온다** — 짐작이 없다.
    Stage("b1-html", "글 읽기", "source", "det",
          reads=["htmls", "id_prefix"], code_version=1),
    # ★ **장이 여기서 확정된다.** 원문의 h3 가 장이지만, 여섯 줄을 넘는 장은 둘로
    #   쪼개야 한다(`bda1-01-01` → `…-01b`). 결정론이고 공짜다.
    #
    #   ★★ 이 단계가 **대본보다 앞에 있는 것이 중요하다.** 거꾸로 두었다가 마른
    #      실행에서 「data-say 88/95장」이 나왔다 — 쪼개서 생긴 일곱 장에 대본이
    #      없었고, 그 장은 발표 쇼케이스에서 **저쪽이 지은 짧은 내레이션**을 읽는다.
    #      우리가 쓴 글을 읽히려고 만든 앱에서 그것이 새어 나가면 안 된다.
    #      쪼개기가 공짜이므로 먼저 하고, 확정된 장마다 대본을 쓴다.
    Stage("b2-fit", "줄 맞추기", "outline", "det",
          deps=["b1-html"], code_version=1),
    # ★ 여기서 만드는 것은 **장 나누기가 아니라 대본**이다. 장은 원문의 h3 와 b2 의
    #   쪼개기가 이미 정해 놓았다(규약 2-2: h3 개수 = 슬라이드 개수). 그래서 이
    #   단계는 목차를 발명하지 않고, 장마다 「무엇을 말할까」와 「무엇을 그릴까」만
    #   정한다.
    #
    #   b2 캐시가 아니라 `outline_of()` 를 읽는다. 그래서 손편집이 낡음의 이유가
    #   되도록 `outline_rev` 를 같이 읽는다 — 제목을 고쳐 놓고 "할 일 없음" 이면
    #   사람이 무엇을 믿어야 할지 알 수 없다.
    Stage("b3-say", "대본 쓰기", "draft", "claude",
          deps=["b1-html", "b2-fit"], prompt="say.md",
          reads=["title", "book", "id_prefix", "tone", "outline_rev", "models"],
          code_version=1),
    # ★ **장마다 시각물이 하나씩 있어야 한다**(2026-08-20 지시). 표가 있는 장은 표가
    #   그 자리를 맡고, 원문에 이미 그림이 있는 장은 그것을 쓰고, 나머지를 여기서
    #   그린다. b7 이 시각물 없는 장을 실패로 잡는다.
    Stage("b4-figure", "그림", "figure", "claude",
          deps=["b2-fit", "b3-say"], prompt="figure.md",
          reads=["outline_rev", "models"], code_version=1),
    Stage("b6-assemble", "원고 조립", "export", "det",
          deps=["b2-fit", "b3-say", "b4-figure"],
          reads=["title", "book", "slug", "htmls", "outline_rev"], code_version=1),
    # playwright 로 실제 브라우저에 띄워 잰다. 자로 재지 않은 "규약을 지켰다"는
    # 말은 믿을 것이 못 된다 — 규약의 숫자가 전부 픽셀이기 때문이다.
    # 마지막 단계다. 여기까지 오면 `10_내보내기/` 에 원고가, `bak/` 에 대본과 실측이 있다.
    Stage("b7-check", "실측 검증", "export", "ext",
          deps=["b6-assemble"], reads=["manuscript"], code_version=1),
]

STAGES: Dict[str, Stage] = {s.key: s for s in _DEFS}
ORDER: List[str] = [s.key for s in _DEFS]


# ── 상태 ───────────────────────────────────────────────────────────────────
def stage_states(pid: int, slug: str, project: Dict[str, Any]) -> List[Dict[str, Any]]:
    """화면의 스테이지 그리드가 쓰는 것. missing / stale / fresh / degraded."""
    out: List[Dict[str, Any]] = []
    blocked_by: Optional[str] = None

    for key in ORDER:
        st = STAGES[key]
        env = read_cache(pid, slug, key)
        want = st.input_hash(pid, slug, project)

        if env is None:
            state = "missing"
        elif env.get("input_hash") != want:
            state = "stale"
        elif env.get("status") == "degraded":
            state = "degraded"
        elif env.get("status") == "skipped":
            state = "skipped"
        else:
            state = "fresh"

        # 상위가 아직 안 돌았으면 이 스테이지는 시작할 수 없다
        missing_deps = [d for d in st.deps
                        if (read_cache(pid, slug, d) or {}).get("data") is None]

        out.append({
            "key": key,
            "label": st.label,
            "kind": st.kind,
            "step_dir": ws.STEPS[st.step][0],
            "deps": st.deps,
            "state": state,
            "blocked": bool(missing_deps),
            "missing_deps": missing_deps,
            "implemented": st.run is not None,
            # ★ Claude 스테이지는 stale 이어도 자동 실행 대상이 아니다
            "auto": (not st.is_claude) and state in ("missing", "stale") and not missing_deps,
            "cost_usd": (env or {}).get("cost_usd", 0.0),
            "model": (env or {}).get("model", ""),
            "warnings": (env or {}).get("warnings", []),
        })
        if blocked_by is None and state != "fresh":
            blocked_by = key

    return out


def total_cost(pid: int, slug: str) -> float:
    return round(sum((read_cache(pid, slug, k) or {}).get("cost_usd", 0.0)
                     for k in ORDER), 4)
