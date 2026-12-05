"""EPUB3（Media Overlay 付き）→ DAISY 2.02 変換。

KERT が生成した EPUB3 を後段で DAISY 2.02（audioFullText）に変換する。
入力形式（CommonMark/XML/PDF、単一/複数）に依存せず、EPUB3 の
OPF・nav・XHTML・SMIL だけを読んで変換する。

出力（フラットなフォルダ）:
    ncc.html, content.html, s0001.smil…, s0001.mp3…, default.css, 画像
"""
import posixpath
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from core import logger
from core.messages import msg
from core.exceptions import ConversionError

from . import audio_split
from .audio_split import DecodedAudio, sec_to_frame, SAMPLE_RATE
from .templates import (EXTRA_CSS, GENERATOR, NccHeading, SmilClip, SmilDoc,
                        build_ncc, build_smil, hms, wrap_content)

NS = {
    "container": "urn:oasis:names:tc:opendocument:xmlns:container",
    "opf": "http://www.idpf.org/2007/opf",
    "dc": "http://purl.org/dc/elements/1.1/",
    "xhtml": "http://www.w3.org/1999/xhtml",
    "epub": "http://www.idpf.org/2007/ops",
    "smil": "http://www.w3.org/ns/SMIL",
    "mathml": "http://www.w3.org/1998/Math/MathML",
}
XHTML = NS["xhtml"]
X = "{%s}" % XHTML
MATH_TAG = "{%s}math" % NS["mathml"]
EPUB_TYPE = "{%s}type" % NS["epub"]
HEADING_TAGS = {f"{X}h{i}" for i in range(1, 7)}

# HTML5 要素 → XHTML 1.0 で使える要素への置換（class に元の要素名を残す）
ELEMENT_MAP = {
    "figure": "div", "figcaption": "div", "section": "div", "article": "div",
    "aside": "div", "header": "div", "footer": "div", "main": "div", "nav": "div",
    "mark": "span", "time": "span",
}
DROP_ATTRS = {"role"}
SRE_LANG = {"ja": "ja", "en": "en", "de": "de"}


# =============================================================================
# データ構造
# =============================================================================

@dataclass
class Par:
    text_id: str
    audio_href: str   # OPF ディレクトリからの相対パス
    begin: float
    end: float


@dataclass
class Chapter:
    href: str                         # OPF ディレクトリからの相対パス
    elems: list[ET.Element]           # body 直下（section を展開済み）の要素
    pars: list[Par] = field(default_factory=list)


@dataclass
class NavEntry:
    title: str
    href: str
    depth: int


@dataclass
class Section:
    """DAISY の1見出し = 1 SMIL = 1 MP3 に対応する単位。"""
    title: str
    level: int
    chapters: list[Chapter] = field(default_factory=list)
    from_nav: bool = True

    @property
    def pars(self) -> list[Par]:
        return [p for c in self.chapters for p in c.pars]


@dataclass
class Metadata:
    title: str = ""
    creators: list[str] = field(default_factory=list)
    contributors: list[str] = field(default_factory=list)
    publisher: str = ""
    rights: str = ""
    subjects: list[str] = field(default_factory=list)
    language: str = "ja"
    identifier: str = ""
    date: str = ""


@dataclass
class ConversionResult:
    output_dir: Path
    section_count: int
    total_time: float
    warnings: list[str] = field(default_factory=list)


# =============================================================================
# ユーティリティ
# =============================================================================

def parse_clock(value: str) -> float:
    """SMIL3 のクロック値を秒に変換する。"""
    v = value.strip()
    if ":" in v:
        parts = [float(p) for p in v.split(":")]
        sec = 0.0
        for p in parts:
            sec = sec * 60 + p
        return sec
    m = re.fullmatch(r"([\d.]+)\s*(h|min|s|ms)?", v)
    if not m:
        raise ConversionError(msg("daisy_err_clock", value=value))
    num, unit = float(m.group(1)), m.group(2) or "s"
    return num * {"h": 3600, "min": 60, "s": 1, "ms": 0.001}[unit]


