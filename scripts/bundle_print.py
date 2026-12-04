"""過去問（直近N年分の原本PDF）と予想模試（全回）を，印刷用の1つのPDFにまとめる。

- 過去問：data/pdf の問題冊子（原本）から，問1と選んだ科目の問だけを抜き出す。
  解答例・採点講評は原本を丸ごと付ける（各数ページ）。問の範囲は build_subjects.py の判定を使う
  （OCR結果は kakomon/.ocr_cache を再利用する）。
- 予想模試：print/ の A4 版（scripts/build_print.py で作成）を，回ごとに問題冊子→解答・解説の順に並べる。
- 全ページを A4 にそろえ（B5 は拡大），白紙のページは除く。しおり付き。
使い方: python -I scripts/bundle_print.py [年数（既定3）]
"""
import re
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).parent))
from build_subjects import ERA_C, question_pages  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PDF, PRINT, CACHE = ROOT / "data" / "pdf", ROOT / "print", ROOT / "kakomon" / ".ocr_cache"
A4 = pymupdf.paper_rect("a4")
SEASON = {"h": "春期", "a": "秋期", "o": "10月", "tokubetsu": "特別"}
# 残す科目（問1セキュリティは必須）。経営戦略・情報システム開発・サービスマネジメント・システム監査は除く
KEEP = {"01_security", "02_programming", "03_database", "04_architecture", "05_network", "06_embedded", "07_pm"}
NAME = {"01_security": "情報セキュリティ", "02_programming": "プログラミング", "03_database": "データベース",
        "04_architecture": "システムアーキテクチャ", "05_network": "ネットワーク",
        "06_embedded": "組込みシステム開発", "07_pm": "プロジェクトマネジメント"}


def is_blank(page: pymupdf.Page) -> bool:
    """ページ番号程度しか印字がないページ。"""
    pix = page.get_pixmap(dpi=12, colorspace=pymupdf.csGRAY)
    return sum(b < 200 for b in pix.samples) < 15


def add(out: pymupdf.Document, doc: pymupdf.Document, pages, toc: list, level: int, title: str) -> int:
    """doc の pages を A4 に合わせて追加する（白紙は除く）。追加したページ数を返す。"""
    first, n = out.page_count + 1, 0
    for i in pages:
        if is_blank(doc[i]):
            continue
        page = out.new_page(width=A4.width, height=A4.height)
        page.show_pdf_page(A4, doc, i, keep_proportion=True)
        n += 1
    if n:
        toc.append([level, title, first])
    return n


def main() -> None:
    years = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    exams = sorted({m.group(1) for f in PDF.glob("*_ap_pm_qs.pdf")
                    if (m := re.match(r"(\d{4}[hr]\d{2}(?:[aho]|tokubetsu))_", f.name))},
                   key=lambda e: (e[:4], {"h": 0, "tokubetsu": 1}.get(e[7:], 2)))
    last = max(int(e[:4]) for e in exams)
    exams = [e for e in exams if int(e[:4]) > last - years]
    assert all(int(e[:4]) >= 2014 for e in exams), "問番号の対応は2014春以降（ERA_C）だけを想定"
    mocks = sorted(int(m.group(1)) for f in PRINT.glob("第*回_問題.pdf") if (m := re.match(r"第(\d+)回", f.name)))
    assert exams and mocks, (exams, mocks)
    keep_q = sorted(q for q, s in ERA_C.items() if s in KEEP)

    out, toc = pymupdf.open(), []
    toc.append([1, f"過去問（{exams[0][:4]}〜{exams[-1][:4]}年度）", 1])
    for e in exams:
        toc.append([2, f"{e[:4]}年度 {SEASON[e[7:]]}", out.page_count + 1])
        with pymupdf.open(PDF / f"{e}_ap_pm_qs.pdf") as qs:
            qpages = question_pages(qs, CACHE / e)
            assert sorted(qpages) == list(range(1, 12)), (e, sorted(qpages))
            for q in keep_q:
                add(out, qs, qpages[q], toc, 3, f"問{q} {NAME[ERA_C[q]]}")
        for part, name in (("ans", "解答例"), ("cmnt", "採点講評")):
            with pymupdf.open(PDF / f"{e}_ap_pm_{part}.pdf") as doc:
                add(out, doc, range(doc.page_count), toc, 3, name)
    past = out.page_count
    toc.append([1, f"予想模試（第{mocks[0]}〜{mocks[-1]}回）", out.page_count + 1])
    for n in mocks:
        toc.append([2, f"第{n}回", out.page_count + 1])
        for kind, name in (("問題", "問題冊子"), ("解答", "解答・解説")):
            with pymupdf.open(PRINT / f"第{n}回_{kind}.pdf") as doc:
                add(out, doc, range(doc.page_count), toc, 3, name)
    out.set_toc(toc)
    assert all(p.rect == A4 for p in out), "A4 でないページがある"

    for old in PRINT.glob("応用情報_科目B_*.pdf"):
        old.unlink()
    dest = PRINT / f"応用情報_科目B_過去問{years}年分と予想模試{len(mocks)}回.pdf"
    out.save(dest, garbage=3, deflate=True)
    print(dest.name, out.page_count, "pages (過去問", past, "/ 模試", out.page_count - past, ")",
          round(dest.stat().st_size / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
