/* 현황판 — **무엇이 남았나. 다음 숫자를 누르면 된다.**
 *
 * 발표 쇼케이스의 현황판은 씬 × 4열 매트릭스다. 거기서는 확정할 것이 장마다
 * 넷이라 그 모양이 맞았다. 여기는 다르다 — 확정할 것은 장마다가 아니라 **단계마다**
 * 하나고, 단계가 여섯 개뿐이다. 그래서 여섯 줄짜리 사다리로 둔다.
 *
 * ★ 순서가 곧 규칙이다. 앞이 안 끝났으면 뒤는 눌리지 않는다. 목차를 확정하기 전에
 *   몸통을 쓰면 예순 장을 다시 써야 한다 — 그게 이 앱에서 제일 비싼 실수다.
 *
 * ★ **돈이 드는 단계와 안 드는 단계를 눈으로 갈라 놓는다.** 다시 눌러도 되는 것과
 *   누를 때마다 값을 치르는 것이 같은 모양이면, 사람이 조심하느라 아무것도 못 누른다.
 */
"use strict";

import { $, el, api, icon, toast } from "./util.js";
import { state, getStages, invalidateStages, guard } from "./store.js";
import { navigate } from "./shell.js";
import { runSteps } from "./runner.js";

export const meta = {
  title: "현황판",
  subtitle: "무엇이 남았나. 위에서부터 차례로 누르면 됩니다",
};

/* 사람이 누르는 순서. **`core/steps.py` 의 STEPS 와 같은 값이어야 한다.** */
const STEPS = [
  {n: 1, name: "글 읽기", keys: ["b1-html"],
   why: "해설요약 HTML 의 h2·h3 를 읽어 옵니다 — 목차가 이미 거기 있습니다",
   paid: false},
  // ★ 2번이 **돈 안 드는 단계**다. 자매 앱에서는 여기가 가장 비쌌다(장을 발명하고
  //   대본까지 한 호출에 냈다). 여기서는 장이 원문에 이미 나뉘어 있어서, 남은
  //   일은 여섯 줄을 넘는 장을 쪼개는 셈뿐이다.
  {n: 2, name: "줄 맞추기", keys: ["b2-fit"],
   why: "한 판 여섯 줄. 넘치는 장은 나눕니다 — 여기서 장이 확정됩니다", paid: false,
   go: "/outline", goLabel: "목차 보기"},
  {n: 3, name: "대본과 그림", keys: ["b3-say", "b4-figure"],
   why: "장마다 말할 글을 쓰고, 표 아니면 그림을 하나씩 채웁니다", paid: true,
   go: "/draft", goLabel: "원고 보기"},
  {n: 4, name: "마무리 — 조립하고 재기", keys: ["b6-assemble", "b7-check"],
   why: "원고·대본을 파일로 쓰고 944×507 을 진짜로 잽니다", paid: false,
   go: "/export", goLabel: "파일 보기"},
];

const STATE_TXT = {
  missing: ["아직", "idle"],
  stale: ["다시 해야 함", "warn"],
  fresh: ["됨", "ok"],
  degraded: ["됐지만 경고", "warn"],
  skipped: ["건너뜀", "idle"],
};

/* ── 시각물 ────────────────────────────────────────────────────────────────
 *
 * 사다리 맨 위에 둔다. 자매 앱은 여기에 **목표 길이**를 두었다(15/30/60분 칩).
 * 그것이 장 나누기의 입력이었기 때문이다. 이 앱은 목표를 안 걸어서 고를 것이 없다.
 *
 * 그 자리에 와야 하는 것은 **이 앱에서 사람이 가장 자주 확인하는 수**다:
 * 장마다 표 아니면 그림이 하나씩 있어야 하는데(2026-08-20 지시), 지금 몇 장이
 * 비었는가. 그 수가 3번을 다시 누를 이유이고, 0 이 되면 넘길 수 있다.
 *
 * ★ 세는 것은 여기가 아니다. b6(조립)과 b7(실측)이 세어 캐시에 적어 둔 값을 읽는다 —
 *   화면이 따로 세면 원고와 화면이 갈리는 순간이 온다.
 */
async function visualCard(box) {
  let d;
  try {
    d = await api(`/api/projects/${state.projectId}/stages`);
  } catch { return; }

  const cache = {};
  for (const st of d.stages || []) cache[st.key] = st;
  const built = cache["b6-assemble"] || {};
  const checked = cache["b7-check"] || {};
  // 아직 조립 전이면 할 말이 없다 — 빈 카드를 두지 않는다.
  if (built.state === "missing" && checked.state === "missing") {
    box.innerHTML = "";
    return;
  }

  let info;
  try {
    info = await api(`/api/projects/${state.projectId}/outline`);
  } catch { info = null; }

  box.innerHTML = "";
  const row = el("div", "step lenhead");
  const hd = el("div", "step-hd");
  hd.append(el("span", "step-name", "장마다 표 아니면 그림"));

  const slides = (info && info.slides) || [];
  const filled = slides.filter((s) => s.has_svg || s.has_table);
  const bare = slides.filter((s) => !(s.has_svg || s.has_table));
  if (slides.length) {
    hd.appendChild(el("span", `pill ${bare.length ? "warn" : "ok"}`,
      `${filled.length} / ${slides.length}`));
  }
  row.appendChild(hd);

  if (slides.length) {
    const nSvg = slides.filter((s) => s.has_svg).length;
    const nTab = slides.filter((s) => s.has_table && !s.has_svg).length;
    const said = slides.reduce((a, s) => a + (s.say_chars || 0), 0);
    row.appendChild(el("div", "step-why",
      `장 ${slides.length}개 · 그림 ${nSvg} · 표 ${nTab} · `
      + `대본 ${said.toLocaleString()}자`));
  }
  if (bare.length) {
    row.appendChild(el("div", "step-warn",
      `시각물이 없는 장 ${bare.length}개 — 3번의 그림 단계를 다시 누르면 `
      + `남은 장만 새로 만듭니다. ${bare.slice(0, 6).map((s) => s.data_id).join(", ")}`
      + (bare.length > 6 ? " …" : "")));
  } else if (slides.length) {
    row.appendChild(el("div", "step-why",
      "빈 장이 없습니다 — 그대로 발표 쇼케이스에 넣어도 됩니다"));
  }
  box.appendChild(row);
}

