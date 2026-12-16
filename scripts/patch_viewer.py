"""Reapply the supplemental UI to the prebuilt tracker. No JS build tools needed.

Run after restoring the original viewer. Stop before writing anything if a new
bundle changes one of the expected call sites. All new UI lives in x-coverage.js.
"""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMPORT = 'import {renderCoverage,metricsNote,renderPostSource} from "./x-coverage.js";\n'
STATUS = (
    'O.jsxs("div",{className:"status-line",children:[O.jsxs("span",{children:['
    'O.jsx("b",{children:Zr(e.counts.total)}),"개 게시물 · ",O.jsx("b",{children:Zr(e.counts.analyzed)}),'
    '" / ",Zr(e.counts.analysis_eligible),"개 AI 분석"]}),O.jsxs("span",{children:["업데이트 ",'
    'qf(e.last_success||e.imported_at)," KST · ",e.mode==="local"?"로컬 전문 조회":"원문·통계·AI 분석 조회"]})]})'
)
CHANGES = [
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