def _resolve(base_href: str, ref: str) -> tuple[str, str]:
    """base_href（ファイル）からの相対参照を解決し (パス, フラグメント) を返す。"""
    path, _, frag = ref.partition("#")
    if not path:
        return base_href, frag
    return posixpath.normpath(posixpath.join(posixpath.dirname(base_href), path)), frag


def _text(elem: ET.Element) -> str:
    """要素のテキスト（ルビの rt/rp は除外）。"""
    out = [elem.text or ""]
    for child in elem:
        if child.tag not in (f"{X}rt", f"{X}rp"):
            out.append(_text(child))
        out.append(child.tail or "")
    return "".join(out)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _to_unqualified(elem: ET.Element) -> ET.Element:
    """要素ツリーの名前空間を外したコピーを返す（シリアライズ用）。"""
    new = ET.Element(_local(elem.tag), dict(elem.attrib))
    new.text, new.tail = elem.text, elem.tail
    for child in elem:
        new.append(_to_unqualified(child))
    return new


# =============================================================================
# EPUB 読み込み
# =============================================================================

class EpubReader:
    """展開済み EPUB3 から変換に必要な情報を読み取る。"""

    def __init__(self, root: Path):
        self.root = root
        container = ET.parse(root / "META-INF" / "container.xml")
        rootfile = container.find(".//container:rootfile", NS)
        if rootfile is None:
            raise ConversionError(msg("daisy_err_no_rootfile"))
        self.opf_path = root / rootfile.get("full-path")
        self.opf_dir = self.opf_path.parent
        self.opf = ET.parse(self.opf_path).getroot()

        self.manifest: dict[str, dict] = {}
        for item in self.opf.findall("opf:manifest/opf:item", NS):
            self.manifest[item.get("id")] = dict(item.attrib)
        self.spine = [self.manifest[ir.get("idref")]
                      for ir in self.opf.findall("opf:spine/opf:itemref", NS)]

    def path(self, href: str) -> Path:
        return self.opf_dir / href

    # ---- メタデータ ----
    def metadata(self) -> Metadata:
        md = self.opf.find("opf:metadata", NS)
        get_all = lambda tag: [e.text.strip() for e in md.findall(f"dc:{tag}", NS) if e.text and e.text.strip()]
        first = lambda tag: (get_all(tag) or [""])[0]
        date = first("date")
        if not date:
            mod = md.find("opf:meta[@property='dcterms:modified']", NS)
            date = mod.text.strip() if mod is not None and mod.text else ""
        return Metadata(
            title=first("title"),
            creators=get_all("creator"),
            contributors=get_all("contributor"),
            publisher=first("publisher"),
            rights=first("rights"),
            subjects=get_all("subject"),
            language=first("language") or "ja",
            identifier=first("identifier"),
            date=date[:10],
        )

    # ---- nav ----
    def nav_entries(self) -> list[NavEntry]:
        nav_item = next((i for i in self.manifest.values()
                         if "nav" in (i.get("properties") or "").split()), None)
        if nav_item is None:
            return []
        nav_href = nav_item["href"]
        doc = ET.parse(self.path(nav_href)).getroot()
        toc = next((n for n in doc.iter(f"{X}nav") if n.get(EPUB_TYPE) == "toc"), None)
        if toc is None:
            return []
        entries: list[NavEntry] = []

        def walk(ol: ET.Element, depth: int) -> None:
            for li in ol.findall(f"{X}li"):
                a = li.find(f"{X}a")
                if a is not None and a.get("href"):
                    href, _ = _resolve(nav_href, a.get("href"))
                    entries.append(NavEntry(" ".join(_text(a).split()), href, depth))
                sub = li.find(f"{X}ol")
                if sub is not None:
                    walk(sub, depth + 1)

        top = toc.find(f"{X}ol")
        if top is not None:
            walk(top, 1)
        return entries

    # ---- 本文と SMIL ----
    def chapters(self) -> list[Chapter]:
        result = []
        for item in self.spine:
            if item.get("media-type") != "application/xhtml+xml":
                continue
            href = item["href"]
            body = ET.parse(self.path(href)).getroot().find(f"{X}body")
            elems = _unwrap_sections(body) if body is not None else []
            chap = Chapter(href, elems)
            mo_id = item.get("media-overlay")
            if mo_id and mo_id in self.manifest:
                chap.pars = self._read_smil(self.manifest[mo_id]["href"], href)
            result.append(chap)
        return result

    def _read_smil(self, smil_href: str, chapter_href: str) -> list[Par]:
        doc = ET.parse(self.path(smil_href)).getroot()
        pars = []
        for par in doc.iter("{%s}par" % NS["smil"]):
            text = par.find("smil:text", NS)
            audio = par.find("smil:audio", NS)
            if text is None or audio is None:
                continue
            text_path, frag = _resolve(smil_href, text.get("src", ""))
            if text_path != chapter_href:
                logger.warning(msg("daisy_warn_smil_other_doc", smil=smil_href, doc=text_path))
                continue
            audio_path, _ = _resolve(smil_href, audio.get("src", ""))
            pars.append(Par(frag, audio_path,
                            parse_clock(audio.get("clipBegin", "0s")),
                            parse_clock(audio.get("clipEnd", "0s"))))
        return pars


