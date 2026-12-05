"""DAISY 2.02 のファイル（ncc.html / content.html / *.smil）テンプレート。"""
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, quoteattr

XHTML_DOCTYPE = ('<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" '
                 '"http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">')
SMIL_DOCTYPE = ('<!DOCTYPE smil PUBLIC "-//W3C//DTD SMIL 1.0//EN" '
                '"http://www.w3.org/TR/REC-smil/SMIL10.dtd">')
XML_DECL = '<?xml version="1.0" encoding="utf-8"?>'
GENERATOR = "KERT (EPUB3 to DAISY 2.02 converter)"

# EPUB の CSS に追記する DAISY 用ルール（figure → div.figure 変換に対応）
EXTRA_CSS = """
/* DAISY 2.02 出力用 */
.figure {
    text-align: center;
    margin: 1em 0;
}
.figure img {
    max-width: 100%;
    height: auto;
}
"""


def hms(seconds: float) -> str:
    """秒を hh:mm:ss（整数秒、四捨五入）に変換する。"""
    s = int(round(seconds))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def npt(seconds: float) -> str:
    return f"npt={seconds:.3f}s"


def _meta(name: str, content: str) -> str:
    return f'<meta name={quoteattr(name)} content={quoteattr(content)} />'


@dataclass
class SmilClip:
    text_id: str      # content.html 内の要素 id
    begin: float      # MP3 内の開始秒
    end: float        # MP3 内の終了秒


@dataclass
class SmilDoc:
    name: str                 # 例: s0001.smil
    mp3_name: str             # 例: s0001.mp3
    clips: list[SmilClip] = field(default_factory=list)
    duration: float = 0.0
    elapsed_before: float = 0.0

    @staticmethod
    def text_elem_id(text_id: str) -> str:
        return f"t_{text_id}"


def build_smil(doc: SmilDoc, title: str, identifier: str) -> str:
    lines = [
        XML_DECL,
        SMIL_DOCTYPE,
        "<smil>",
        "<head>",
        _meta("dc:format", "Daisy 2.02"),
        _meta("dc:title", title),
        _meta("dc:identifier", identifier),
        _meta("ncc:generator", GENERATOR),
        _meta("ncc:totalElapsedTime", hms(doc.elapsed_before)),
        _meta("ncc:timeInThisSmil", hms(doc.duration)),
        "<layout>",
        '<region id="txtView" />',
        "</layout>",
        "</head>",
        "<body>",
        f'<seq dur="{doc.duration:.3f}s">',
    ]
    for clip in doc.clips:
        tid = clip.text_id
        lines += [
            f'<par endsync="last" id={quoteattr("p_" + tid)}>',
            f'<text src={quoteattr("content.html#" + tid)} id={quoteattr(SmilDoc.text_elem_id(tid))} />',
            "<seq>",
            f'<audio src={quoteattr(doc.mp3_name)} clip-begin="{npt(clip.begin)}" '
            f'clip-end="{npt(clip.end)}" id={quoteattr("a_" + tid)} />',
            "</seq>",
            "</par>",
        ]
    lines += ["</seq>", "</body>", "</smil>", ""]
    return "\n".join(lines)


@dataclass
class NccHeading:
    level: int        # 1〜6
    title: str
    href: str         # 例: s0001.smil#t_chapter1_w0000


def build_ncc(headings: list[NccHeading], meta: list[tuple[str, str]],
              title: str, lang: str) -> str:
    lines = [
        XML_DECL,
        XHTML_DOCTYPE,
        f'<html xmlns="http://www.w3.org/1999/xhtml" xml:lang={quoteattr(lang)} lang={quoteattr(lang)}>',
        "<head>",
        f"<title>{escape(title)}</title>",
        '<meta http-equiv="Content-type" content="text/html; charset=utf-8" />',
    ]
    lines += [_meta(n, c) for n, c in meta]
    lines += ["</head>", "<body>"]
    for i, h in enumerate(headings, 1):
        cls = ' class="title"' if i == 1 else ""
        lines.append(f'<h{h.level}{cls} id="h{i:04d}">'
                     f'<a href={quoteattr(h.href)}>{escape(h.title)}</a></h{h.level}>')
    lines += ["</body>", "</html>", ""]
    return "\n".join(lines)


def wrap_content(body_xml: str, title: str, lang: str) -> str:
    """content.html の body 部分（シリアライズ済み）を文書全体で包む。"""
    return "\n".join([
        XML_DECL,
        XHTML_DOCTYPE,
        f'<html xmlns="http://www.w3.org/1999/xhtml" xml:lang={quoteattr(lang)} lang={quoteattr(lang)}>',
        "<head>",
        f"<title>{escape(title)}</title>",
        '<meta http-equiv="Content-type" content="text/html; charset=utf-8" />',
        '<link rel="stylesheet" type="text/css" href="default.css" />',
        "</head>",
        body_xml,
        "</html>",
        "",
    ])
