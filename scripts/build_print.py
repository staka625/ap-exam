"""予想模試を印刷用の HTML / PDF にする。

mock/第N回_問*.md から、回ごとに「問題冊子」と「解答・解説」を分けて print/ に出力する。
Markdown と Mermaid はブラウザ側（marked, mermaid の CDN）で描画し、PDF は Edge のヘッドレス印刷で作る。
使い方: python -I scripts/build_print.py [A4|B5]   （既定は A4。B5 は print/B5/ に出力。PDF 作成時はネット接続が必要）
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOCK, OUT = ROOT / "mock", ROOT / "print"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

CSS = """
body { font-family: "Yu Mincho","YuMincho","Hiragino Mincho ProN",serif; font-size: 10.5pt; line-height: 1.6; color:#000; }
h1 { font-size: 16pt; text-align:center; margin: 0 0 6mm; }
h2 { font-size: 12.5pt; break-before: page; border-bottom: 1.5px solid #000; padding-bottom: 2px; }
h2.first { break-before: avoid; }
h3 { font-size: 11pt; margin: 5mm 0 2mm; }
table { border-collapse: collapse; margin: 2mm 0; break-inside: avoid; }
th, td { border: 1px solid #000; padding: 2px 6px; vertical-align: top; }
th { background: #eee; }
pre { border: 1px solid #888; padding: 2mm 3mm; white-space: pre-wrap; font-size: 9.5pt; break-inside: avoid;
      font-family: "BIZ UDGothic","MS Gothic",monospace; }
code { font-family: "BIZ UDGothic","MS Gothic",monospace; }
blockquote { border-left: 3px solid #888; margin: 2mm 0; padding-left: 3mm; color:#333; }
td:first-child, th:first-child { white-space: nowrap; }
.mermaid { font-family: "BIZ UDPGothic","Meiryo",sans-serif; text-align:center; margin: 3mm 0; break-inside: avoid; }
.mermaid svg { max-height: 120mm; height: auto; }  /* 幅は mermaid が付ける max-width に任せる */
.cover { border: 2px solid #000; padding: 6mm; margin-bottom: 4mm; }
.cover li { margin: 1mm 0; }
.blank { display:inline-block; min-width: 2.2em; border: 1px solid #000; text-align:center; line-height: 1.2; margin: 0 2px; }
hr { display:none; }
h2, h3, p:has(+ table), p:has(+ pre), p:has(+ div.mermaid) { break-after: avoid; }
"""

PAGE = """<!doctype html><html lang="ja"><head><meta charset="utf-8"><title>{title}</title>
<style>{css}</style></head><body><div id="doc"></div>
<script type="module">
import {{ marked }} from "https://cdn.jsdelivr.net/npm/marked@15/lib/marked.esm.js";
import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs";
const src = {src};
const doc = document.getElementById("doc");
doc.innerHTML = marked.parse(src, {{ breaks: true }});
doc.querySelector("h2")?.classList.add("first");
for (const c of doc.querySelectorAll("code.language-mermaid")) {{
  const d = document.createElement("div"); d.className = "mermaid"; d.textContent = c.textContent;
  c.parentElement.replaceWith(d);
}}
mermaid.initialize({{ startOnLoad: false, theme: "neutral", fontFamily: "BIZ UDPGothic, Meiryo, sans-serif", flowchart: {{ htmlLabels: true }} }});
await mermaid.run();
document.title = "READY";
</script></body></html>"""

COVER = """# 2026年度 応用情報技術者試験（科目B）予想模試 第{n}回 問題冊子

<div class="cover">

- 試験時間 150分
- 問1は必須。問2〜問7から4問を選択して解答する（1問20点，計100点）。
- 字数制限のある設問は，句読点も1字として数える。
- 解答例・配点・解説は，別冊「解答・解説」にある。

</div>

"""

# 用紙ごとの設定。B5 は JIS B5（182×257mm）
PAPER = {
    "A4": "@page { size: A4; margin: 15mm 14mm; }",
    "B5": "@page { size: 182mm 257mm; margin: 12mm 11mm; } body { font-size: 9.5pt; } pre { font-size: 8.5pt; }",
}

DETAILS = re.compile(r"<details>\s*<summary>.*?</summary>(.*?)</details>", re.S)
QHEAD = re.compile(r"^## (問\d+)", re.M)


def body(md: str) -> str:
    """先頭の見出しと注記（最初の --- まで）を除いた本文。"""
    return md.split("\n---\n", 1)[1]


def split_round(n: int) -> tuple[str, str]:
    files = sorted(MOCK.glob(f"第{n}回_問*.md"))
    assert len(files) == 2, files
    text = "\n".join(body(f.read_text(encoding="utf-8")) for f in files)
    # 問ごとに解答部分を取り出す
    questions, answers = [], []
    parts = QHEAD.split(text)
    for name, chunk in zip(parts[1::2], parts[2::2]):
        found = DETAILS.findall(chunk)
        assert len(found) == 1, (n, name)
        questions.append(f"## {name}" + DETAILS.sub("", chunk))
        answers.append(f"## {name} 解答・解説\n" + found[0])
    assert len(questions) == 7, (n, len(questions))
    q = COVER.format(n=n) + "\n".join(questions)
    a = f"# 予想模試 第{n}回 解答・解説\n" + "\n".join(answers)
    # 末尾の補足（"> ..."）や区切り線は印刷では不要
    q = re.sub(r"^> 第\d+回.*$", "", q, flags=re.M)
    return q, a


BLANK_TEXT = re.compile(r"(?<=[^\x00-\x7F]) ([a-z]|[ア-ン]) (?=[^\x00-\x7F])")
BLANK_CELL = re.compile(r"(?<=[^\n] \| )([a-z]|[ア-ン])(?= \|)")  # 行頭の列（トレース表の変数名など）は除く


def box_blanks(md: str) -> str:
    """本文中の空欄（前後を空白で囲んだ a, ア など）を枠で囲む。コードブロックは対象外。"""
    parts = md.split("```")
    for i in range(0, len(parts), 2):
        t = BLANK_TEXT.sub(r'<span class="blank">\1</span>', parts[i])
        parts[i] = BLANK_CELL.sub(r'<span class="blank">\1</span>', t)
    return "```".join(parts)


def write_html(path: Path, title: str, md: str, paper: str) -> None:
    md = box_blanks(md)
    src = json.dumps(md, ensure_ascii=False).replace("</", "<\\/")
    path.write_text(PAGE.format(title=title, css=CSS + PAPER[paper], src=src), encoding="utf-8")


def to_pdf(html: Path) -> None:
    pdf = html.with_suffix(".pdf")
    pdf.unlink(missing_ok=True)
    subprocess.run([str(EDGE), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    "--virtual-time-budget=20000", f"--print-to-pdf={pdf}", html.as_uri()],
                   check=True, capture_output=True, timeout=120)
    # Edge は起動済みのプロセスに処理を渡して先に戻ることがあるので，書き終わるまで待つ
    for _ in range(120):
        if pdf.exists() and pdf.stat().st_size > 10_000:
            size = pdf.stat().st_size
            time.sleep(1)
            if pdf.stat().st_size == size:
                return
        time.sleep(1)
    raise RuntimeError(f"PDFを作れなかった: {pdf}")


def main() -> None:
    paper = sys.argv[1].upper() if len(sys.argv) > 1 else "A4"
    if paper not in PAPER:
        sys.exit(f"用紙は {', '.join(PAPER)} のどれか: {paper}")
    out = OUT if paper == "A4" else OUT / paper
    out.mkdir(parents=True, exist_ok=True)
    rounds = sorted({int(m.group(1)) for f in MOCK.glob("第*回_問*.md")
                     if (m := re.match(r"第(\d+)回", f.name))})
    for n in rounds:
        q, a = split_round(n)
        for kind, md in (("問題", q), ("解答", a)):
            html = out / f"第{n}回_{kind}.html"
            write_html(html, html.stem, md, paper)
            if EDGE.exists():
                to_pdf(html)
            print(html.name)


if __name__ == "__main__":
    main()
