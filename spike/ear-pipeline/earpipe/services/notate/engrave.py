"""五線譜のエングレービング: MusicXML → SVG/PDF（ADR-004: Verovio採択）。

パイプライン: MusicXML → verovio.toolkit（ページ毎SVG）
             → cairosvg（ページ毎PDF）→ pypdf（結合）。
完全ローカル処理（外部送信なし）。Verovio/cairosvg は LGPL-3.0（NF-029台帳登録済み）。
"""

import io
import re
import sys
from pathlib import Path

# デフォルトのレンダリングオプション。A4縦・余白は控えめ（一次画面=五線のデフォルト表示に準拠）
_VEROVIO_OPTIONS = {
    "pageWidth": 2100,
    "pageHeight": 2970,
    "scale": 40,
    "adjustPageHeight": False,
    "footer": "none",
    "header": "auto",
}


# VerovioのMusicXMLインポータは、コードネーム(harmony)のMusicXML上の
# staff=1指定を無視し、同時刻の音符がある譜表(大譜表の下段=staff 2)へ
# 付け替えることがある(#151実曲検証: 80個中22個がstaff=2化→上下混在表示)。
# MEIを経由して harm を staff=1 へ強制し、五線上部に揃える。
_HARM_STAFF = re.compile(r'(<harm\b[^>]*?)staff="\d+"')


def force_harm_staff1_mei(mei: str) -> str:
    """MEIの harm 要素を全て staff=1 に付け替える(五線上部への固定)。"""
    return _HARM_STAFF.sub(r'\1staff="1"', mei)


# 隣接するコードネームが水平に密着して判読不能になることがある(Verovioは
# harm同士の水平衝突を回避しない)。同一段(同y)のharmを左から走査し、直前の
# ラベルと重なる場合は1段上へ退避させる(商業譜の2段書き慣行に相当)。
_HARM_TEXT_RE = re.compile(
    r'(<g[^>]*class="harm"[^>]*>.*?<tspan[^>]*font-size="(\d+)px" '
    r'x="(\d+)" y="(\d+)">([^<]*)</tspan>.*?</g>)',
    re.S,
)
_HARM_CHAR_W = 0.62      # 半角1文字の概算幅(フォントサイズ比)
_HARM_PAD_PX = 60        # 隣接ラベル間の最小余白(SVG座標系)


def stagger_harm_svg(svg: str) -> str:
    """同一段で水平に衝突するコードネームを1段上へ退避させる。"""
    entries = list(_HARM_TEXT_RE.finditer(svg))
    if len(entries) < 2:
        return svg
    # 段(y)ごとに左から詰めていき、重なったら上の段(tier)へ逃がす
    tiers: dict[tuple[int, int], float] = {}  # (baseline_y, tier) -> 右端x
    replacements: list[tuple[str, str]] = []
    for m in sorted(entries, key=lambda m: (int(m.group(4)), int(m.group(3)))):
        block, font_px, x, y, text = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4)), m.group(5)
        width = len(text) * _HARM_CHAR_W * font_px
        tier = 0
        while tiers.get((y, tier), float("-inf")) + _HARM_PAD_PX > x:
            tier += 1
        tiers[(y, tier)] = x + width
        if tier == 0:
            continue
        new_y = y - int(tier * font_px * 1.15)
        replacements.append((block, block.replace(f'y="{y}"', f'y="{new_y}"')))
    for old, new in replacements:
        svg = svg.replace(old, new, 1)
    return svg


def render_svg_pages(musicxml_path: str | Path) -> list[str]:
    """MusicXMLをページ毎のSVG文字列に描画する。"""
    import verovio

    tk = verovio.toolkit()
    tk.setOptions(_VEROVIO_OPTIONS)
    data = Path(musicxml_path).read_text(encoding="utf-8")
    if not tk.loadData(data):
        raise RuntimeError(f"Verovioが読み込めないMusicXML: {musicxml_path}")
    if "<harmony" in data:
        mei = tk.getMEI()
        fixed = force_harm_staff1_mei(mei)
        if fixed != mei and not tk.loadData(fixed):
            raise RuntimeError(f"harm staff補正後のMEIをVerovioが読めません: {musicxml_path}")
    pages = tk.getPageCount()
    if pages < 1:
        raise RuntimeError(f"描画ページが0（空のスコア?）: {musicxml_path}")
    return [tk.renderToSVG(i) for i in range(1, pages + 1)]


def svg_note_count(svg: str) -> int:
    """SVG内の音符要素の数。テスト・健全性検査用の代理指標。

    Issue #49(P2): 旧実装の前方一致 `class="note` は `class="notehead"` も
    拾って2倍計数していた。単語境界つきで note 要素のみ数える。
    """
    return len(re.findall(r'class="note[\s"]', svg))


# cairosvg はSMuFL音楽フォント(Leipzig)を解決できず、テンポ記号の♩が
# 豆腐(□)化する(Issue #49 P1)。MusicXMLデータには<metronome>を残しつつ、
# 描画直前のSVGだけASCIIの "BPM <n>" 表記へフォールバックする。
_MUSIC_FONT_TSPAN = re.compile(
    r'<tspan[^>]*font-family="(?:Leipzig|VerovioText)[^"]*"[^>]*>[^<]*</tspan>'
)
_TEMPO_EQ_TEXT = re.compile(r'(<tspan[^>]*>)\s*=\s*(</?tspan)')


