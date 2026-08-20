/* 목차 — **h3 하나 = 슬라이드 한 판. 여기서 정한 장 수가 곧 발표 장 수다.**
 *
 * 고칠 수 있는 것은 제목과 말할 것이고, 뺄 수도 있다. 고친 것은
 * `outline.overrides.json` 에 이름표(`data_id`)를 키로 쌓인다 — b2·b3 을 다시
 * 돌려도 살아남는다.
 *
 * ★ 자매 앱에 있던 **「줄 예산」 칸과 「그림/표」 고르기가 없다.** 줄 예산은 b2 가
 *   실제 줄 수를 세어 정하므로 사람이 짐작할 것이 아니고(짐작을 근거로 내용을
 *   지우던 자리였다), 그림이냐 표냐는 b4 가 「몸통에 표가 실제로 있는가」로
 *   판정한다 — 의도가 아니라 사실을 본다. 대신 **지금 무엇이 붙어 있는지**를
 *   칩으로 보여 준다.
 *
 * ★ **목표 길이가 없다.** 그래서 「목표의 몇 %」·「말이 짧다」 같은 판정이 다
 *   빠졌다(까닭은 core/narration.py). 남은 것은 사실뿐이다 — 몇 자, 몇 초.
 *
 * ★ 배열이 아니라 **이름표를 키로 하는 dict** 로 보낸다. 배열이면 제목 하나를
 *   고쳐도 나머지 전부를 같이 보내야 하고, 그 사이에 장이 바뀌면 남의 값을 덮어쓴다.
 *
 * ★ 이름표는 **화면에 보이되 못 고친다.** 그림 파일이 여기 매달려 있어서, 고치는
 *   순간 이미 그려 둔 그림이 미아가 된다. 보여 주는 이유는 이미지 화면·이름바꾸기
 *   표와 눈으로 이어야 하기 때문이다.
 */
"use strict";

import { el, api, icon, toast, debounce } from "./util.js";
import { state, invalidateStages, guard } from "./store.js";
import { navigate } from "./shell.js";

export const meta = {
  title: "목차",
  subtitle: "h3 하나가 슬라이드 한 판입니다. 여기서 확정한 뒤에 비싼 단계가 돕니다",
};

const FLAG_TXT = {
  over: "한 화면을 넘침", longer: "줄이 많음", empty: "몸통 없음",
  bare: "표도 그림도 없음",
};

/* 공백을 뺀 글자 수. **core/narration.py 의 `count()` 와 같은 셈법이어야 한다** —
   화면에서 센 글자와 서버가 센 글자가 다르면 같은 원고가 두 길이로 보인다. */
const say_len = (s) => (s || "").replace(/\s+/g, "").length;

