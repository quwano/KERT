"""
EPUBパッケージングモジュール。

EPUB3のフォルダ構造作成、ファイル出力、
ZIPパッケージング等の機能を提供します。
"""
import re
import shutil
import zipfile
from pathlib import Path

from core import logger


CSS_CONTENT = """
/* 再生中のハイライト設定 */
.-epub-media-overlay-active {
    background-color: #ffff00 !important;
    color: #000000 !important;
}
.media-overlay-active {
    background-color: #ffff00 !important;
    color: #000000 !important;
}
h1 {
    font-size: 1.5em;
    margin-bottom: 1em;
}
h2, h3, h4, h5 {
    font-weight: normal;
}
table {
    border-collapse: collapse;
    width: 100%;
}
th, td {
    border: 1px solid #888;
    padding: 0.3em 0.6em;
}
th {
    font-weight: normal;
    background-color: #f0f0f0;
}
figure {
    text-align: center;
    margin: 1em 0;
}
figure img {
    max-width: 100%;
    height: auto;
}
"""

CONTAINER_XML = ('<?xml version="1.0" encoding="UTF-8"?>'
                 '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                 '<rootfiles>'
                 '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                 '</rootfiles>'
                 '</container>')


def create_epub_structure() -> tuple[Path, Path]:
    """
    EPUB3用のフォルダ構造を作成する。

    既存のOEBPS/META-INFフォルダがあれば削除してから、
    新しいフォルダ構造を作成します。

    Returns
    -------
    tuple[Path, Path]
        (oebps, meta_inf) フォルダのPathオブジェクトのタプル。

    Notes
    -----
    作成されるフォルダ構造::

        OEBPS/
        ├── text/
        ├── smil/
        ├── audio/
        ├── styles/
        └── images/
        META-INF/
    """
    oebps = Path("OEBPS")
    meta_inf = Path("META-INF")

    # 既存のフォルダをクリーンアップ
    for d in [oebps, meta_inf]:
        if d.exists():
            shutil.rmtree(d)

    # フォルダ構造の作成
    (oebps / "text").mkdir(parents=True)
    (oebps / "smil").mkdir(parents=True)
    (oebps / "audio").mkdir(parents=True)
    (oebps / "styles").mkdir(parents=True)
    (oebps / "images").mkdir(parents=True)
    meta_inf.mkdir(parents=True)

    return oebps, meta_inf


def write_css_file(oebps: Path) -> None:
    """
    CSSファイルを出力する。

    Parameters
    ----------
    oebps : Path
        OEBPSディレクトリのパス。styles/style.css に出力されます。
    """
    with open(oebps / "styles/style.css", "w", encoding="utf-8") as f:
        f.write(CSS_CONTENT)


def write_container_xml(meta_inf: Path) -> None:
    """
    container.xmlファイルを出力する。

    Parameters
    ----------
    meta_inf : Path
        META-INFディレクトリのパス。
    """
    with open(meta_inf / "container.xml", "w", encoding="utf-8") as f:
        f.write(CONTAINER_XML)


_OPF_ITEM_PATTERN = re.compile(r'<item\b[^>]*?/>', re.DOTALL)
_ATTR_PATTERN = r'\b{}="([^"]*)"'


def declare_mathml_properties(oebps: Path) -> int:
    """
    MathML を含む XHTML の manifest item に properties="mathml" を付ける。

    EPUB3 では MathML を含むコンテンツ文書に mathml プロパティの宣言が
    必要（epubcheck OPF-014）。全ビルダー共通で package_epub() から呼ばれる。

    Parameters
    ----------
    oebps : Path
        OEBPSディレクトリのパス（content.opf を含む）。

    Returns
    -------
    int
        mathml を付与した item の数。
    """
    opf_path = oebps / "content.opf"
    if not opf_path.exists():
        return 0
    opf = opf_path.read_text(encoding="utf-8")
    count = 0

    def add_property(m: re.Match) -> str:
        nonlocal count
        item = m.group(0)
        media_type = re.search(_ATTR_PATTERN.format("media-type"), item)
        href = re.search(_ATTR_PATTERN.format("href"), item)
        if not media_type or media_type.group(1) != "application/xhtml+xml" or not href:
            return item
        xhtml = oebps / href.group(1)
        if not xhtml.exists() or "<math" not in xhtml.read_text(encoding="utf-8"):
            return item
        props = re.search(_ATTR_PATTERN.format("properties"), item)
        if props:
            values = props.group(1).split()
            if "mathml" in values:
                return item
            count += 1
            return item.replace(props.group(0), f'properties="{" ".join(values + ["mathml"])}"', 1)
        count += 1
        return re.sub(r'\s*/>$', ' properties="mathml"/>', item)

    new_opf = _OPF_ITEM_PATTERN.sub(add_property, opf)
    if count:
        opf_path.write_text(new_opf, encoding="utf-8")
    return count