/* 시각물 카드가 사다리를 다시 그리게 하는 손잡이. 카드는 mount 밖에 있어서
   안쪽 `draw` 를 직접 못 부른다. */
let refresh = () => {};

export async function mount(root) {
  if (!guard(root)) return;
  const page = el("div", "bpage");
  const lenBox = el("div", "steps");
  const list = el("div", "steps");
  page.append(lenBox, list);
  root.appendChild(page);
  visualCard(lenBox);

  async function draw() {
    let data;
    try {
      data = await getStages(true);
    } catch (e) {
      list.innerHTML = "";
      list.appendChild(el("div", "srun-line err", String(e.message || e)));
      return;
    }
    const by = Object.fromEntries((data.stages || []).map((s) => [s.key, s]));
    list.innerHTML = "";

    let blocked = false;                 // 앞 단계의 결과가 아예 없으면 잠근다
    for (const st of STEPS) {
      const mine = st.keys.map((k) => by[k]).filter(Boolean);
      if (!mine.length) continue;

      // 여러 단계를 묶은 줄은 **제일 나쁜 상태**를 말한다. 하나가 안 됐는데
      // "됨" 이라고 쓰면 사람이 다음으로 넘어간 뒤에야 안다.
      const rank = {missing: 0, stale: 1, degraded: 2, skipped: 3, fresh: 4};
      const worst = mine.reduce((a, b) => (rank[a.state] <= rank[b.state] ? a : b));
      const [txt, tone] = STATE_TXT[worst.state] || ["?", "idle"];
      const cost = mine.reduce((a, s) => a + (s.cost_usd || 0), 0);
      const warns = mine.flatMap((s) => s.warnings || []);
      const done = worst.state === "fresh" || worst.state === "skipped"
                   || worst.state === "degraded";
      // ★ **잠그는 근거는 「낡음」이 아니라 「없음」이다.**
      //   앞 단계가 낡았다고 뒤를 잠그면, 프롬프트 한 줄만 고쳐도 이미 잘 나온
      //   원고를 못 내보낸다(2026-08-14: 대본 지침을 고쳤더니 19장 목차가 통째로
      //   낡음이 되고 마무리가 잠겼다). 낡음은 **다시 할지 사람이 정하는 것**이고,
      //   앞 단계의 결과가 아예 없을 때만 뒤가 성립하지 않는다.
      //
      // ★ **한 줄 안에서 서로를 기다리는 것은 잠글 이유가 아니다.** 3번 줄은
      //   몸통(b3)과 그림(b4) 두 단계인데, 그림은 몸통이 끝나기 전까지 늘 「막힘」
      //   이다 — 누르면 차례로 도니까 그게 맞다. 그것까지 세는 바람에 3번이 영영
      //   안 눌렸다. 그래서 **이 줄 밖의** 단계가 비었을 때만 잠근다.
      const own = new Set(st.keys);
      blocked = mine.some((s) =>
        (s.missing_deps || []).some((d) => !own.has(d)));

      const row = el("div", "step" + (blocked ? " locked" : "") + (done ? " done" : ""));
      const head = el("div", "step-hd");
      head.append(el("i", "step-n", String(st.n)),
                  el("span", "step-name", st.name),
                  el("span", `pill ${tone}`, txt));
      if (st.paid) head.appendChild(el("span", "step-paid", "돈 듦"));
      if (cost) head.appendChild(el("span", "step-cost", `$${cost.toFixed(2)}`));
      row.appendChild(head);
      row.appendChild(el("div", "step-why", st.why));

      for (const w of warns.slice(0, 3)) row.appendChild(el("div", "step-warn", w));

      const act = el("div", "step-act");
      const label = el("span", "step-run-label");
      const run = el("button", "btn" + (blocked ? "" : " primary"));
      run.type = "button";
      run.disabled = blocked;
      run.textContent = done ? "다시" : "실행";
      run.onclick = async () => {
        const ok = await runSteps(st.keys, {
          btn: run, label,
          names: Object.fromEntries(st.keys.map((k) => [k, by[k].label])),
          onLog: (lines) => lines.forEach((t) =>
            act.insertBefore(el("div", "srun-line", t), label)),
        });
        invalidateStages();
        if (ok) toast(`${st.n}. ${st.name} 끝`);
        draw();
      };
      act.append(run, label);

      if (st.go) {
        const go = el("button", "btn");
        go.type = "button";
        go.disabled = !done;
        go.textContent = st.goLabel;
        go.onclick = () => navigate(st.go);
        act.appendChild(go);
      }
      row.appendChild(act);
      list.appendChild(row);

    }

    const foot = el("div", "sfoot");
    foot.appendChild(el("div", "sfoot-note",
      `지금까지 쓴 값 $${(data.cost_usd || 0).toFixed(2)}`));
    list.appendChild(foot);
  }

  refresh = draw;
  await draw();
}