def _unwrap_sections(parent: ET.Element) -> list[ET.Element]:
    out = []
    for child in parent:
        if child.tag == f"{X}section":
            out.extend(_unwrap_sections(child))
        else:
            out.append(child)
    return out


# =============================================================================
# 変換本体
# =============================================================================

class Daisy202Converter:
    def __init__(self, epub_root: Path, output_dir: Path):
        self.reader = EpubReader(epub_root)
        self.output_dir = output_dir
        self.meta = self.reader.metadata()
        self.lang = self.meta.language
        self.warnings: list[str] = []
        self.image_names: dict[str, str] = {}   # OPF 相対パス → 出力ファイル名
        self._math_cache: dict[str, str] = {}

    def _warn(self, message: str) -> None:
        self.warnings.append(message)
        logger.warning(message)

    # ---- セクション分割 ----
    def build_sections(self) -> list[Section]:
        chapters = self.reader.chapters()
        nav_by_href: dict[str, NavEntry] = {}
        for e in self.reader.nav_entries():
            nav_by_href.setdefault(e.href, e)  # 同一ファイルへの複数リンクは先頭を採用

        sections: list[Section] = []
        for chap in chapters:
            entry = nav_by_href.get(chap.href)
            if entry is None:
                if sections:
                    sections[-1].chapters.append(chap)
                    continue
                entry = NavEntry(self.meta.title or "untitled", chap.href, 1)
                from_nav = False
            else:
                from_nav = True
            sections.append(Section(entry.title, min(entry.depth, 6), [chap], from_nav))

        # 音声のないセクションは直前のセクションに統合（ncc から参照できないため）
        merged: list[Section] = []
        for sec in sections:
            if not sec.pars and merged:
                self._warn(msg("daisy_warn_no_audio", title=sec.title))
                merged[-1].chapters.extend(sec.chapters)
            else:
                merged.append(sec)
        if merged and not merged[0].pars:
            # 先頭が音声なしの場合は次のセクションと統合
            if len(merged) > 1:
                merged[1].chapters[0:0] = merged[0].chapters
                merged[1].title, merged[1].level = merged[0].title, 1
                merged = merged[1:]
            else:
                raise ConversionError(msg("daisy_err_no_smil"))

        # 見出しレベルを ncc 用に整える（先頭は h1、レベル飛びは詰める）
        prev_level = 0
        for i, sec in enumerate(merged):
            level = 1 if i == 0 else sec.level
            if level > prev_level + 1:
                self._warn(msg("daisy_warn_level_skip", prev=prev_level, level=level, title=sec.title, fixed=prev_level + 1))
                level = prev_level + 1
            sec.level = prev_level = level
        return merged

    # ---- 音声 ----
    def build_audio(self, sections: list[Section], work: Path) -> list[SmilDoc]:
        # 1. 参照される音声をデコード
        decoded: dict[str, DecodedAudio] = {}
        for sec in sections:
            for p in sec.pars:
                if p.audio_href not in decoded:
                    src = self.reader.path(p.audio_href)
                    if not src.exists():
                        raise ConversionError(msg("daisy_err_audio_missing", path=p.audio_href))
                    logger.info(msg("daisy_decoding", file=p.audio_href))
                    decoded[p.audio_href] = audio_split.decode_to_wav(
                        src, work / f"src{len(decoded):03d}.wav")

        # 2. セクションを「同一音声の連続した par 群（run）」に分ける
        runs: list[tuple[int, str, list[Par]]] = []  # (section index, audio href, pars)
        for si, sec in enumerate(sections):
            for p in sec.pars:
                if runs and runs[-1][0] == si and runs[-1][1] == p.audio_href:
                    runs[-1][2].append(p)
                else:
                    runs.append((si, p.audio_href, [p]))

        # 3. 各 run の切り出し範囲（フレーム）を決める。
        #    音声ごとに最初の run は 0 から、以降は先頭 par の clipBegin から、
        #    終わりは同じ音声の次の run の開始（最後は音声末尾）。隙間なく分割する。
        starts: list[int] = []
        last_start: dict[str, int] = {}
        for _, href, pars in runs:
            if href not in last_start:
                s = 0
            else:
                s = sec_to_frame(pars[0].begin)
                if s < last_start[href]:
                    self._warn(msg("daisy_warn_time_reversed", id=pars[0].text_id))
                    s = last_start[href]
            s = min(s, decoded[href].n_frames)
            starts.append(s)
            last_start[href] = s
        ends: list[int] = []
        for i, (_, href, _) in enumerate(runs):
            nxt = next((starts[j] for j in range(i + 1, len(runs)) if runs[j][1] == href), None)
            ends.append(decoded[href].n_frames if nxt is None else nxt)

        empty = [sections[si].title for si in range(len(sections))
                 if sum(ends[ri] - starts[ri] for ri, r in enumerate(runs) if r[0] == si) <= 0]
        if empty:
            raise ConversionError(msg("daisy_err_broken_timing", titles=" / ".join(empty)))

        # 4. セクションごとに MP3 を書き出し、par を隙間なく並べたクリップを作る
        docs: list[SmilDoc] = []
        elapsed = 0.0
        for si, sec in enumerate(sections):
            name = f"s{si + 1:04d}"
            doc = SmilDoc(f"{name}.smil", f"{name}.mp3", elapsed_before=elapsed)
            pieces = []
            offset = 0  # このセクション MP3 内でのフレーム位置
            for ri, (rsi, href, pars) in enumerate(runs):
                if rsi != si:
                    continue
                rs, re_ = starts[ri], ends[ri]
                pieces.append((decoded[href], rs, re_))
                bounds = [rs]
                for p in pars[1:]:
                    bounds.append(min(max(sec_to_frame(p.begin), bounds[-1]), re_))
                bounds.append(re_)
                for k, p in enumerate(pars):
                    doc.clips.append(SmilClip(p.text_id,
                                              (offset + bounds[k] - rs) / SAMPLE_RATE,
                                              (offset + bounds[k + 1] - rs) / SAMPLE_RATE))
                offset += re_ - rs
            frames = audio_split.write_segment(pieces, work / f"{name}.wav",
                                               self.output_dir / doc.mp3_name)
            doc.duration = frames / SAMPLE_RATE
            elapsed += doc.duration
            docs.append(doc)
            logger.progress(si + 1, len(sections), "MP3/SMIL")
        logger.progress_done()
        return docs

    # ---- 本文 ----
    def _math_speech(self, math: ET.Element) -> str:
        alt = math.get("alttext")
        if alt:
            return alt
        bare = _to_unqualified(math)
        bare.tail = None
        bare.set("xmlns", NS["mathml"])
        mathml = ET.tostring(bare, encoding="unicode")
        if mathml in self._math_cache:
            return self._math_cache[mathml]
        try:
            from mathconv.converter import mathml_to_speech
            speech = mathml_to_speech(mathml, SRE_LANG.get(self.lang[:2], "en"))
        except Exception as e:  # SRE 未導入など
            speech = " ".join("".join(math.itertext()).split())
            self._warn(msg("daisy_warn_math_fallback", error=e))
        self._math_cache[mathml] = speech
        return speech

    def _copy_image(self, chapter_href: str, src: str) -> str:
        if re.match(r"^[a-z]+:", src):
            return src
        path, _ = _resolve(chapter_href, src)
        if path in self.image_names:
            return self.image_names[path]
        name = posixpath.basename(path)
        stem, ext = posixpath.splitext(name)
        n = 1
        while name in self.image_names.values() or name in ("ncc.html", "content.html", "default.css"):
            n += 1
            name = f"{stem}_{n}{ext}"
        src_path = self.reader.path(path)
        if src_path.exists():
            shutil.copy2(src_path, self.output_dir / name)
        else:
            self._warn(msg("daisy_warn_image_missing", path=path))
        self.image_names[path] = name
        return name

    def _clean(self, elem: ET.Element, chapter_href: str) -> None:
        """要素ツリーを XHTML 1.0 向けに整える（再帰）。"""
        for i, child in enumerate(list(elem)):
            if child.tag == MATH_TAG:
                span = ET.Element(f"{X}span", {"class": "math"})
                span.text = self._math_speech(child)
                span.tail = child.tail
                elem.remove(child)
                elem.insert(i, span)
                continue
            self._clean(child, chapter_href)
        local = _local(elem.tag)
        if local in ELEMENT_MAP:
            elem.tag = f"{X}{ELEMENT_MAP[local]}"
            elem.set("class", " ".join(filter(None, [local, elem.get("class")])))
        for attr in list(elem.attrib):
            if attr in DROP_ATTRS or (attr.startswith("{") and not attr.startswith("{http://www.w3.org/XML/1998/namespace}")):
                del elem.attrib[attr]
        if elem.tag == f"{X}img" and elem.get("src"):
            elem.set("src", self._copy_image(chapter_href, elem.get("src")))

    def build_content(self, sections: list[Section], docs: list[SmilDoc]) -> str:
        body = ET.Element(f"{X}body")
        for sec, doc in zip(sections, docs):
            first_tid = doc.clips[0].text_id
            for ci, chap in enumerate(sec.chapters):
                for elem in chap.elems:
                    self._clean(elem, chap.href)
                    body.append(elem)
                if ci == 0 and sec.from_nav:
                    heading = next((e for e in chap.elems if e.tag in HEADING_TAGS), None)
                    if heading is not None:
                        heading.tag = f"{X}h{sec.level}"
                        a = ET.Element(f"{X}a", {"href": f"{doc.name}#{SmilDoc.text_elem_id(first_tid)}"})
                        a.text, heading.text = heading.text, None
                        for c in list(heading):
                            heading.remove(c)
                            a.append(c)
                        heading.append(a)
        body_xml = ET.tostring(_to_unqualified(body), encoding="unicode")
        return wrap_content(body_xml, self.meta.title, self.lang)

    # ---- ncc ----
    def build_ncc(self, sections: list[Section], docs: list[SmilDoc], total: float) -> str:
        headings = [NccHeading(s.level, s.title, f"{d.name}#{SmilDoc.text_elem_id(d.clips[0].text_id)}")
                    for s, d in zip(sections, docs)]
        m = self.meta
        creator = ", ".join(m.creators) or ", ".join(m.contributors) or "Unknown"
        files = sorted(p for p in self.output_dir.iterdir() if p.is_file())
        n_files = len(files) + (0 if (self.output_dir / "ncc.html").exists() else 1)
        kbytes = sum(p.stat().st_size for p in files) // 1024
        meta: list[tuple[str, str]] = [
            ("dc:title", m.title),
            ("dc:creator", creator),
            ("dc:date", m.date),
            ("dc:format", "Daisy 2.02"),
            ("dc:identifier", m.identifier),
            ("dc:language", m.language),
            ("dc:publisher", m.publisher or creator),
        ]
        meta += [("dc:contributor", c) for c in m.contributors]
        meta += [("dc:subject", s) for s in m.subjects]
        if m.rights:
            meta.append(("dc:rights", m.rights))
        meta += [
            ("ncc:charset", "utf-8"),
            ("ncc:depth", str(max(s.level for s in sections))),
            ("ncc:files", str(n_files)),
            ("ncc:footnotes", "0"),
            ("ncc:generator", GENERATOR),
            ("ncc:kByteSize", str(kbytes)),
            ("ncc:maxPageNormal", "0"),
            ("ncc:multimediaType", "audioFullText"),
            ("ncc:pageFront", "0"),
            ("ncc:pageNormal", "0"),
            ("ncc:pageSpecial", "0"),
            ("ncc:prodNotes", "0"),
            ("ncc:setInfo", "1 of 1"),
            ("ncc:sidebars", "0"),
            ("ncc:tocItems", str(len(headings))),
            ("ncc:totalTime", hms(total)),
        ]
        return build_ncc(headings, meta, m.title, self.lang)

    # ---- 全体 ----
    def convert(self) -> ConversionResult:
        sections = self.build_sections()
        logger.info(msg("daisy_heading_count", count=len(sections)))
        with tempfile.TemporaryDirectory(prefix="kert_daisy_") as tmp:
            docs = self.build_audio(sections, Path(tmp))

        identifier = self.meta.identifier
        for doc in docs:
            (self.output_dir / doc.name).write_text(build_smil(doc, self.meta.title, identifier), encoding="utf-8")

        (self.output_dir / "content.html").write_text(self.build_content(sections, docs), encoding="utf-8")

        css = []
        for item in self.reader.manifest.values():
            if item.get("media-type") == "text/css":
                css.append(self.reader.path(item["href"]).read_text(encoding="utf-8"))
        (self.output_dir / "default.css").write_text("\n".join(css) + EXTRA_CSS, encoding="utf-8")

        total = sum(d.duration for d in docs)
        # ncc はファイル数・サイズを数えるため最後に書く（2回書いて kByteSize を確定）
        (self.output_dir / "ncc.html").write_text(self.build_ncc(sections, docs, total), encoding="utf-8")
        (self.output_dir / "ncc.html").write_text(self.build_ncc(sections, docs, total), encoding="utf-8")
        return ConversionResult(self.output_dir, len(sections), total, self.warnings)