def plain_tempo_svg(svg: str) -> str:
    """テンポ表記のSMuFLグリフを除去し 'BPM <数値>' のASCII表記に変換する。"""

    def _fix_tempo_block(m: re.Match[str]) -> str:
        block = m.group(0)
        block = _MUSIC_FONT_TSPAN.sub("", block)
        block = re.sub(r">(\s*=\s*)<", ">BPM <", block)
        # MEI経由の再読込(#151 harm staff補正)後は「= 126.0」が1つのtspanに
        # まとまるため、数値直前の "=" もBPM表記へ置換する
        block = re.sub(r">\s*=\s*(\d)", r">BPM \1", block)
        return block

    return re.sub(
        r'<g[^>]*class="tempo"[^>]*>.*?</g>', _fix_tempo_block, svg, flags=re.S
    )


# cairosvgはコードネーム(harm)内のSMuFL臨時記号グリフも解決できず豆腐化する
# (#151実曲検証で発見)。VerovioはharmのシャープをU+EA66、フラットをU+EA64、
# ナチュラルをU+EA65(figbass系)で出すため、ASCII表記(# / b)へ置換する。
_HARM_ACCIDENTALS = {"": "#", "": "b", "": ""}


def plain_harm_svg(svg: str) -> str:
    """コードネーム(harm)の臨時記号SMuFLグリフをASCII表記へ変換する。"""

    def _fix_harm_block(m: re.Match[str]) -> str:
        block = m.group(0)
        for glyph, ascii_repr in _HARM_ACCIDENTALS.items():
            block = block.replace(glyph, ascii_repr)
        return block

    return re.sub(
        r'<g[^>]*class="harm"[^>]*>.*?</g>', _fix_harm_block, svg, flags=re.S
    )


# cairosvgはフォント未指定のテキストをCJKグリフを持たないデフォルトフォントで
# 描画し、日本語タイトルが豆腐(□)化する。ヘッダー(pgHead=曲名等)のテキストに
# CJK対応フォントスタックを明示注入して防ぐ(macOS=Hiragino / Linux=Noto)。
# cairosvgは候補リストのフォールバックをせず先頭の実在フォントで全グリフを描画するため、
# Hiragino Sans先頭だと日本語は出るが韓国語(Hangul)が豆腐化する。JP/KR/CN/ラテンを網羅する
# Arial Unicode MS(macOS標準・pan-Unicode)を先頭に置く。
# Linux CIにはfonts-noto-cjkを導入し、Cairoが実在するNotoを最初に選ぶ。
# macOS/Windowsの従来順序は維持する。
_CJK_FONT_STACK = "Arial Unicode MS, Hiragino Sans, Hiragino Kaku Gothic ProN, Noto Sans CJK JP, sans-serif"


def _cjk_font_stack() -> str:
    if sys.platform.startswith("linux"):
        # CairoSVG only passes the first family to Cairo's toy font API.
        # Noto Sans CJK JP covers both Japanese and Hangul.
        return "Noto Sans CJK JP, " + _CJK_FONT_STACK.replace("Noto Sans CJK JP, ", "")
    return _CJK_FONT_STACK


def cjk_safe_header_svg(svg: str) -> str:
    """譜面ヘッダー(タイトル等)のテキストにCJK対応フォントを明示する。"""

    def _fix_head_block(m: re.Match[str]) -> str:
        return m.group(0).replace("<text ", f'<text font-family="{_cjk_font_stack()}" ')

    return re.sub(
        r'<g[^>]*class="pgHead[^"]*"[^>]*>.*?</g>',
        _fix_head_block,
        svg,
        flags=re.S,
    )


def write_pdf(musicxml_path: str | Path, out_pdf: str | Path) -> dict:
    """MusicXML → 複数ページPDF。生成結果のメタ情報を返す。"""
    import cairosvg
    from pypdf import PdfWriter

    svgs = [
        cjk_safe_header_svg(stagger_harm_svg(plain_harm_svg(plain_tempo_svg(s))))
        for s in render_svg_pages(musicxml_path)
    ]
    writer = PdfWriter()
    for svg in svgs:
        page_pdf = cairosvg.svg2pdf(bytestring=svg.encode("utf-8"))
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(page_pdf))
        for page in reader.pages:
            writer.add_page(page)
    out_pdf = Path(out_pdf)
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with out_pdf.open("wb") as f:
        writer.write(f)
    return {
        "pages": len(svgs),
        "notes_engraved": svg_note_count(svgs[0]) if svgs else 0,
        "pdf_path": str(out_pdf),
        "pdf_bytes": out_pdf.stat().st_size,
    }


def write_png_preview(musicxml_path: str | Path, out_png: str | Path, page: int = 1) -> str:
    """指定ページのPNGプレビューを生成する（確認・デモ用）。"""
    import cairosvg

    svgs = [
        cjk_safe_header_svg(plain_harm_svg(plain_tempo_svg(s)))
        for s in render_svg_pages(musicxml_path)
    ]
    idx = max(1, min(page, len(svgs))) - 1
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cairosvg.svg2png(bytestring=svgs[idx].encode("utf-8"), write_to=str(out_png))
    return str(out_png)
