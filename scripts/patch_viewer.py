"""Reapply the supplemental UI to the prebuilt tracker. No JS build tools needed.

Run after restoring the original viewer. Stop before writing anything if a new
bundle changes one of the expected call sites. New UI lives in the x-coverage and x-polls modules.
"""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMPORT = ('import {renderCoverage,metricsNote,renderPostSource,renderStatusFilter,analysisStatus,'
          'analysisNotice,postHeadline,hasSharedLink} from "./x-coverage.js?v=2";'
          'import {weeklyPoints,renderPollSummary,renderPollSources,pollView,renderPollToggle} from "./x-polls.js?v=2";\n')
STATUS = (
    'O.jsxs("div",{className:"status-line",children:[O.jsxs("span",{children:['
    'O.jsx("b",{children:Zr(e.counts.total)}),"개 게시물 · ",O.jsx("b",{children:Zr(e.counts.analyzed)}),'
    '" / ",Zr(e.counts.analysis_eligible),"개 AI 분석"]}),O.jsxs("span",{children:["업데이트 ",'
    'qf(e.last_success||e.imported_at)," KST · ",e.mode==="local"?"로컬 전문 조회":"원문·통계·AI 분석 조회"]})]})'
)
CHANGES = [
    ('const[a,o]=ae.useState("전체"),[u,s]=ae.useState(!1);ae.useEffect(()=>{const h=matchMedia',
     'const[a,o]=ae.useState("전체"),[u,s]=ae.useState(!1),[focusPoll,setFocusPoll]=ae.useState(!1);ae.useEffect(()=>{const h=matchMedia', 1),
    ('h.setOption({animation:!1,grid:{top:u?64',
     'h.setOption(pollView({animation:!1,grid:{top:u?64', 1),
    ('handleSize:8}]}),h.on("click",C=>{C.data?.period',
     'handleSize:8}]},t,focusPoll)),h.on("click",C=>{C.data?.period', 1),
    ('[e,t,r,n,a,u]),O.jsxs(O.Fragment',
     '[e,t,r,n,a,u,focusPoll]),O.jsxs(O.Fragment', 1),
    ('O.jsx(K9,{posts:e.posts,polls:e.polls,interval:u,onPick:T})',
     'O.jsx(K9,{posts:e.posts,polls:e.polls,interval:u,onPick:T},u)', 1),
    ('회 · 긍정률 축 30~70%', '회 · 주간 긍정률', 1),
    # Keep the time series, source disclosure and post navigation on the same week.
    ('data:t.filter(w=>w.agency===C).map(w=>({value:[(w.week_start||w.end_date)+"T12:00:00+09:00",w.approval],survey:w,symbol:w.approval_provenance==="provided_reconstructed"?"emptyCircle":"circle"}))',
     'data:weeklyPoints(t,C)', 1),
    ('C.data.survey.published_at?Or(C.data.survey.published_at):"미확인"',
     'C.data.survey.published_at?C.data.survey.published_at.slice(0,10):"미확인"', 1),
    ('C.data?.survey&&n(C.data.survey.week_start||C.data.survey.end_date)',
     'C.data?.survey&&n(C.data.survey.week_start||C.data.survey.end_date,"week")', 1),
    ('const T=ae.useCallback(D=>{const[E,L]=j9(D,u);d(N=>({...N,from:E,to:L})),o("게시물")}',
     'const T=ae.useCallback((D,unit=u)=>{const[E,L]=j9(D,unit);d(N=>({...N,from:E,to:L})),o("게시물")}', 1),
    ('O.jsx("div",{ref:c,className:"chart",role:"img","aria-label":"목적별 게시물 수와 게시량 이동평균 추세선, 조사주 기준 주간 긍정률. 긍정률 축은 30~70%."})]})}function Q9',
     'renderPollSummary(O,t,a),renderPollToggle(O,focusPoll,setFocusPoll),O.jsx("div",{ref:c,className:"chart",role:"img","aria-label":"목적별 게시물 수와 게시량 이동평균 추세선, 조사주 기준 주간 긍정률. 조사기관별 주간 변화를 표시합니다."}),renderPollSources(O,t,a)]})}function Q9', 1),
    ('지지율은 제공하신 주간 XLSX의 수치입니다. 원자료에서 추정·역산으로 표시한 항목은 해당 상태를 보존하며 실제 발표일로 간주하지 않습니다.',
     '지지율은 기존 주간 자료와 한국갤럽·아시아경제 발표를 대조한 조사주별 긍정률입니다. 기존 추정 기간과 역산 수치는 구분해 표시합니다.', 1),
    ('조사주 기준 원자료 수치. 추정 기간·역산 표시를 보존합니다.',
     '조사주 기준 · 점을 누르면 그 주의 게시물을 볼 수 있습니다.', 1),
    ('["최신 주간 지지율",w[0]?w[0].approval+"%":"—"',
     '[w[0]?w[0].agency+" 주간 지지율":"주간 지지율",w[0]?w[0].approval+"%":"—"', 1),
    ('r.mode==="public"&&O.jsx("p",{className:"note",children:"원문에서 추출한 근거 문장은 로컬 화면에서 확인할 수 있습니다."})',
     'e.analysis.model==="Codex"&&O.jsx("p",{className:"note",children:"Codex가 이 게시물의 본문을 직접 읽고 평가했습니다. 인용 구절은 수집한 본문과 대조했습니다."})', 1),
    ('AI는 문맥에 따라 다섯 언어 특성을 각각 1~5점으로 평가합니다. 1점은 해당 특성이 거의 없음을 뜻하며 총점은 만들지 않습니다. 실제 본문 구절을 근거로 선택하고 코드로 검증합니다. 모델·분석일시·프롬프트 버전을 보존합니다.',
     '신규 게시물은 외부 AI 분석 API를 호출하지 않고 Codex가 본문을 직접 읽어 평가합니다. '
     '비판 수위, 감정 표현, 정책 구체성, 칭찬·격려, 친근한 말투를 각각 1~5점으로 평가합니다. '
     '1점은 해당 특성이 거의 없다는 뜻입니다. 글에 나타난 표현을 기준으로 하며 작성자의 실제 감정이나 정책 실적을 측정하지 않습니다. '
     '기존 분석은 당시의 모델과 분석 시각을 유지합니다.', 1),
    ('분석 근거 인용은 로컬 화면에서 제공합니다.', '직접 분석한 게시물의 상세 화면에서 항목별 이유와 원문 인용을 확인할 수 있습니다.', 1),
    ('누적 AI 추정 비용 $', '기존 API 분석 누적 추정 비용 $', 1),
    ('OpenAI Structured Outputs', '기존 API 분석 문서', 1),
    (STATUS, "renderCoverage(O,e)", 1),
    ('repost:"리트윗"}', 'repost:"리트윗",unknown:"유형 미확인"}', 1),
    ('원글·인용·답글·리트윗 구성', '원글·인용·답글·리트윗·유형 미확인 구성', 1),
    ('placeholder:r.mode==="local"?"게시물 전문 또는 AI 해석 검색":"AI 해석 검색"',
     'placeholder:"게시물 원문 또는 AI 해석 검색"', 1),
    ('["최근 ",a.length||5,"개 글 · 감정 표현 평균"]', '["최근 분석 ",a.length,"건 · 감정 표현 평균"]', 1),
    ('["최근 ",a.length||5,"개 직접 작성 글의 감정 표현 평균"]', '["최근 분석 ",a.length,"건의 감정 표현 평균"]', 1),
    ('데이터 · X 공식 API / 한국갤럽 / 리얼미터', '데이터 · X 공식 API와 공개 게시물 / 한국갤럽 / 리얼미터', 1),
    ('children:"X 원문 보기 ↗"}),e.text_review_needed',
     'children:"X 원문 보기 ↗"}),renderPostSource(O,e),e.text_review_needed', 1),
    ('게시물 ID와 수정 이력을 통합합니다.',
     '기존 X API 자료와 공개 게시물을 게시물 ID와 확인된 수정 이력으로 통합합니다. '
     '공식 임베드와 공개 복사본을 이용한 보완 수집은 전체 글을 포괄하지 않습니다. '
     'FxTwitter 반응 수는 표시된 시각의 관측값입니다.', 1),
    ('["수집 시각 ",qf(e.metrics_at)," KST · 제공되지 않은 지표는 —로 표시"]', 'metricsNote(e)', 1),
    ('u.metrics[t]', 'u.metrics?.[t]', 1),
    ('Zr(e.metrics[a])', 'Zr(e.metrics?.[a])', 2),
    ('H.metrics.views!=null', 'H.metrics?.views!=null', 2),
    # The archive status is independent of original / reply / quote.
    ('(!t.article||r.links.length>0)',
     '(!t.status||analysisStatus(r)===t.status)&&(!t.article||hasSharedLink(r))', 1),
    ('O.jsx("select",{"aria-label":"AI 지수"',
     'renderStatusFilter(O,e.status,n),O.jsx("select",{"aria-label":"AI 지수"', 1),
    ('e.text?e.text.slice(0,240)+(e.text.length>240?"…":""):"원문은 X에서 확인할 수 있습니다."',
     'postHeadline(e)||(e.text?e.text.slice(0,240)+(e.text.length>240?"…":""):"원문은 X에서 확인할 수 있습니다.")', 1),
    ('className:"pending",children:e.kind==="repost"?"언어 평가 대상 제외":"AI 분석 대기"',
     'className:analysisStatus(e)==="pending"?"pending":"x-excluded-tag",children:analysisNotice(e)', 1),
    ('O.jsx(MN,{p:e})', '(e.analysis||analysisStatus(e)==="pending")&&O.jsx(MN,{p:e})', 1),
    ('children:"이 게시물의 본문을 아직 수집하지 못했습니다. X 원문 링크에서 확인해주세요."',
     'children:postHeadline(e)||"이 게시물의 본문을 아직 수집하지 못했습니다. X 원문 링크에서 확인해주세요."', 1),
    ('e.kind==="repost"?"리트윗에는 대통령 본인의 언어 점수를 부여하지 않습니다.":"AI 분석이 아직 실행되지 않았습니다."',
     'analysisNotice(e,true)', 1),
    ('const p=(h.text?.split(', 'const p=postHeadline(h)||(h.text?.split(', 1),
    ('제목은 원문 첫 줄입니다.', '본문이 있는 글은 첫 줄을, 링크·첨부 전용 글은 공유 형식을 표시합니다.', 1),
    ('note:"리트윗에는 대통령 본인의 언어 점수를 부여하지 않습니다."',
     'note:"리트윗과 별도 발언 없이 링크·영상·첨부만 공유한 글은 언어 분석에서 제외합니다."', 1),
    ('리트윗·미분석은 공지·기타에 포함합니다.',
     '리트윗과 분석 제외·대기 게시물은 공지·기타에 포함합니다.', 1),
    ('리트윗은 게시량에 포함하고 언어 평가에서 제외합니다.',
     '짧은 글도 작성자와 본문이 확인되면 언어 분석에 포함합니다. 리트윗과 링크·영상·첨부 전용 글은 게시량에 포함하고 언어 평가에서 제외합니다.', 1),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify only")
    args = parser.parse_args()
    bundle, = (ROOT / "assets").glob("index-*.js")
    source = bundle.read_bytes().decode("utf-8")
    if args.check and not source.startswith(IMPORT.rstrip()):
        raise SystemExit("Viewer is missing the coverage module import")
    if source.startswith('import {renderCoverage,'):
        source = source.split("\n", 1)[1]
    for old, new, expected in CHANGES:
        if source.count(new) == expected:
            continue
        if args.check or source.count(old) != expected or new in source:
            raise SystemExit(f"Unexpected viewer call site: {old[:60]}")
        source = source.replace(old, new)
    if not args.check:
        bundle.write_bytes((IMPORT + source).encode("utf-8"))
    print(f"Verified {len(CHANGES)} viewer changes in {bundle.name}")


if __name__ == "__main__":
    main()