export async function mount(root) {
  if (!guard(root)) return;
  const page = el("div", "opage");
  root.appendChild(page);
  page.appendChild(el("div", "side-empty", "읽는 중…"));

  let doc;
  try {
    doc = await api(`/api/projects/${state.projectId}/outline`);
  } catch (e) {
    page.innerHTML = "";
    page.appendChild(el("div", "srun-line err", String(e.message || e)));
    return;
  }
  page.innerHTML = "";

  if (!doc.ready) {
    page.appendChild(el("div", "side-empty",
      "아직 목차가 없습니다. 현황판에서 2번 「장 나누기」를 누르세요."));
    return;
  }

  const patch = {slides: {}, dropped: []};
  const save = debounce(async () => {
    if (!Object.keys(patch.slides).length && !patch.dropped.length) return;
    try {
      await api(`/api/projects/${state.projectId}/overrides`,
                {method: "POST", body: {patch}});
      invalidateStages();
      hint.textContent = "고친 것을 저장했습니다 — 4번(마무리)을 다시 돌려야 원고에 들어갑니다";
      hint.className = "sfield-hint saved";
    } catch (e) {
      toast(String(e.message || e), "err");
    }
  }, 700);

  /* 자·분 환산율. **서버(core/narration.py)와 같은 값이어야 한다** — 다르면 같은
     대본이 화면과 원고에서 다른 길이로 보인다. 목표가 아니라 환산율이다. */
  const CPM = 330;

  const bar = el("div", "obar");
  const n = doc.slides.length;
  const withSvg = doc.slides.filter((s) => s.has_svg).length;
  const withTab = doc.slides.filter((s) => s.has_table && !s.has_svg).length;
  const bare = doc.slides.filter((s) => !(s.has_svg || s.has_table)).length;
  const bad = doc.slides.filter((s) => (s.flags || []).length).length;
  bar.append(el("span", "ostat", `${n}장`),
             el("span", "ostat", `묶음 ${doc.groups.length}개`),
             el("span", "ostat", `그림 ${withSvg} · 표 ${withTab}`),
             // ★ 이 앱의 규약이 「장마다 하나」라서, 빈 장 수가 가장 앞에 와야 한다.
             el("span", "ostat" + (bare ? " warn" : " ok"),
                bare ? `시각물 없는 장 ${bare}` : "시각물 다 있음"),
             el("span", "ostat" + (bad ? " warn" : ""), `어긋난 장 ${bad}`));

  /* ★ 대본 총량 = 영상 길이. 장마다 말을 고칠 때마다 여기 숫자가 따라 움직인다.
     **판정은 없다** — 목표가 없으니 「짧다」고 말할 근거가 없다. 사람이 영상을
     몇 편으로 끊을지 정할 때 쓰는 사실이다. */
  const clock = (c) => {
    const t = Math.round(c / CPM * 60);
    return `${Math.floor(t / 60)}분 ${String(t % 60).padStart(2, "0")}초`;
  };
  const totalStat = el("span", "ostat");
  bar.appendChild(totalStat);
  const retotal = () => {
    const got = doc.slides.reduce((a, s) => a + say_len(s.say), 0);
    const empty = doc.slides.filter((s) => !say_len(s.say)).length;
    totalStat.className = "ostat" + (empty ? " warn" : "");
    totalStat.textContent = `대본 ${got.toLocaleString()}자 → 약 ${clock(got)}`
      + (empty ? ` · 빈 장 ${empty}` : "");
  };
  const gotoDraft = el("button", "btn");
  gotoDraft.type = "button";
  gotoDraft.textContent = "원고 보기";
  gotoDraft.onclick = () => navigate("/draft");
  bar.appendChild(gotoDraft);
  page.appendChild(bar);

  const hint = el("div", "sfield-hint",
    "제목과 말할 것을 고칠 수 있습니다. 고치면 4번(마무리)을 다시 돌리세요 — "
    + "여기서 고친 말이 원고에 그대로 박힙니다. "
    + "분량 목표는 없습니다: 그 개념을 처음 듣는 사람이 알아들을 만큼이면 됩니다.");
  page.appendChild(hint);

  let curGroup = null;
  const byGroup = Object.fromEntries(doc.groups.map((g) => [String(g.num), g.title]));

  for (const s of doc.slides) {
    const g = String(s.group || "");
    if (g && g !== curGroup) {
      curGroup = g;
      page.appendChild(el("h2", "ogroup", `${g}. ${byGroup[g] || ""}`));
    }

    const card = el("div", "ocard" + ((s.flags || []).length ? " bad" : ""));

    const hd = el("div", "ocard-hd");
    hd.append(el("span", "oid", s.data_id), el("span", "ono", s.no || ""));
    if (s.lines) hd.appendChild(el("span", "ostat", `${s.lines}줄`));
    if (s.height) hd.appendChild(el("span", "ostat", `${s.height}px`));
    if (s.has_svg) hd.appendChild(el("span", "otag svg", "그림"));
    else if (s.has_table) hd.appendChild(el("span", "otag tab", "표"));
    // ★ 규약이 「장마다 하나」라서, 없는 것을 **없다고 말해 준다.** 있는 것만
    //   칩으로 보여 주면 빈 장은 그냥 칩이 없는 장으로 보이고, 백 장 중에서
    //   그것을 눈으로 세게 된다.
    else hd.appendChild(el("span", "otag bad", "시각물 없음"));
    if (s.kind) hd.appendChild(el("span", "ostat", s.kind));
    for (const f of s.flags || [])
      hd.appendChild(el("span", "otag bad", FLAG_TXT[f] || f));
    card.appendChild(hd);

    const put = (k, v) => {
      patch.slides[s.data_id] = {...(patch.slides[s.data_id] || {}), [k]: v};
      save();
    };

    const title = el("input", "otitle");
    title.value = s.title || "";
    title.placeholder = "화면에 그대로 뜨는 한 줄";
    title.oninput = () => put("title", title.value.trim());
    card.appendChild(title);

    // 말 — **이 글이 그대로 내레이션이 된다.** 글자 수를 옆에 붙여 둔다.
    const sayStat = el("span", "ostat");
    hd.appendChild(sayStat);
    const say = el("textarea", "osay");
    say.rows = 4;
    say.value = s.say || "";
    say.placeholder = "이 화면을 띄우고 할 말 — 이 글이 그대로 내레이션이 됩니다";
    const restat = () => {
      const c = say_len(say.value);
      // 비어 있는 것만 경고다. **짧은 것은 경고가 아니다** — 짧게 끝나는 개념이
      // 이 교재에 많고, 고르게 만들려고 물을 붓는 것이 더 나쁘다.
      sayStat.className = "ostat" + (c ? "" : " warn");
      sayStat.textContent = c ? `말 ${c}자 · ${Math.round(c / CPM * 60)}초`
                              : "말이 없음";
    };
    say.oninput = () => {
      s.say = say.value;
      restat();
      retotal();
      put("say", say.value.trim());
    };
    restat();
    card.appendChild(say);

    const foot = el("div", "ocard-ft");
    // ★ 「그림/표 고르기」와 「줄 예산」 칸이 여기 있었다. 뺐다 — 그림이냐 표냐는
    //   b4 가 **몸통에 표가 실제로 있는가**로 판정하고(의도가 아니라 사실), 줄
    //   예산은 b2 가 실제 줄 수를 세어 정한다. 사람이 짐작으로 적을 자리가 아니다.
    if (s.visual_note)
      foot.appendChild(el("span", "sfield-hint", `그릴 것: ${s.visual_note}`));
    if ((s.refs || []).length)
      foot.appendChild(el("span", "sfield-hint",
        `문항 ${s.n} · ${s.refs.slice(0, 3).join(" · ")}`
        + (s.refs.length > 3 ? " …" : "")));

    const drop = el("button", "sopt drop");
    drop.type = "button";
    drop.textContent = "이 장 빼기";
    drop.onclick = () => {
      if (!patch.dropped.includes(s.data_id)) patch.dropped.push(s.data_id);
      card.classList.add("dropped");
      save();
    };
    foot.appendChild(drop);
    card.appendChild(foot);

    page.appendChild(card);
  }
  retotal();

  if (doc.dropped?.length) {
    const box = el("div", "card");
    box.appendChild(el("div", "card-title", "담지 못하고 버린 것"));
    const b = el("div", "card-body");
    b.appendChild(el("div", "sfield-hint",
      "사람이 뺀 장입니다. 되살리려면 outline.overrides.json 의 dropped 에서 지우세요."));
    doc.dropped.forEach((t) => b.appendChild(el("div", "rule-row", t)));
    box.appendChild(b);
    page.appendChild(box);
  }
}