def package_epub(output_epub: str, oebps: Path, meta_inf: Path) -> None:
    """
    EPUB3形式でZIPパッケージングを行う。

    EPUB仕様に従い、mimetypeファイルを無圧縮で先頭に配置し、
    META-INFとOEBPSディレクトリを圧縮して格納します。

    Parameters
    ----------
    output_epub : str
        出力EPUBファイルのパス。
    oebps : Path
        OEBPSディレクトリのパス。
    meta_inf : Path
        META-INFディレクトリのパス。

    Notes
    -----
    EPUB仕様では以下の順序でファイルを格納する必要があります:
    1. mimetype（無圧縮、先頭）
    2. META-INF/
    3. OEBPS/
    """
    # MathML を含む文書に properties="mathml" を宣言（OPF-014 対策）
    declare_mathml_properties(oebps)

    with zipfile.ZipFile(output_epub, "w") as z:
        # mimetypeは無圧縮で先頭に
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        # META-INFとOEBPSを圧縮して格納
        for d in [meta_inf, oebps]:
            for p in d.rglob("*"):
                if p.is_file():
                    z.write(p, p, compress_type=zipfile.ZIP_DEFLATED)


# 画像記法のパターン: ![代替テキスト](パス)
_IMAGE_PATTERN = re.compile(r'!\[([^\]]*)\]\(([^)]+)\)')

# XHTMLの<img>タグのパターン: <img src="../images/filename" ...>
_XHTML_IMG_PATTERN = re.compile(r'<img\b[^>]*\bsrc="\.\./images/([^"]+)"')


def _find_image_source(source_dir: Path, filename: str) -> Path | None:
    """ファイル名から実ファイルを探索する（浅い階層を優先）。

    source_dir/images/{filename}、source_dir/{filename} の順で見つからなければ、
    source_dir以下をファイル名一致で再帰探索する（img/等の任意のサブフォルダに対応）。
    intermediate_products（過去のビルド成果物）は除外する。
    """
    for candidate in (source_dir / "images" / filename, source_dir / filename):
        if candidate.is_file():
            return candidate
    matches = [
        p for p in source_dir.rglob("*")
        if p.name == filename and p.is_file()
        and "intermediate_products" not in p.parts
    ]
    matches.sort(key=lambda p: (len(p.parts), str(p)))
    return matches[0] if matches else None


def extract_and_copy_images(
    paragraphs: list[str],
    source_dir: Path,
    oebps: Path
) -> list[str]:
    """
    段落テキストから画像参照を抽出し、OEBPSのimagesフォルダにコピーする。

    Parameters
    ----------
    paragraphs : list[str]
        処理する段落のリスト。画像記法 ![alt](path) を含む場合があります。
    source_dir : Path
        画像ファイルの検索基準ディレクトリ。
    oebps : Path
        OEBPSディレクトリのパス。

    Returns
    -------
    list[str]
        コピーされた画像ファイル名のリスト（重複なし）。
    """
    image_filenames: list[str] = []
    full_text = "\n".join(paragraphs)

    # Markdown画像: ![alt](path)
    for alt, img_path in _IMAGE_PATTERN.findall(full_text):
        filename = Path(img_path).name
        img_source = source_dir / img_path
        if not img_source.exists():
            # フォールバック: source_dir/images/{filename} を検索
            img_source = source_dir / "images" / filename
        if img_source.exists():
            if filename not in image_filenames:
                shutil.copy(img_source, oebps / "images" / filename)
                image_filenames.append(filename)
        else:
            logger.warning(f"画像ファイルが見つかりません: {source_dir / img_path}")

    # XHTML <img src="../images/..."> タグ（XML入力由来）
    for filename in _XHTML_IMG_PATTERN.findall(full_text):
        if filename in image_filenames:
            continue
        img_source = _find_image_source(source_dir, filename)
        if img_source is not None:
            shutil.copy(img_source, oebps / "images" / filename)
            image_filenames.append(filename)
        else:
            logger.warning(f"画像ファイルが見つかりません: {source_dir / 'images' / filename}")

    return image_filenames