def convert_epub_to_daisy202(epub: Path, output_dir: Path | None = None,
                             overwrite: bool = False) -> ConversionResult:
    """EPUB3（ファイルまたは展開済みフォルダ）を DAISY 2.02 に変換する。

    Parameters
    ----------
    epub : Path
        KERT が生成した EPUB3 ファイル、または展開済みフォルダ。
    output_dir : Path, optional
        出力フォルダ。省略時は ``<EPUB名>_daisy``（EPUB と同じ場所）。
    overwrite : bool
        出力フォルダが既存の DAISY 出力（ncc.html を含む）なら削除して作り直す。
    """
    epub = Path(epub)
    if not epub.exists():
        raise ConversionError(msg("daisy_err_input_missing", path=epub))
    if output_dir is None:
        output_dir = epub.with_name(f"{epub.stem if epub.is_file() else epub.name}_daisy")
    output_dir = Path(output_dir)
    if output_dir.exists() and any(output_dir.iterdir()):
        if overwrite and (output_dir / "ncc.html").exists():
            shutil.rmtree(output_dir)
        else:
            raise ConversionError(msg("daisy_err_output_exists", path=output_dir))
    output_dir.mkdir(parents=True, exist_ok=True)

    logger.section(msg("daisy_section"))
    try:
        if epub.is_file():
            with tempfile.TemporaryDirectory(prefix="kert_epub_") as tmp:
                with zipfile.ZipFile(epub) as z:
                    z.extractall(tmp)
                result = Daisy202Converter(Path(tmp), output_dir).convert()
        else:
            result = Daisy202Converter(epub, output_dir).convert()
    except Exception:
        shutil.rmtree(output_dir, ignore_errors=True)
        raise
    logger.success(msg("daisy_done", path=output_dir, files=len(list(output_dir.iterdir())), time=hms(result.total_time)))
    return result
