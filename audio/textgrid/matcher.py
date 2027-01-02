"""
TextGridとテキストのマッチング処理モジュール。

Montreal Forced Aligner (MFA) が生成したTextGridファイルの単語タイミング情報と
元テキストをマッチングし、XHTML用のspan要素とSMIL用のpar要素を生成します。
"""
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable

from text.processing import (
    normalize_text,
    escape_with_formatting,
    reading_pos_to_original,
    get_original_range,
)
from text.xhtml import (
    normalize_xhtml_text,
    xhtml_reading_pos_to_original,
    get_xhtml_original_range,
    extract_xhtml_reading_text,
)
from text.common import (
    RUBY_PATTERN,
    UNDERLINE_PATTERN,
    STRONG_PATTERN,
    FRAME_PATTERN,
    IMAGE_PATTERN,
    READING_SUB_PATTERN,
    strip_formatting,
    TextNormalizer,
)
from core.config import PUNCTUATION_CHARS

# 句読点・記号のセット（単語の後に付加してspan化する）
PUNCTUATION = set(PUNCTUATION_CHARS)

# 区切り文字（句読点単位モードで使用）
# XML入力のXSLT分割と同じ文字を使い、入力形式によってハイライト単位が変わらないようにする
SENTENCE_DELIMITERS = set(PUNCTUATION_CHARS)

# 閉じ括弧・閉じ引用符（直後に句読点が続く場合、句読点と一緒にspanへ取り込む）
# 半角の ) ] は書式記法と区別できないため含めない
CLOSING_BRACKETS = set("」』）〕】》〉”’»«“")

# 区切り文字と次の単語の間に現れる括弧・引用符（半角括弧は書式記法と区別できないため除く）
_BOUNDARY_MARKS = CLOSING_BRACKETS | set("「『（〔【《〈‘„")

# 切れ目なく発話されているとみなす、トークン間の空きの上限（秒）
_MAX_CONTIGUOUS_GAP = 0.05

# 次のトークンで確認できないときに、読み飛ばしを認める文字数の上限
_MAX_UNCONFIRMED_GAP = 8

# <unk>が段落全体を読み上げているとみなす、1文字あたりの発話時間の下限（秒）
_MIN_SECONDS_PER_CHAR = 0.1

# マッチング時にスキップする文字（スペース・句読点・括弧等）
_MATCHING_SKIP_RE = re.compile(r'[\s。、．，.,!！?？：:；;（）()「」『』\[\]【】｛｝{}・…‥«»“”„‘’\-"\'""'']')

# 段落の先頭にある、トークンにならない空白と記号
_LEADING_SYMBOLS_RE = re.compile(r'^[\W_]+')


def _normalize_for_matching(text: str) -> str:
    """マッチング用にテキストからスペース・句読点を除去する。"""
    return _MATCHING_SKIP_RE.sub('', text)


@dataclass
class MatchContext:
    """TextGridマッチング処理のコンテキスト情報。

    マッチング関数で共通して使用されるパラメータをグループ化します。

    Attributes
    ----------
    element_id_prefix : str
        要素IDのプレフィックス。例: "w" → "w0001"
    xhtml_path : str
        SMILから参照するXHTMLファイルの相対パス。
    audio_filename : str
        SMILから参照する音声ファイルの相対パス。
    """
    element_id_prefix: str
    xhtml_path: str
    audio_filename: str


@dataclass
class MatchingState:
    """マッチング処理の状態を保持するデータクラス。

    Attributes
    ----------
    text : str
        処理対象の元テキスト。
    text_reading : str
        正規化された読みテキスト。
    tg_intervals : list[tuple[str, float, float]]
        TextGridインターバルのリスト。
    reading_pos : int
        読みテキストでの現在位置。
    tg_index : int
        TextGridインターバルの現在インデックス。
    span_id : int
        次に使用するspan ID。
    spans : list[str]
        生成されたspan要素のリスト。
    smil_pars : list[str]
        生成されたSMIL par要素のリスト。
    is_xml : bool
        入力がXMLファイルからの場合True。
    """
    text: str
    text_reading: str
    tg_intervals: list[tuple[str, float, float]]
    reading_pos: int = 0
    tg_index: int = 0
    span_id: int = 0
    spans: list[str] = field(default_factory=list)
    smil_pars: list[str] = field(default_factory=list)
    is_xml: bool = False

    def get_range_func(self) -> Callable:
        """位置変換関数を返す。"""
        return get_xhtml_original_range if self.is_xml else get_original_range

    def get_pos_to_orig_func(self) -> Callable:
        """読み位置→元位置変換関数を返す。"""
        return xhtml_reading_pos_to_original if self.is_xml else reading_pos_to_original


class MatchingStrategy(ABC):
    """マッチング戦略の基底クラス。

    単語単位・句読点単位の両モードで共通するインターフェースを定義。
    """

    def __init__(self, context: MatchContext):
        self.context = context

    @abstractmethod
    def match(self, state: MatchingState) -> None:
        """マッチング処理を実行する。

        Parameters
        ----------
        state : MatchingState
            マッチング処理の状態。処理後に更新される。
        """
        pass

    def generate_element_id(self, span_id: int) -> str:
        """要素IDを生成する。"""
        return f"{self.context.element_id_prefix}{span_id:04d}"

    def add_span_with_timing(
        self,
        state: MatchingState,
        text: str,
        clip_begin: float,
        clip_end: float
    ) -> None:
        """タイミング付きspanを追加する。"""
        el_id = self.generate_element_id(state.span_id)
        state.spans.append(_generate_span_element(el_id, text, state.is_xml))
        state.smil_pars.append(_generate_smil_par(
            el_id, self.context.xhtml_path, self.context.audio_filename,
            clip_begin, clip_end
        ))
        state.span_id += 1

    def add_span_without_timing(self, state: MatchingState, text: str) -> None:
        """タイミングなしテキストを追加する。"""
        if text.strip():
            if state.is_xml:
                state.spans.append(text)
            else:
                state.spans.append(escape_with_formatting(text))


class UnkTokenProcessor:
    """<unk>トークンを処理するクラス。

    MFAが認識できなかった単語（<unk>）を処理します。
    連続する<unk>は次の認識済み単語までのテキストとしてまとめて処理されます。
    """

    def __init__(self, context: MatchContext):
        self.context = context

    def process(
        self,
        state: MatchingState,
        clip_begin: float,
        clip_end: float
    ) -> None:
        """<unk>トークンを処理する。

        Parameters
        ----------
        state : MatchingState
            マッチング処理の状態。処理後に更新される。
        clip_begin : float
            <unk>の開始時間。
        clip_end : float
            <unk>の終了時間。
        """
        get_range_func = state.get_range_func()
        pos_to_orig_func = state.get_pos_to_orig_func()

        # 連続する<unk>の最後のタイミングを取得
        unk_end_time = clip_end
        next_known_idx = state.tg_index + 1
        while next_known_idx < len(state.tg_intervals):
            if state.tg_intervals[next_known_idx][0] != "<unk>":
                break
            unk_end_time = state.tg_intervals[next_known_idx][2]
            next_known_idx += 1

        remaining = state.text_reading[state.reading_pos:]

        # 次の認識済み単語を読みテキストから探す
        if next_known_idx < len(state.tg_intervals):
            next_known_word = normalize_text(state.tg_intervals[next_known_idx][0]).lower()
            next_word_pos = remaining.find(next_known_word)

            if next_word_pos > 0:
                self._process_text_before_known_word(
                    state, get_range_func, next_word_pos,
                    clip_begin, unk_end_time
                )
                state.tg_index = next_known_idx
            elif next_word_pos == -1:
                self._process_entire_remaining_text(
                    state, pos_to_orig_func, clip_begin, clip_end
                )
                # 1つの<unk>のみ消費
                state.tg_index += 1
            else:
                # next_word_pos == 0: 次の認識済み単語がremaining先頭にある
                state.tg_index = next_known_idx
        else:
            # 残りのTextGrid全て<unk>の場合
            self._process_entire_remaining_text(
                state, pos_to_orig_func, clip_begin, unk_end_time
            )
            state.tg_index = next_known_idx

    def _process_text_before_known_word(
        self,
        state: MatchingState,
        get_range_func: Callable,
        next_word_pos: int,
        clip_begin: float,
        clip_end: float
    ) -> None:
        """次の認識済み単語までのテキストをspan化する。"""
        orig_start, orig_end = get_range_func(state.text, state.reading_pos, next_word_pos)
        unk_text = state.text[orig_start:orig_end]
        if unk_text.strip():
            el_id = f"{self.context.element_id_prefix}{state.span_id:04d}"
            state.spans.append(_generate_span_element(el_id, unk_text, state.is_xml))
            state.smil_pars.append(_generate_smil_par(
                el_id, self.context.xhtml_path, self.context.audio_filename,
                clip_begin, clip_end
            ))
            state.span_id += 1
        state.reading_pos += next_word_pos

    def _process_entire_remaining_text(
        self,
        state: MatchingState,
        pos_to_orig_func: Callable,
        clip_begin: float,
        clip_end: float
    ) -> None:
        """残りのテキスト全体をspan化する。"""
        orig_start = pos_to_orig_func(state.text, state.reading_pos)
        unk_text = state.text[orig_start:]
        if unk_text.strip():
            el_id = f"{self.context.element_id_prefix}{state.span_id:04d}"
            state.spans.append(_generate_span_element(el_id, unk_text, state.is_xml))
            state.smil_pars.append(_generate_smil_par(
                el_id, self.context.xhtml_path, self.context.audio_filename,
                clip_begin, clip_end
            ))
            state.span_id += 1
        state.reading_pos = len(state.text_reading)


def _generate_span_element(el_id: str, text: str, is_xml: bool = False) -> str:
    """span要素を生成する。"""
    if is_xml:
        # XMLの場合、すでにXHTMLタグを含んでいるのでそのまま使用
        # display="block" のMathML要素を含む場合、spanをブロック化しないとハイライトが効かない
        if '<math' in text and 'display="block"' in text:
            return f'<span id="{el_id}" style="display:block;text-align:center">{text}</span>'
        return f'<span id="{el_id}">{text}</span>'
    xhtml_content = escape_with_formatting(text)
    # display="block" のMathML要素を含む場合、spanをブロック化しないとハイライトが効かない
    if '<math display="block"' in xhtml_content:
        return f'<span id="{el_id}" style="display:block;text-align:center">{xhtml_content}</span>'
    return f'<span id="{el_id}">{xhtml_content}</span>'


def _generate_smil_par(
    el_id: str,
    xhtml_path: str,
    audio_filename: str,
    clip_begin: float,
    clip_end: float
) -> str:
    """SMIL par要素を生成する。"""
    return f'''        <par id="par_{el_id}">
            <text src="{xhtml_path}#{el_id}"/>
            <audio src="{audio_filename}" clipBegin="{clip_begin:.3f}s" clipEnd="{clip_end:.3f}s"/>
        </par>'''


def _adjust_orig_start_for_bracket(text: str, orig_start: int) -> int:
    """orig_startが[...]{.frame/underline}構文の内部（[の直後）にある場合、[の位置まで戻す。

    reading_pos_to_original()は[...]{.frame/underline}構文の開始位置に到達すると、
    [の直後（構文内部）の位置を返す。テキストスライスで使用する場合、
    [を含めるために位置を調整する必要がある。
    """
    if orig_start > 0 and text[orig_start - 1] == '[':
        remaining = text[orig_start - 1:]
        if FRAME_PATTERN.match(remaining) or UNDERLINE_PATTERN.match(remaining):
            return orig_start - 1
    return orig_start


def _starts_image(text: str, pos: int) -> bool:
    """posが画像記法 ![alt](path) の先頭かどうか。この「!」は感嘆符ではない。"""
    return IMAGE_PATTERN.match(text, pos) is not None


def _extend_over_closing_brackets(text: str, pos: int) -> int:
    """posから閉じ括弧が続き、その直後に句読点がある場合、句読点の後の位置を返す。

    例: 「斜陽」、 の「陽」の直後 → 「、」の直後
    該当しない場合（閉じ括弧の後に本文が続く等）はposをそのまま返す。
    """
    end = pos
    while True:
        cur = end
        while cur < len(text) and text[cur] in CLOSING_BRACKETS:
            cur += 1
        if cur == end or cur >= len(text) or text[cur] not in PUNCTUATION or _starts_image(text, cur):
            return end
        while cur < len(text) and text[cur] in PUNCTUATION and not _starts_image(text, cur):
            cur += 1
        end = cur


def _find_contiguous_unk_end(tg_intervals: list[tuple[str, float, float]], tg_index: int) -> int:
    """tg_indexの<unk>から切れ目なく続く<unk>のうち、最後のインデックスを返す。

    間が空いた後の<unk>は、次の段落など別の部分の発話とみなして含めない。
    """
    last = tg_index
    while (
        last + 1 < len(tg_intervals)
        and tg_intervals[last + 1][0] == "<unk>"
        and tg_intervals[last + 1][1] - tg_intervals[last][2] < _MAX_CONTIGUOUS_GAP
    ):
        last += 1
    return last


def _normalize_next_text(next_paragraph: str | None, is_xml: bool) -> str:
    """次の段落を、冒頭の単語をトークンと比べるための読みテキストにする。"""
    if not next_paragraph:
        return ""
    reading = normalize_xhtml_text(next_paragraph) if is_xml else normalize_text(next_paragraph)
    return _normalize_for_matching(reading.lower())


def _find_trailing_unk_end(
    tg_intervals: list[tuple[str, float, float]], tg_index: int, next_text: str
) -> int:
    """段落の残りを読み上げている<unk>のうち、最後のインデックスを返す。

    「1-01」のような画像の説明文は、間の空いた複数の<unk>になることがある。次の認識済み単語が
    次の段落の冒頭と一致すれば、その手前の<unk>はすべてこの段落の発話とわかる。
    一致しない場合は、次の段落も<unk>で始まる（項番号の「2」等）可能性があるため、
    切れ目なく続く<unk>だけを含める。

    Parameters
    ----------
    next_text : str
        _normalize_next_text() で正規化した次の段落。ない場合は空文字列。
    """
    last = _find_contiguous_unk_end(tg_intervals, tg_index)
    known = last + 1
    while known < len(tg_intervals) and tg_intervals[known][0] == "<unk>":
        known += 1
    if known < len(tg_intervals):
        word = _normalize_for_matching(normalize_text(tg_intervals[known][0]).lower())
        # 先頭の記号（■等）はトークンにならないので除いて比べる
        if word and _LEADING_SYMBOLS_RE.sub('', next_text).startswith(word):
            return known - 1
    return last


def _find_resync_range(
    text_reading: str, tg_intervals: list[tuple[str, float, float]], tg_index: int
) -> tuple[int, int] | None:
    """現在位置の<unk>が段落全体を読み上げているとみなせる場合、再同期してよい範囲を返す。

    「メモⅢ」のような短い段落は、全体が<unk>になることがある。本文中の語を手掛かりに
    探すと、よく似た別の段落（「メモⅠ」等）の再生済みの音声に戻ってしまうため、
    認識済みの単語を飛び越えない範囲（直後の認識済み単語まで）に限る。

    Returns
    -------
    tuple[int, int] | None
        候補のインデックスの範囲 [開始, 終了)。制限しない場合はNone。
    """
    if tg_index >= len(tg_intervals) or tg_intervals[tg_index][0] != "<unk>":
        return None
    last = _find_contiguous_unk_end(tg_intervals, tg_index)
    duration = tg_intervals[last][2] - tg_intervals[tg_index][1]
    if duration < _count_speakable(text_reading) * _MIN_SECONDS_PER_CHAR:
        return None
    end = last + 1
    while end < len(tg_intervals) and tg_intervals[end][0] == "<unk>":
        end += 1
    return tg_index, min(end + 1, len(tg_intervals))


def _trim_trailing_marks(text: str) -> str:
    """末尾の空白・括弧・引用符を除いた文字列を返す。"""
    end = len(text)
    while end > 0 and (text[end - 1].isspace() or text[end - 1] in _BOUNDARY_MARKS):
        end -= 1
    return text[:end]


def has_unclosed_formatting(text: str) -> bool:
    """
    テキストに未閉じの書式記法があるかどうかをチェックする。

    句読点区切りモードで、書式記法の途中で区切りが発生しないようにするために使用。

    Parameters
    ----------
    text : str
        チェック対象のテキスト

    Returns
    -------
    bool
        未閉じの書式記法がある場合はTrue
    """
    # ルビ記法を除去（ルビは必ず閉じているので）
    temp = RUBY_PATTERN.sub('', text)

    # 画像記法を除去（![alt](path) の [ が未閉じと誤判定されないように）
    temp = IMAGE_PATTERN.sub('', temp)

    # 読み替え記法を除去（2026-01-28追加）
    # CommonMarkで読み替え記法 [表示](+読み) を使用した場合、
    # この記法の [ が残ると「未閉じ」と誤判定され、
    # 句読点での区切りが機能しなくなる問題を修正。
    temp = READING_SUB_PATTERN.sub('', temp)

    # Underline記法を除去
    temp = UNDERLINE_PATTERN.sub('', temp)

    # Frame記法を除去
    temp = FRAME_PATTERN.sub('', temp)

    # Strong記法を除去
    temp = STRONG_PATTERN.sub('', temp)

    # 残っている [ があれば、書式記法が未閉じ
    # ただし、]{.underline} や ]{.frame} の一部である ] だけが残っている場合は除外
    if '[' in temp and ']{.underline}' not in temp and ']{.frame}' not in temp:
        return True

    # ** の数が奇数なら、Strong記法が未閉じ
    if temp.count('**') % 2 != 0:
        return True

    # ~ の数が奇数なら、Subscript記法 (~text~) が未閉じ
    if temp.count('~') % 2 != 0:
        return True

    # ^ の数が奇数なら、Superscript記法 (^text^) が未閉じ
    if temp.count('^') % 2 != 0:
        return True

    return False


def _process_underline_span(
    text: str,
    text_reading: str,
    reading_pos: int,
    tg_intervals: list[tuple[str, float, float]],
    tg_index: int,
    span_id: int,
    element_id_prefix: str,
    xhtml_path: str,
    audio_filename: str,
) -> tuple[str, str, int, int, int] | None:
    """
    現在位置が傍線記法の開始であれば、傍線全体を1つのspanとして処理する。

    傍線記法 [内容]{.underline} を検出し、内容全体を1つのspanにまとめる。
    複数のTextGridインターバルを消費し、clipBeginは最初、clipEndは最後の時刻を使用。

    Parameters
    ----------
    text : str
        元テキスト（書式記法を含む）。
    text_reading : str
        正規化された読みテキスト。
    reading_pos : int
        読みテキストでの現在位置。
    tg_intervals : list[tuple[str, float, float]]
        TextGridインターバルのリスト。
    tg_index : int
        現在のTextGridインデックス。
    span_id : int
        現在のspan ID。
    element_id_prefix : str
        要素IDのプレフィックス。
    xhtml_path : str
        XHTMLファイルの相対パス。
    audio_filename : str
        音声ファイルの相対パス。

    Returns
    -------
    tuple[str, str, int, int, int] | None
        傍線記法が見つかった場合:
        - span : 生成されたspan要素
        - smil_par : 生成されたSMIL par要素
        - next_span_id : 次のspan ID
        - next_tg_index : 次のTextGridインデックス
        - next_reading_pos : 次の読みテキスト位置
        傍線記法でない場合はNone。
    """
    # 現在の読みテキスト位置に対応する元テキスト位置を取得
    orig_pos = reading_pos_to_original(text, reading_pos)
    remaining_orig = text[orig_pos:]

    # 傍線記法のチェック
    underline_match = UNDERLINE_PATTERN.match(remaining_orig)
    if not underline_match:
        return None

    # 傍線の内容と読みテキスト長を取得
    underline_full = underline_match.group(0)  # [内容]{.underline}
    underline_inner = underline_match.group(1)  # 内容
    underline_reading = strip_formatting(underline_inner).lower()
    underline_reading_len = len(underline_reading)

    # 傍線の読みテキストに対応するTextGridインターバルを消費
    clip_begin: float | None = None
    clip_end: float = 0.0
    matched_reading_len = 0

    while tg_index < len(tg_intervals) and matched_reading_len < underline_reading_len:
        tg_word, tg_begin, tg_end = tg_intervals[tg_index]
        tg_word_normalized = normalize_text(tg_word).lower()

        # 空のインターバルや<unk>はスキップ
        if not tg_word_normalized or tg_word == "<unk>":
            if clip_begin is None:
                clip_begin = tg_begin
            clip_end = tg_end
            tg_index += 1
            continue

        # このTextGrid単語が傍線の読みテキストに含まれるかチェック
        remaining_underline_reading = underline_reading[matched_reading_len:]
        if remaining_underline_reading.startswith(tg_word_normalized):
            if clip_begin is None:
                clip_begin = tg_begin
            clip_end = tg_end
            matched_reading_len += len(tg_word_normalized)
            tg_index += 1
        else:
            # マッチしない場合、ループを抜ける
            break

    # spanを生成
    if clip_begin is not None:
        el_id = f"{element_id_prefix}{span_id:04d}"
        span = _generate_span_element(el_id, underline_full, is_xml=False)
        smil_par = _generate_smil_par(el_id, xhtml_path, audio_filename, clip_begin, clip_end)

        # 傍線の後の句読点も含める
        orig_end = orig_pos + len(underline_full)
        while orig_end < len(text) and text[orig_end] in PUNCTUATION:
            orig_end += 1
        punct_count = orig_end - (orig_pos + len(underline_full))

        next_reading_pos = reading_pos + underline_reading_len + punct_count
        return span, smil_par, span_id + 1, tg_index, next_reading_pos

    return None


def match_text_to_textgrid(
    text: str,
    tg_intervals: list[tuple[str, float, float]],
    tg_index: int,
    span_id: int,
    element_id_prefix: str,
    xhtml_path: str,
    audio_filename: str,
    is_xml: bool = False
) -> tuple[list[str], list[str], int, int]:
    """
    テキストをTextGridのインターバルにマッチングしてspanとSMILを生成する。

    元テキストの各単語をTextGridのタイミング情報とマッチングし、
    XHTML用のspan要素とSMIL用のpar要素を生成します。
    ルビ記法を含むテキストにも対応しています。

    Parameters
    ----------
    text : str
        マッチング対象のテキスト。ルビ記法 ``[漢字](-ふりがな)`` を含む場合があります。
    tg_intervals : list[tuple[str, float, float]]
        TextGridから抽出したインターバルのリスト。
        各要素は (単語, 開始時間, 終了時間) のタプル。
    tg_index : int
        処理を開始するtg_intervalsのインデックス。
    span_id : int
        span要素のID番号の開始値。
    element_id_prefix : str
        要素IDのプレフィックス。例: "w" → "w0001", "chapter1_w" → "chapter1_w0001"
    xhtml_path : str
        SMILから参照するXHTMLファイルの相対パス。例: "../text/content.xhtml"
    audio_filename : str
        SMILから参照する音声ファイルの相対パス。例: "../audio/audio.mp3"

    Returns
    -------
    tuple[list[str], list[str], int, int]
        - spans : list[str]
            生成されたspan要素のリスト。
        - smil_pars : list[str]
            生成されたSMIL par要素のリスト。
        - next_span_id : int
            次に使用すべきspan ID番号。
        - next_tg_index : int
            次に処理すべきtg_intervalsのインデックス。

    Notes
    -----
    マッチングアルゴリズム:
    1. テキストを正規化（ルビ→読み、全角→半角）してマッチング用テキストを作成
    2. TextGridの各単語を正規化してマッチング用テキストから検索
    3. マッチ位置を元テキストの位置に変換してspan要素を生成
    4. 単語の後の句読点は同じspanに含める

    <unk>トークンの処理:
    MFAが認識できなかった単語は<unk>として出力されます。
    連続する<unk>は次の認識済み単語までのテキストとしてまとめて処理されます。
    """
    spans: list[str] = []
    smil_pars: list[str] = []

    # テキスト全体の読みテキストを作成（XMLの場合はXHTMLタグを除去）
    if is_xml:
        text_reading: str = normalize_xhtml_text(text).lower()
        get_range_func = get_xhtml_original_range
        pos_to_orig_func = xhtml_reading_pos_to_original
    else:
        text_reading = normalize_text(text).lower()
        get_range_func = get_original_range
        pos_to_orig_func = reading_pos_to_original

    reading_pos: int = 0  # 読みテキストでの現在位置

    while reading_pos < len(text_reading) and tg_index < len(tg_intervals):
        # 傍線記法のチェック（テキストファイルの場合のみ）
        if not is_xml:
            underline_result = _process_underline_span(
                text, text_reading, reading_pos,
                tg_intervals, tg_index, span_id,
                element_id_prefix, xhtml_path, audio_filename
            )
            if underline_result:
                span, smil_par, span_id, tg_index, reading_pos = underline_result
                spans.append(span)
                smil_pars.append(smil_par)
                continue

        tg_word, clip_begin, clip_end = tg_intervals[tg_index]

        # 正規化してマッチング
        remaining = text_reading[reading_pos:]
        tg_word_normalized = normalize_text(tg_word).lower()

        # 空のインターバルはスキップ（テキスト消費なし）
        if not tg_word_normalized:
            tg_index += 1
            continue

        # <unk>の場合の特別処理
        if tg_word == "<unk>":
            spans_unk, smil_unk, span_id, tg_index, reading_pos = _process_unk_tokens(
                text, text_reading, reading_pos,
                tg_intervals, tg_index, clip_begin, clip_end,
                span_id, element_id_prefix, xhtml_path, audio_filename,
                is_xml=is_xml
            )
            spans.extend(spans_unk)
            smil_pars.extend(smil_unk)
            continue

        idx = remaining.find(tg_word_normalized)

        if idx != -1:
            # マッチ位置より前にテキストがあれば、spanなしで追加
            if idx > 0:
                orig_skip_start, orig_skip_end = get_range_func(text, reading_pos, idx)
                skipped_text = text[orig_skip_start:orig_skip_end]
                if skipped_text.strip():
                    if is_xml:
                        spans.append(skipped_text)
                    else:
                        spans.append(escape_with_formatting(skipped_text))

            # マッチした単語の元テキストでの範囲を計算
            word_reading_start = reading_pos + idx
            word_reading_len = len(tg_word_normalized)
            orig_word_start, orig_word_end = get_range_func(text, word_reading_start, word_reading_len)

            # 単語の後に続く句読点と空白を取得（元テキストで）
            # 【修正 2026-02-08】全角スペース・半角スペースも含める
            end_pos = orig_word_end
            while end_pos < len(text) and (text[end_pos] in PUNCTUATION or text[end_pos] in ' \t　'):
                end_pos += 1

            # spanに含めるテキスト（単語＋句読点＋空白）
            span_text = text[orig_word_start:end_pos]

            el_id = f"{element_id_prefix}{span_id:04d}"
            spans.append(_generate_span_element(el_id, span_text, is_xml))
            smil_pars.append(_generate_smil_par(el_id, xhtml_path, audio_filename, clip_begin, clip_end))

            span_id += 1
            # 読みテキストでの位置を更新（句読点も含めて）
            punct_count = end_pos - orig_word_end
            reading_pos = word_reading_start + word_reading_len + punct_count
            tg_index += 1
        else:
            # マッチしない場合、次のTextGrid単語を先読みしてスキップ範囲を決定
            next_reading_match_pos = _find_next_match_position(
                remaining, reading_pos, tg_intervals, tg_index
            )

            # 次のマッチが見つかった場合、その手前までを音声付きspanとして追加
            # 【修正】元は音声なしでテキストのみ追加していたが、音声付きに変更
            if next_reading_match_pos != -1 and next_reading_match_pos > reading_pos:
                orig_skip_start, orig_skip_end = get_range_func(
                    text, reading_pos, next_reading_match_pos - reading_pos
                )
                skipped_text = text[orig_skip_start:orig_skip_end]
                if skipped_text.strip():
                    # 現在のtg_intervalの音声を使用してspan生成
                    el_id = f"{element_id_prefix}{span_id:04d}"
                    spans.append(_generate_span_element(el_id, skipped_text, is_xml))
                    smil_pars.append(_generate_smil_par(
                        el_id, xhtml_path, audio_filename, clip_begin, clip_end
                    ))
                    span_id += 1
                reading_pos = next_reading_match_pos
                tg_index += 1
            else:
                # 現在のテキスト内に今後のマッチがない場合
                # 【修正】残りテキストがあれば、音声付きspanを生成してからループを抜ける
                # 元のコード: break
                if reading_pos < len(text_reading) and tg_index < len(tg_intervals):
                    orig_start = pos_to_orig_func(text, reading_pos)
                    orig_start = _adjust_orig_start_for_bracket(text, orig_start)
                    remaining_text = text[orig_start:]
                    if remaining_text.strip():
                        # 残りテキストに対応する音声範囲を推定
                        # 現在のtg_intervalのclip_beginから、数個先のclip_endまで
                        remaining_clip_begin = clip_begin
                        # 残りのtg_intervalsから終了時間を取得（最大5個先まで）
                        end_idx = min(tg_index + 5, len(tg_intervals) - 1)
                        remaining_clip_end = tg_intervals[end_idx][2]

                        el_id = f"{element_id_prefix}{span_id:04d}"
                        spans.append(_generate_span_element(el_id, remaining_text, is_xml))
                        smil_pars.append(_generate_smil_par(
                            el_id, xhtml_path, audio_filename,
                            remaining_clip_begin, remaining_clip_end
                        ))
                        span_id += 1
                        tg_index = end_idx + 1
                break

    # テキストの残りがあれば音声付きspanとして追加
    # 【修正】元は最後のspanにテキストを追加するだけだったが、音声同期も追加
    if reading_pos < len(text_reading):
        orig_start = pos_to_orig_func(text, reading_pos)
        orig_start = _adjust_orig_start_for_bracket(text, orig_start)
        remaining_text = text[orig_start:]
        if remaining_text.strip():
            if smil_pars:
                # 最後のSMILから終了時間を取得し、残りテキストに対応する音声範囲を推定
                # 最後のSMILのclipEndを延長するか、tg_indexから数個先のclip_endを使用
                if tg_index < len(tg_intervals):
                    # まだtg_intervalsが残っている場合
                    end_idx = min(tg_index + 5, len(tg_intervals) - 1)
                    remaining_clip_begin = tg_intervals[tg_index][1]
                    remaining_clip_end = tg_intervals[end_idx][2]
                else:
                    # tg_intervalsの終端に達している場合、最後のintervalを使用
                    remaining_clip_begin = tg_intervals[-1][1]
                    remaining_clip_end = tg_intervals[-1][2]

                el_id = f"{element_id_prefix}{span_id:04d}"
                spans.append(_generate_span_element(el_id, remaining_text, is_xml))
                smil_pars.append(_generate_smil_par(
                    el_id, xhtml_path, audio_filename,
                    remaining_clip_begin, remaining_clip_end
                ))
                span_id += 1
            else:
                # smil_parsが空の場合は音声なしで追加（フォールバック）
                if is_xml:
                    spans.append(remaining_text)
                else:
                    spans.append(escape_with_formatting(remaining_text))
    else:
        # 読みテキストは全て消費されたが、元テキストの末尾に発音されない文字（括弧など）が残っている可能性
        # 【修正 2026-02-08】句読点単位モードと同様に、元テキストの末尾までをチェック
        orig_start = pos_to_orig_func(text, len(text_reading))
        orig_start = _adjust_orig_start_for_bracket(text, orig_start)
        remaining_text = text[orig_start:]
        if remaining_text.strip():
            # 発音されない記号のみなので、テキストのみ追加（音声なし）
            if is_xml:
                spans.append(remaining_text)
            else:
                spans.append(escape_with_formatting(remaining_text))

    return spans, smil_pars, span_id, tg_index


def match_text_to_textgrid_punctuation(
    text: str,
    tg_intervals: list[tuple[str, float, float]],
    tg_index: int,
    span_id: int,
    element_id_prefix: str,
    xhtml_path: str,
    audio_filename: str,
    is_xml: bool = False,
    next_paragraph: str | None = None
) -> tuple[list[str], list[str], int, int]:
    """
    句読点単位でテキストをTextGridにマッチングしてspanとSMILを生成する。

    「。」または「、」までの複数単語を1つのspanにグループ化し、
    clipBeginは最初の単語の開始時間、clipEndは最後の単語の終了時間とします。

    Parameters
    ----------
    text : str
        マッチング対象のテキスト。ルビ記法を含む場合があります。
    tg_intervals : list[tuple[str, float, float]]
        TextGridから抽出したインターバルのリスト。
    tg_index : int
        処理を開始するtg_intervalsのインデックス。
    span_id : int
        span要素のID番号の開始値。
    element_id_prefix : str
        要素IDのプレフィックス。
    xhtml_path : str
        SMILから参照するXHTMLファイルの相対パス。
    audio_filename : str
        SMILから参照する音声ファイルの相対パス。
    next_paragraph : str | None
        次の段落。段落末尾の<unk>がどちらの段落の発話かを判断するために使用する。

    Returns
    -------
    tuple[list[str], list[str], int, int]
        - spans : 生成されたspan要素のリスト
        - smil_pars : 生成されたSMIL par要素のリスト
        - next_span_id : 次に使用すべきspan ID番号
        - next_tg_index : 次に処理すべきtg_intervalsのインデックス
    """
    spans: list[str] = []
    smil_pars: list[str] = []

    # XMLの場合はXHTMLタグを除去した関数を使用
    if is_xml:
        text_reading: str = normalize_xhtml_text(text).lower()
        get_range_func = get_xhtml_original_range
        pos_to_orig_func = xhtml_reading_pos_to_original
    else:
        text_reading = normalize_text(text).lower()
        get_range_func = get_original_range
        pos_to_orig_func = reading_pos_to_original

    reading_pos: int = 0
    next_text = _normalize_next_text(next_paragraph, is_xml)

    # グループ用の状態変数
    group_orig_start: int = 0
    group_clip_begin: float | None = None
    group_clip_end: float = 0.0

    def _unread_start() -> int:
        """まだ照合していないテキストの、元テキストでの開始位置を返す。"""
        if reading_pos == 0:
            return 0  # 段落先頭の書式記法（**等）を落とさない
        return _adjust_orig_start_for_bracket(text, pos_to_orig_func(text, reading_pos))

    def _flush_group(orig_end: int) -> None:
        """現在のグループをspanとして出力する。"""
        nonlocal span_id, group_orig_start, group_clip_begin, group_clip_end

        if group_clip_begin is not None and orig_end > group_orig_start:
            group_text = text[group_orig_start:orig_end]
            if group_text.strip():
                el_id = f"{element_id_prefix}{span_id:04d}"
                spans.append(_generate_span_element(el_id, group_text, is_xml))
                smil_pars.append(_generate_smil_par(el_id, xhtml_path, audio_filename, group_clip_begin, group_clip_end))
                span_id += 1

        # グループをリセット
        group_clip_begin = None

    while reading_pos < len(text_reading) and tg_index < len(tg_intervals):
        tg_word, clip_begin, clip_end = tg_intervals[tg_index]

        # 正規化してマッチング
        remaining = text_reading[reading_pos:]
        # 残りが句読点や括弧だけなら、以降のトークンは次の段落の発話なので取り込まない
        if not _normalize_for_matching(remaining):
            break
        tg_word_normalized = normalize_text(tg_word).lower()

        # 空のインターバルはスキップ（テキスト消費なし）
        if not tg_word_normalized:
            tg_index += 1
            continue

        # <unk>の場合の特別処理
        if tg_word == "<unk>":
            # 連続する<unk>の最後のタイミングを取得
            unk_end_time = clip_end
            next_known_idx = tg_index + 1
            while next_known_idx < len(tg_intervals):
                if tg_intervals[next_known_idx][0] != "<unk>":
                    break
                unk_end_time = tg_intervals[next_known_idx][2]
                next_known_idx += 1

            # 次の認識済み単語を探す
            if next_known_idx < len(tg_intervals):
                next_known_word = normalize_text(tg_intervals[next_known_idx][0]).lower()
                next_word_pos = _find_token_position(
                    remaining, next_known_word, tg_intervals, next_known_idx, min_gap=1
                )
                if next_word_pos == -1:
                    # 確認できる位置がない場合は、最初に現れる位置を使う
                    next_word_pos = remaining.find(next_known_word)
                if next_word_pos > 0:
                    # 現在位置から次の単語までのテキストを処理
                    orig_start, orig_end = get_range_func(text, reading_pos, next_word_pos)
                    unk_text = text[orig_start:orig_end]

                    # グループ開始時刻を記録
                    if group_clip_begin is None:
                        group_clip_begin = clip_begin
                        group_orig_start = orig_start

                    group_clip_end = unk_end_time
                    reading_pos += next_word_pos

                    # 区切り文字の後に空白や括弧が続く場合（例: 「。」と」の「」」）は、
                    # 区切り文字までをこのグループとし、残りは次のグループに回す
                    trimmed = _trim_trailing_marks(unk_text)
                    if trimmed and trimmed[-1] in SENTENCE_DELIMITERS:
                        tail = unk_text[len(trimmed):]
                        reading_pos -= len(TextNormalizer.to_reading(tail))
                        unk_text = trimmed
                        orig_end = orig_start + len(trimmed)

                    # 区切り文字で終わっているかチェック
                    # ただし、未閉じの書式記法がある場合は区切らない（XMLは除く）
                    # また、]{.frame}や]{.underline}内の'.'は区切り文字として扱わない
                    if unk_text and unk_text[-1] in SENTENCE_DELIMITERS and not (
                        unk_text[-1] == '.' and len(unk_text) >= 2 and unk_text[-2] == '{'
                    ):
                        group_text = text[group_orig_start:orig_end]
                        if is_xml or not has_unclosed_formatting(group_text):
                            _flush_group(orig_end)
                    # 連続する全角スペースがある場合も区切る（選択肢グループ間の区切り）
                    # 例: ①　a－毛織物　b－綿織物　c－原綿　　　②　a－毛織物　...
                    # 「　　　」で区切ることで各選択肢グループに個別のタイミングを付与
                    elif not is_xml and unk_text and '\u3000\u3000' in unk_text:
                        group_text = text[group_orig_start:orig_end]
                        if not has_unclosed_formatting(group_text):
                            # 次の認識済み単語の開始時刻でclipEndを設定（連続タイミング）
                            group_clip_end = tg_intervals[next_known_idx][1]
                            _flush_group(orig_end)
                elif next_word_pos == -1:
                    # 次の認識済み単語がこの段落内に存在しない場合
                    # 残りのテキスト全体を処理して終了
                    # ただし、この段落の発話とみなせる<unk>だけを消費（以降は次の段落用に残す）
                    # 語尾が切れないよう、次のトークンの開始時間までを区間とする。
                    # 次の段落も<unk>で始まる場合（項番号の「2」等）があるため、
                    # 次の認識済み単語ではなく、この段落の最後の<unk>の直後のトークンで止める
                    last_unk_idx = _find_trailing_unk_end(tg_intervals, tg_index, next_text)
                    orig_start = _unread_start()
                    if group_clip_begin is None:
                        group_clip_begin = clip_begin
                        group_orig_start = orig_start
                    group_clip_end = tg_intervals[last_unk_idx + 1][1]
                    # 段落末尾までをグループに含めて終了
                    _flush_group(len(text))
                    reading_pos = len(text_reading)
                    # 区間に含めた<unk>だけを消費（残りは次の段落用）
                    tg_index = last_unk_idx + 1
                    continue
            else:
                # TextGrid終端の場合、残りのテキスト全体を処理して終了
                orig_start = _unread_start()
                if group_clip_begin is None:
                    group_clip_begin = clip_begin
                    group_orig_start = orig_start
                group_clip_end = unk_end_time  # 連続する<unk>の最後のタイミングを使用
                # 段落末尾までをグループに含めて終了
                _flush_group(len(text))
                reading_pos = len(text_reading)
                tg_index = next_known_idx
                continue

            tg_index = next_known_idx
            continue

        idx = _find_token_position(remaining, tg_word_normalized, tg_intervals, tg_index)

        if idx != -1:
            # マッチした単語の元テキストでの範囲を計算
            word_reading_start = reading_pos + idx
            word_reading_len = len(tg_word_normalized)
            orig_word_start, orig_word_end = get_range_func(text, word_reading_start, word_reading_len)

            # マッチ前にスキップテキストがある場合の処理
            if idx > 0 and group_clip_begin is None:
                orig_skip_start, orig_skip_end = get_range_func(text, reading_pos, idx)
                skipped_text = text[orig_skip_start:orig_skip_end]

                # スキップテキスト内の最後の区切り文字の位置を探す
                # ただし、]{.frame}や]{.underline}内の'.'は区切り文字として扱わない
                last_delim_idx = -1
                for i, ch in enumerate(skipped_text):
                    if ch in SENTENCE_DELIMITERS:
                        if ch == '.' and i > 0 and skipped_text[i - 1] == '{':
                            continue  # ]{.frame}や]{.underline}の一部
                        # 書式記法の途中（画像記法の先頭の'!'やファイル名の'.'等）では区切らない
                        if not is_xml and (
                            _starts_image(text, orig_skip_start + i)
                            or has_unclosed_formatting(skipped_text[:i + 1])
                        ):
                            continue
                        last_delim_idx = i

                if last_delim_idx != -1:
                    # 区切り文字までの部分を別のspan（タイミングなし）として出力
                    untimed_text = skipped_text[:last_delim_idx + 1]
                    if untimed_text.strip():
                        if is_xml:
                            spans.append(untimed_text)
                        else:
                            spans.append(escape_with_formatting(untimed_text))
                    # 区切り文字の後からグループを開始
                    remaining_skip = skipped_text[last_delim_idx + 1:]
                    if remaining_skip.strip():
                        # 残りのスキップテキストがある場合、それをグループの開始とする
                        group_orig_start = orig_skip_start + last_delim_idx + 1
                    else:
                        # 残りがない場合、マッチした単語からグループを開始
                        group_orig_start = orig_word_start
                else:
                    # 区切り文字がない場合、スキップテキスト全体をグループの開始とする
                    group_orig_start = orig_skip_start

                group_clip_begin = clip_begin
            elif group_clip_begin is None:
                # スキップテキストがない場合
                group_clip_begin = clip_begin
                group_orig_start = orig_word_start

            # 単語の後に続く句読点を取得（元テキストで）
            # ただし、]{.frame}や]{.underline}内の'.'は句読点として扱わない
            end_pos = orig_word_end
            while end_pos < len(text) and text[end_pos] in PUNCTUATION:
                if text[end_pos] == '.' and end_pos > 0 and text[end_pos - 1] == '{':
                    break  # ]{.frame}や]{.underline}の一部
                if _starts_image(text, end_pos):
                    break  # 画像記法の先頭の'!'
                end_pos += 1

            # 閉じ括弧を挟んで句読点が続く場合（例: 「斜陽」、）も取り込む
            end_pos = _extend_over_closing_brackets(text, end_pos)

            group_clip_end = clip_end

            # 読みテキストでの位置を更新（句読点も含めて）
            # 括弧は読みテキストで除去または空白化されるため、読みの長さで数える
            punct_count = len(TextNormalizer.to_reading(text[orig_word_end:end_pos]))
            reading_pos = word_reading_start + word_reading_len + punct_count
            tg_index += 1

            # 区切り文字（。、）で終わっているかチェック
            # ただし、未閉じの書式記法がある場合は区切らない（XMLは除く）
            # また、]{.frame}や]{.underline}内の'.'は区切り文字として扱わない
            if end_pos > orig_word_start and text[end_pos - 1] in SENTENCE_DELIMITERS and not (
                text[end_pos - 1] == '.' and end_pos >= 2 and text[end_pos - 2] == '{'
            ):
                group_text = text[group_orig_start:end_pos]
                if is_xml or not has_unclosed_formatting(group_text):
                    _flush_group(end_pos)
        else:
            # マッチしない場合、次のTextGrid単語を先読みしてスキップ範囲を決定
            next_reading_match_pos = _find_next_match_position(
                remaining, reading_pos, tg_intervals, tg_index
            )

            if next_reading_match_pos != -1 and next_reading_match_pos > reading_pos:
                # 次のマッチが見つかった場合、その手前までのテキストを処理
                skip_len = next_reading_match_pos - reading_pos
                orig_skip_start, orig_skip_end = get_range_func(text, reading_pos, skip_len)
                skipped_text = text[orig_skip_start:orig_skip_end]

                # スキップテキストは、照合できなかったトークンが読み上げている部分とみなし、
                # その発話区間ごとグループに含める（span外に残すとハイライトされない）
                if group_clip_begin is None and skipped_text.strip():
                    group_clip_begin = clip_begin
                    group_orig_start = orig_skip_start
                if group_clip_begin is not None:
                    group_clip_end = clip_end

                reading_pos = next_reading_match_pos
                tg_index += 1

                # スキップテキストが区切り文字で終わっていればグループを閉じる
                skipped_body = skipped_text.rstrip()
                if skipped_body and skipped_body[-1] in SENTENCE_DELIMITERS and not skipped_body.endswith('{.'):
                    group_end = orig_skip_start + len(skipped_body)
                    if is_xml or not has_unclosed_formatting(text[group_orig_start:group_end]):
                        _flush_group(group_end)
            elif next_reading_match_pos == reading_pos:
                # 後続のトークンが現在位置で一致する場合、現在のトークンは余分なので読み飛ばす
                if group_clip_begin is not None:
                    group_clip_end = clip_end
                tg_index += 1
            else:
                # 現在のテキスト内に今後のマッチがない場合、ループを抜ける
                # （次のTextGrid単語は次の段落に属する）
                break

    # 段落末尾：残りのグループをフラッシュ
    # 残りテキストも含めて段落末尾までをspanに含める
    if group_clip_begin is not None:
        # 段落末尾までを含める（残りテキストもspanに含める）
        _flush_group(len(text))
    elif reading_pos < len(text_reading):
        # グループが開始されていない場合、残りテキストを処理
        orig_start = _unread_start()
        remaining_text = text[orig_start:]
        # 残りテキストの読みを正規化して、読み上げられる内容があるか確認
        remaining_reading = normalize_text(remaining_text).strip() if not is_xml else normalize_xhtml_text(remaining_text).strip()
        # 読み上げ可能な文字（ひらがな、カタカナ、漢字、英数字）が含まれるかチェック
        import re
        has_speakable = bool(re.search(r'[\u3040-\u309F\u30A0-\u30FF\u4E00-\u9FFF\u3400-\u4DBFa-zA-Z0-9]', remaining_reading))

        if remaining_text.strip():
            if has_speakable:
                # 読み上げられる内容がある場合、音声付きspanとして追加
                if tg_index < len(tg_intervals):
                    end_idx = min(tg_index + 5, len(tg_intervals) - 1)
                    remaining_clip_begin = tg_intervals[tg_index][1]
                    remaining_clip_end = tg_intervals[end_idx][2]
                elif len(tg_intervals) > 0:
                    # tg_intervalsの終端に達している場合、最後のintervalを使用
                    remaining_clip_begin = tg_intervals[-1][1]
                    remaining_clip_end = tg_intervals[-1][2]
                else:
                    remaining_clip_begin = 0.0
                    remaining_clip_end = 0.0

                el_id = f"{element_id_prefix}{span_id:04d}"
                spans.append(_generate_span_element(el_id, remaining_text, is_xml))
                smil_pars.append(_generate_smil_par(
                    el_id, xhtml_path, audio_filename,
                    remaining_clip_begin, remaining_clip_end
                ))
                span_id += 1
            else:
                # 記号のみ（読み上げられない）の場合、テキストのみ追加（音声なし）
                if is_xml:
                    spans.append(remaining_text)
                else:
                    spans.append(escape_with_formatting(remaining_text))
    else:
        # 読みテキストは全て消費されたが、元テキストの末尾に発音されない文字（括弧など）が残っている可能性
        # to_reading()で（）が除去されるため、元テキスト末尾の）等がここで処理される
        orig_start = pos_to_orig_func(text, len(text_reading))
        orig_start = _adjust_orig_start_for_bracket(text, orig_start)
        remaining_text = text[orig_start:]
        if remaining_text.strip():
            # 発音されない記号のみなので、テキストのみ追加（音声なし）
            if is_xml:
                spans.append(remaining_text)
            else:
                spans.append(escape_with_formatting(remaining_text))

    return spans, smil_pars, span_id, tg_index


def _process_unk_tokens(
    text: str,
    text_reading: str,
    reading_pos: int,
    tg_intervals: list[tuple[str, float, float]],
    tg_index: int,
    clip_begin: float,
    clip_end: float,
    span_id: int,
    element_id_prefix: str,
    xhtml_path: str,
    audio_filename: str,
    is_xml: bool = False
) -> tuple[list[str], list[str], int, int, int]:
    """
    連続する<unk>トークンを処理する。

    MFAが認識できなかった単語（<unk>）を処理します。
    連続する<unk>は次の認識済み単語までのテキストとしてまとめて
    1つのspan要素に変換されます。

    Parameters
    ----------
    text : str
        元テキスト。
    text_reading : str
        正規化された読みテキスト。
    reading_pos : int
        読みテキストでの現在位置。
    tg_intervals : list[tuple[str, float, float]]
        TextGridインターバルのリスト。
    tg_index : int
        現在の<unk>トークンのインデックス。
    clip_begin : float
        <unk>の開始時間。
    clip_end : float
        <unk>の終了時間。
    span_id : int
        現在のspan ID番号。
    element_id_prefix : str
        要素IDのプレフィックス。
    xhtml_path : str
        XHTMLファイルの相対パス。
    audio_filename : str
        音声ファイルの相対パス。

    Returns
    -------
    tuple[list[str], list[str], int, int, int]
        - spans : 生成されたspan要素のリスト
        - smil_pars : 生成されたSMIL par要素のリスト
        - next_span_id : 次のspan ID番号
        - next_tg_index : 次のTextGridインデックス
        - next_reading_pos : 次の読みテキスト位置
    """
    spans: list[str] = []
    smil_pars: list[str] = []

    # 位置変換関数の選択
    if is_xml:
        get_range_func = get_xhtml_original_range
        pos_to_orig_func = xhtml_reading_pos_to_original
    else:
        get_range_func = get_original_range
        pos_to_orig_func = reading_pos_to_original

    # 連続する<unk>の最後のタイミングを取得
    unk_end_time = clip_end
    next_known_idx = tg_index + 1
    while next_known_idx < len(tg_intervals):
        if tg_intervals[next_known_idx][0] != "<unk>":
            break
        unk_end_time = tg_intervals[next_known_idx][2]  # maxTime
        next_known_idx += 1

    remaining = text_reading[reading_pos:]

    # 次の認識済み単語を読みテキストから探す
    if next_known_idx < len(tg_intervals):
        next_known_word = normalize_text(tg_intervals[next_known_idx][0]).lower()
        next_word_pos = remaining.find(next_known_word)
        if next_word_pos > 0:
            # 現在位置から次の単語までのテキストを<unk>のタイミングでspan化
            orig_start, orig_end = get_range_func(text, reading_pos, next_word_pos)
            unk_text = text[orig_start:orig_end]
            if unk_text.strip():
                el_id = f"{element_id_prefix}{span_id:04d}"
                spans.append(_generate_span_element(el_id, unk_text, is_xml))
                smil_pars.append(_generate_smil_par(el_id, xhtml_path, audio_filename, clip_begin, unk_end_time))
                span_id += 1
            reading_pos += next_word_pos
        elif next_word_pos == -1:
            # 次の認識済み単語が現在のテキスト内にない場合、残り全体をspan化
            # ただし、1つの<unk>トークンのみ消費（次の段落用に残す）
            orig_start = pos_to_orig_func(text, reading_pos)
            orig_start = _adjust_orig_start_for_bracket(text, orig_start)
            unk_text = text[orig_start:]
            if unk_text.strip():
                el_id = f"{element_id_prefix}{span_id:04d}"
                spans.append(_generate_span_element(el_id, unk_text, is_xml))
                # この段落には最初の<unk>のタイミングのみを使用
                smil_pars.append(_generate_smil_par(el_id, xhtml_path, audio_filename, clip_begin, clip_end))
                span_id += 1
            reading_pos = len(text_reading)
            # 重要: 1つの<unk>のみ消費。next_known_idxではなくtg_index+1を返す
            return spans, smil_pars, span_id, tg_index + 1, reading_pos
        # next_word_pos == 0 の場合: 次の認識済み単語がremaining先頭にあるので、
        # <unk>は現在のテキスト内に対応する部分がない。何もしない。
    else:
        # 残りのTextGrid全て<unk>の場合、残りテキスト全体をspan化
        orig_start = pos_to_orig_func(text, reading_pos)
        orig_start = _adjust_orig_start_for_bracket(text, orig_start)
        unk_text = text[orig_start:]
        if unk_text.strip():
            el_id = f"{element_id_prefix}{span_id:04d}"
            spans.append(_generate_span_element(el_id, unk_text, is_xml))
            smil_pars.append(_generate_smil_par(el_id, xhtml_path, audio_filename, clip_begin, unk_end_time))
            span_id += 1
        reading_pos = len(text_reading)

    return spans, smil_pars, span_id, next_known_idx, reading_pos


def _resync_tg_index(
    paragraph: str,
    tg_intervals: list[tuple[str, float, float]],
    tg_index: int,
    is_xml: bool = False,
    max_backward_search: int = 50,
    max_forward_search: int = 150  # 前方検索も制限（遠くの同名単語への誤ジャンプ防止）
) -> int:
    """
    段落の最初の単語に基づいて tg_index を再同期する。

    tg_indexが遅れている場合は前方検索、進みすぎている場合は後方検索を行い、
    最も適切な位置を見つける。

    Parameters
    ----------
    paragraph : str
        処理対象の段落テキスト。
    tg_intervals : list[tuple[str, float, float]]
        TextGridインターバルのリスト。
    tg_index : int
        現在のTextGridインデックス。
    is_xml : bool
        入力がXMLの場合True。
    max_backward_search : int
        後方検索の最大範囲（エントリ数）。デフォルトは50。
    max_forward_search : int
        前方検索の最大範囲（エントリ数）。デフォルトは150。

    Returns
    -------
    int
        調整後のtg_index。マッチが見つからない場合は元のtg_indexを返す。
    """
    # 段落を正規化して最初の単語を抽出
    if is_xml:
        text_reading = normalize_xhtml_text(paragraph).lower()
    else:
        text_reading = normalize_text(paragraph).lower()

    if not text_reading.strip():
        return tg_index

    # 先頭の空白と記号（◇・●■□▪▸►や、引用符「»」「“」、括弧など）を除去
    # これらの記号はTextGridには含まれないため、残すと正しい位置でも不一致とみなされ、
    # 離れた位置へ誤って同期してしまう
    text_reading = _LEADING_SYMBOLS_RE.sub('', text_reading)

    if not text_reading.strip():
        return tg_index

    # 現在のtg_indexが既にマッチしているかチェック
    if tg_index < len(tg_intervals):
        current_word = normalize_text(tg_intervals[tg_index][0]).lower()
        if current_word and text_reading.startswith(current_word):
            return tg_index  # 既に正しい位置

    def _score_match(start_idx: int, distance_from_current: int) -> int:
        """指定位置からのマッチスコアを計算（距離ペナルティ付き）"""
        tg_word = tg_intervals[start_idx][0]

        # <unk>の場合、後続の単語でマッチングを試みる
        # 修正（2026-01-28）: 連続マッチを考慮してスコアを計算
        # 問題: 58行目「２　国は、すべての...」を処理する際、<unk>の後の「すべて」が
        # 57行目の<unk>([1439])の後にも存在するため、誤った位置にマッチしていた。
        # 正しい位置[1456]では「国」→「は」→「すべて」と連続マッチするため、
        # 連続マッチ数を考慮することで正しい位置を選択できるようにする。
        if tg_word == "<unk>":
            # <unk>の後の最初の認識済み単語を探す
            first_match_idx = -1
            first_known = True
            for k in range(start_idx + 1, min(start_idx + 5, len(tg_intervals))):
                next_tg_word = tg_intervals[k][0]
                if next_tg_word and next_tg_word != "<unk>":
                    next_word_normalized = normalize_text(next_tg_word).lower()
                    # 段落がこの単語から始まるなら、<unk>は前の段落の末尾なので候補にしない
                    # （現在位置の<unk>は、飛ばすと再生されなくなるので除く）
                    if (
                        first_known and start_idx != tg_index
                        and next_word_normalized and text_reading.startswith(next_word_normalized)
                    ):
                        return 0
                    first_known = False
                    # テキストの先頭付近（最初の10文字以内）にこの単語があるか
                    pos = text_reading[:20].find(next_word_normalized)
                    if pos != -1 and pos < 10:
                        first_match_idx = k
                        break

            if first_match_idx == -1:
                return 0

            # 連続マッチをチェックしてスコアを計算（通常の単語と同様の処理）
            first_word = tg_intervals[first_match_idx][0]
            first_word_normalized = normalize_text(first_word).lower()
            score = len(first_word_normalized)
            text_pos = text_reading.find(first_word_normalized)
            if text_pos == -1:
                return 0
            text_pos += len(first_word_normalized)

            # 後続の単語もチェック
            for j in range(first_match_idx + 1, min(first_match_idx + 8, len(tg_intervals))):
                next_word = tg_intervals[j][0]
                if not next_word or next_word == "<unk>":
                    continue
                next_word_normalized = normalize_text(next_word).lower()
                if not next_word_normalized:
                    continue
                remaining = text_reading[text_pos:text_pos + 30]
                pos = remaining.find(next_word_normalized)
                if pos != -1 and pos < 8:
                    score += len(next_word_normalized)
                    text_pos += pos + len(next_word_normalized)
                else:
                    break

            distance_penalty = max(0.1, 1.0 - (distance_from_current / 1000))
            return int(score * distance_penalty)

        if not tg_word:
            return 0
        tg_word_normalized = normalize_text(tg_word).lower()
        if not tg_word_normalized or not text_reading.startswith(tg_word_normalized):
            return 0

        score = len(tg_word_normalized)
        text_pos = len(tg_word_normalized)

        # 後続の単語もチェック（より多くの単語をチェックして精度向上）
        for j in range(start_idx + 1, min(start_idx + 8, len(tg_intervals))):
            next_word = tg_intervals[j][0]
            if not next_word or next_word == "<unk>":
                continue
            next_word_normalized = normalize_text(next_word).lower()
            if not next_word_normalized:
                continue
            remaining = text_reading[text_pos:text_pos + 30]
            pos = remaining.find(next_word_normalized)
            if pos != -1 and pos < 8:
                score += len(next_word_normalized)
                text_pos += pos + len(next_word_normalized)
            else:
                break

        # 距離ペナルティ：現在位置から遠いほどスコアを減らす
        # ただし、ペナルティは緩やかに（1000インターバルで0になる）
        # taimon2のような遠いジャンプを防ぎつつ、通常の処理に影響を与えない
        distance_penalty = max(0.1, 1.0 - (distance_from_current / 1000))
        return int(score * distance_penalty)

    best_match_idx = tg_index
    best_match_score = 0

    # 現在位置の開始時刻を取得（時間整合性チェック用）
    current_start_time = tg_intervals[tg_index][1] if tg_index < len(tg_intervals) else 0.0

    # 1. 後方検索（tg_indexが進みすぎている場合に対応）
    # 注意: 後方検索で見つかった位置の終了時刻が現在位置の開始時刻より前の場合のみ採用
    # これにより、時間の逆行を防ぐ
    #
    # 問題の背景（2026-01-28）:
    # 段落の先頭が<unk>（例: 「２」「３」などMFAが認識できない文字）の場合、
    # _resync_tg_indexは最初の認識可能な単語を探す。
    # しかし、その単語が前の段落にも存在する場合（例: 「国は」が複数段落に出現）、
    # 後方検索が前の段落の位置にジャンプしてしまい、SMILのタイミングが逆行する問題が発生。
    # 例: kenpou.txtの54-55行目、119-122行目で発生。
    # 時間整合性チェックを追加することで、この問題を防ぐ。
    #
    # 注意（2026-01-31）:
    # 段落先頭の数字（２、３、４など）がMFAで<unk>になる問題は、
    # コンテンツ側で [４](+よん) のように読み替え記法を使用するか、
    # TTS辞書に登録することで対応するのが望ましい。
    backward_start = max(0, tg_index - max_backward_search)
    forward_end = min(tg_index + max_forward_search, len(tg_intervals))
    resync_range = _find_resync_range(text_reading, tg_intervals, tg_index)
    if resync_range:
        backward_start, forward_end = resync_range
    for i in range(backward_start, tg_index):
        # 時間整合性チェック: 候補位置の終了時刻が現在位置の開始時刻より前であること
        candidate_end_time = tg_intervals[i][2]
        if candidate_end_time > current_start_time:
            # 時間が逆行するため、この候補はスキップ
            continue

        distance = tg_index - i
        score = _score_match(i, distance)
        if score > best_match_score:
            best_match_score = score
            best_match_idx = i

    # 2. 前方検索（tg_indexが遅れている場合に対応）- 範囲を制限
    for i in range(tg_index, forward_end):
        distance = i - tg_index
        score = _score_match(i, distance)
        if score > best_match_score:
            best_match_score = score
            best_match_idx = i
            # 十分に高いスコアが見つかったら早期終了
            if score >= 15:
                break

    return best_match_idx


def _count_speakable(text: str) -> int:
    """読み上げられる文字（文字・数字）の数を返す。空白・記号は数えない。"""
    return sum(1 for ch in text if ch.isalnum())


def _is_latin_letter(ch: str) -> bool:
    """ラテン文字（ウムラウト等を含む）かどうか。"""
    return ch.isalpha() and ch < "\u0250"


def _find_token_position(
    remaining: str,
    word: str,
    tg_intervals: list[tuple[str, float, float]],
    tg_index: int,
    min_gap: int = 0,
) -> int:
    """
    トークンの本文中の位置を、離れた同じ文字列への誤一致を避けて探す。

    単純なfind()では、本来の位置で一致しなかったトークンが先の同じ文字列
    （「に」や "a" 等）に飛び、間の本文を読み飛ばしてしまう。そこで:
    - ラテン文字の単語の途中には一致させない（"to" と "tomorrow" 等）
    - 本文を読み飛ばす場合は、次のトークンも直後で一致することを確かめる

    Parameters
    ----------
    remaining : str
        現在位置以降の読みテキスト。
    word : str
        正規化済みのトークン。
    tg_intervals : list[tuple[str, float, float]]
        TextGridインターバルのリスト。
    tg_index : int
        wordのインデックス。次のトークンの確認に使用する。
    min_gap : int
        読み飛ばす文字数の下限。直前に<unk>があり、必ず本文が残る場合は1。

    Returns
    -------
    int
        remaining内での位置。見つからない場合は-1。
    """
    if not word:
        return -1

    next_word = ""
    if tg_index + 1 < len(tg_intervals) and tg_intervals[tg_index + 1][0] != "<unk>":
        next_word = normalize_text(tg_intervals[tg_index + 1][0]).lower()

    pos = remaining.find(word)
    while pos != -1:
        end = pos + len(word)
        inside_word = (
            (pos > 0 and _is_latin_letter(word[0]) and _is_latin_letter(remaining[pos - 1]))
            or (end < len(remaining) and _is_latin_letter(word[-1]) and _is_latin_letter(remaining[end]))
        )
        gap = _count_speakable(remaining[:pos])
        if not inside_word and gap >= min_gap:
            if gap == 0:
                return pos
            after = remaining[end:]
            # 次のトークンまでの記号・空白を除く
            next_start = next((i for i, ch in enumerate(after) if ch.isalnum()), len(after))
            if next_start == len(after):
                return pos  # 段落の最後の単語（次のトークンは次の段落に属する）
            if next_word:
                if after.startswith(next_word) or after.startswith(next_word, next_start):
                    return pos
            elif gap <= _MAX_UNCONFIRMED_GAP:
                return pos  # 次が<unk>等で確認できない場合は、近い位置だけ認める
        pos = remaining.find(word, pos + 1)
    return -1


def _find_next_match_position(
    remaining: str,
    reading_pos: int,
    tg_intervals: list[tuple[str, float, float]],
    tg_index: int,
    lookahead: int = 10
) -> int:
    """
    先読みして次のマッチ位置を探す。

    現在のTextGrid単語がマッチしない場合、将来の単語を先読みして
    次にマッチする位置を探します。

    Parameters
    ----------
    remaining : str
        現在位置以降の読みテキスト。
    reading_pos : int
        現在の読みテキスト位置。
    tg_intervals : list[tuple[str, float, float]]
        TextGridインターバルのリスト。
    tg_index : int
        現在のTextGridインデックス。
    lookahead : int, optional
        先読みする単語数。デフォルトは10。

    Returns
    -------
    int
        次のマッチ位置。見つからない場合は-1。
    """
    for future_idx in range(tg_index + 1, min(tg_index + lookahead, len(tg_intervals))):
        if tg_intervals[future_idx][0] == "<unk>":
            continue
        future_word = normalize_text(tg_intervals[future_idx][0]).lower()
        future_pos = _find_token_position(remaining, future_word, tg_intervals, future_idx)
        if future_pos != -1:
            return reading_pos + future_pos
    return -1


def _find_span_resync(
    tg_word_norm: str,
    remaining: str,
    tg_intervals: list[tuple[str, float, float]],
    tg_index: int,
    max_forward_search: int = 40,
) -> tuple[int, int]:
    """process_xml_paragraph用: span内で単語が全くマッチしない場合の復帰位置を探す。

    2段階で試す:
    1. 現在のTG単語がspan読みの途中に出現する（span側にTextGridには現れない
       文字がある）場合、tg_indexはそのまま、その分だけspan側をスキップする。
    2. TG側に余分な単語がある場合、前方を探索し、次の単語も連続一致することを
       確認できた候補にのみ tg_index を進める（誤復帰防止）。

    tg_indexが単調増加のみで進む前提（後方探索なし）。見つからなければ
    (tg_index, 0) を返し、呼び出し側は現状通り諦める。

    Returns
    -------
    tuple[int, int]
        (復帰後のtg_index, span読みでスキップする文字数)。
    """
    if len(tg_word_norm) >= 2:
        pos = remaining.find(tg_word_norm)
        if pos > 0:
            return tg_index, pos

    forward_end = min(tg_index + max_forward_search, len(tg_intervals))
    for i in range(tg_index + 1, forward_end):
        tg_word = tg_intervals[i][0]
        if not tg_word or tg_word == "<unk>":
            continue
        cand_norm = _normalize_for_matching(normalize_text(tg_word).lower())
        if not cand_norm or not remaining.startswith(cand_norm):
            continue
        # 次の単語も続けて一致するか確認して誤復帰を防ぐ
        after = remaining[len(cand_norm):]
        confirmed = not after  # spanの末尾に到達していれば十分
        for j in range(i + 1, min(i + 5, len(tg_intervals))):
            nxt = tg_intervals[j][0]
            if not nxt or nxt == "<unk>":
                continue
            nxt_norm = _normalize_for_matching(normalize_text(nxt).lower())
            if nxt_norm:
                confirmed = after.startswith(nxt_norm) or nxt_norm.startswith(after)
            break
        if confirmed:
            return i, 0
    return tg_index, 0


def _extract_span_reading(span_content: str) -> str:
    """
    span要素の内容から読みテキストを抽出する。

    ruby要素の場合はrt部分（読み仮名）を、
    yomikae要素（data-yomi属性付きspan）の場合はdata-yomi値を、
    img要素の場合はalt属性値を、
    それ以外はテキスト内容を返す。
    """
    return extract_xhtml_reading_text(span_content).lower()


@dataclass
class _SpanMatch:
    """data-index付きspan要素の抽出結果。"""
    data_index: str
    data_yomi: str | None
    span_content: str
    open_tag: str  # 開始タグ部分（置換用）
    start: int  # paragraph内での開始位置
    end: int  # paragraph内での終了位置（</span>の直後）


def _extract_data_index_spans(paragraph: str) -> list[_SpanMatch]:
    """data-index属性付きspan要素を抽出する（ネストされたspanに対応）。"""
    results: list[_SpanMatch] = []
    open_pattern = re.compile(
        r'<span data-index="(\d+)"(?: data-yomi="([^"]*)")?>'
    )
    pos = 0
    while pos < len(paragraph):
        m = open_pattern.search(paragraph, pos)
        if not m:
            break
        data_index = m.group(1)
        data_yomi = m.group(2)
        open_tag = m.group(0)
        content_start = m.end()
        # 開始タグ以降でspan深さをカウントして対応する</span>を見つける
        depth = 1
        i = content_start
        while i < len(paragraph) and depth > 0:
            if paragraph[i:i+5] == '<span':
                depth += 1
                i += 5
            elif paragraph[i:i+7] == '</span>':
                depth -= 1
                if depth == 0:
                    break
                i += 7
            else:
                i += 1
        span_content = paragraph[content_start:i]
        results.append(_SpanMatch(data_index, data_yomi, span_content, open_tag, m.start(), i + 7))
        pos = i + 7  # skip past </span>
    return results


def _is_symbol_only_span(match: _SpanMatch) -> bool:
    """読み上げる内容のない、句読点・括弧だけのspanかどうか。"""
    if match.data_yomi or '<img' in match.span_content or '<math' in match.span_content:
        return False
    reading = TextNormalizer.to_reading(_extract_span_reading(match.span_content))
    return not _normalize_for_matching(reading)


def _merge_symbol_only_spans(paragraph: str) -> str:
    """句読点・括弧だけのspanを、直前に隣接するspanにまとめる。

    XSLTは句読点ごとに分割するため、「本当？」、は「本当？ と 」、 に分かれる。
    後者は読み上げられず音声が付かないので、CommonMark入力と同じく前のspanに含める。
    """
    merged = ""
    pos = 0
    previous: _SpanMatch | None = None
    for match in _extract_data_index_spans(paragraph):
        merged += paragraph[pos:match.start]
        adjacent = previous is not None and match.start == pos
        if (
            adjacent
            and '<img' not in previous.span_content
            and '<math' not in previous.span_content
            and _is_symbol_only_span(match)
        ):
            merged = merged.removesuffix('</span>') + match.span_content + '</span>'
        else:
            merged += paragraph[match.start:match.end]
            previous = match
        pos = match.end
    return merged + paragraph[pos:]


def _normalize_tg_word(word: str) -> str:
    """TextGrid単語を正規化する。"""
    return word.lower().strip()


def _span_reading_for_matching(match: _SpanMatch) -> str:
    """spanの読みテキストを、スペース・句読点と先頭の記号を除去した形で返す。data-yomi があれば優先する。"""
    if match.data_yomi:
        reading = match.data_yomi.lower()
    else:
        reading = _extract_span_reading(match.span_content)
    # TextGrid側（文字起こし）はto_reading済みなので、span側も同じ読みに揃える
    # （揃えないと①②③等がTextGrid側の「いち」「に」等と一致せずマッチに失敗する）
    reading = TextNormalizer.normalize_all(TextNormalizer.to_reading(reading), include_brackets=True)
    reading = _normalize_for_matching(TextNormalizer.normalize_apostrophes(reading))
    # 先頭の記号（■等）はトークンにならず、残すと最初のトークンと一致しない
    return _LEADING_SYMBOLS_RE.sub('', reading)


def process_xml_paragraph(
    paragraph: str,
    tg_intervals: list[tuple[str, float, float]],
    tg_index: int,
    span_id: int,
    element_id_prefix: str,
    xhtml_path: str,
    audio_filename: str,
    next_paragraph: str | None = None
) -> tuple[str, list[str], int, int]:
    """
    XSLTで生成されたspan付きXHTMLをTextGridとマッチングする。

    MFAは日本語テキストを独自の辞書で分かち書きするため、
    1つのspanに複数のTextGridインターバルが対応する場合があります。
    この関数は、spanの読みテキストとTextGridの単語をマッチングし、
    複数インターバルを1つのspanにグループ化します。

    Parameters
    ----------
    paragraph : str
        XSLTで生成されたXHTML（span data-index付き）。
    tg_intervals : list[tuple[str, float, float]]
        TextGridインターバルのリスト。
    tg_index : int
        処理を開始するtg_intervalsのインデックス。
    span_id : int
        span要素のID番号の開始値。
    element_id_prefix : str
        要素IDのプレフィックス。
    xhtml_path : str
        XHTMLファイルの相対パス。
    audio_filename : str
        音声ファイルの相対パス。

    Returns
    -------
    tuple[str, list[str], int, int]
        - xhtml_paragraph : str
            ID付きのXHTML段落要素（<p>タグ）。
        - smil_pars : list[str]
            生成されたSMIL par要素のリスト。
        - next_span_id : int
            次に使用すべきspan ID番号。
        - next_tg_index : int
            次に処理すべきtg_intervalsのインデックス。
    """
    import re

    smil_pars: list[str] = []
    paragraph = _merge_symbol_only_spans(paragraph)
    result = paragraph

    # TGワードが複数spanにまたがる場合のキャリーオーバー
    tg_carry = ""           # 未消費部分のテキスト
    tg_carry_begin = 0.0    # キャリー部分の開始時刻
    tg_carry_end = 0.0      # キャリー部分の終了時刻

    # span要素とその内容を抽出（ネストされたspanに対応）
    matches = _extract_data_index_spans(paragraph)

    span_readings = [_span_reading_for_matching(match) for match in matches]
    next_text = "".join(
        _span_reading_for_matching(match) for match in _extract_data_index_spans(next_paragraph or "")
    )

    for position, match in enumerate(matches):
        span_content = match.span_content

        # マッチング用にスペース・句読点を除去した読みテキスト
        span_reading_clean = span_readings[position]

        # span IDを生成
        el_id = f"{element_id_prefix}{span_id:04d}"

        # data-index="N" (+ optional data-yomi) を id="el_id" に置換
        # display="block" のmath要素を含む場合はspanをブロック化（_generate_span_element と同様）
        if '<math' in span_content and 'display="block"' in span_content:
            new_span = f'<span id="{el_id}" style="display:block;text-align:center">'
        else:
            new_span = f'<span id="{el_id}">'
        result = result.replace(match.open_tag, new_span, 1)

        # TextGridインターバルを消費してspanの読みテキストをカバー
        clip_begin: float | None = None
        clip_end: float = 0.0
        matched_text = ""
        # 直前に消費した<unk>がspanの残り全体を読み上げているとみなせる場合、
        # 同じspanに含める最後の<unk>のインデックス
        last_unk_idx: int | None = None

        # 前のspanで部分消費されたTGワードのキャリーオーバー処理
        if tg_carry and span_reading_clean:
            remaining_clean = span_reading_clean
            if remaining_clean.startswith(tg_carry):
                # キャリーがこのspan内で完全に消費される
                clip_begin = tg_carry_begin
                clip_end = tg_carry_end
                matched_text += tg_carry
                tg_carry = ""
                tg_index += 1
            elif tg_carry.startswith(remaining_clean):
                # キャリーがこのspan全体より長い → spanは完全カバー
                consumed_len = len(remaining_clean)
                total_len = len(tg_carry)
                duration = tg_carry_end - tg_carry_begin
                split_time = tg_carry_begin + duration * consumed_len / total_len
                clip_begin = tg_carry_begin
                clip_end = split_time
                tg_carry = tg_carry[consumed_len:]
                tg_carry_begin = split_time
                matched_text = span_reading_clean
            else:
                # キャリーがマッチしない → 破棄して次へ
                tg_carry = ""
                tg_index += 1

        while matched_text != span_reading_clean and tg_index < len(tg_intervals):
            tg_word, tg_begin, tg_end = tg_intervals[tg_index]
            tg_word_norm = _normalize_for_matching(normalize_text(tg_word).lower())

            # 空のインターバルはスキップ
            if not tg_word_norm:
                tg_index += 1
                continue

            # spanの残りを読み上げた<unk>の後は、このspanの発話とみなせる<unk>だけを含める。
            # それ以降のトークンは次のspanや段落の発話なので、ここで取り込むと
            # 音声区間が重なり、次の先頭（項番号の「2」等）が二重に再生されてしまう
            if last_unk_idx is not None and tg_index > last_unk_idx:
                break

            # <unk> はスキップしてタイミング蓄積 + 対応テキストを matched_text に加算
            if tg_word == "<unk>":
                if clip_begin is None:
                    clip_begin = tg_begin
                clip_end = tg_end
                tg_index += 1

                # <unk> が担当するテキスト部分を特定するため、次の認識済み単語を先読み
                remaining_clean = span_reading_clean[len(matched_text):]
                if remaining_clean:
                    # 連続する <unk> をスキップして次の認識済み単語を探す
                    peek_idx = tg_index
                    next_word_norm = None
                    next_next_word_norm = None
                    while peek_idx < len(tg_intervals):
                        peek_word = tg_intervals[peek_idx][0]
                        peek_norm = normalize_text(peek_word).lower()
                        if peek_word == "<unk>" or not peek_norm:
                            peek_idx += 1
                            continue
                        next_word_norm = peek_norm
                        # さらに次の認識済み単語も取得（検証用）
                        for j in range(peek_idx + 1, len(tg_intervals)):
                            jw = tg_intervals[j][0]
                            jn = normalize_text(jw).lower()
                            if jw != "<unk>" and jn:
                                next_next_word_norm = jn
                                break
                        break

                    if next_word_norm:
                        # next_word_norm の各出現位置を検査し、
                        # next_next_word_norm も連続マッチする位置を正しい分割点とする
                        search_start = 0
                        best_pos = -1
                        while True:
                            pos = remaining_clean.find(next_word_norm, search_start)
                            if pos < 0:
                                break
                            if pos == 0:
                                # <unk> のテキストが空 → 分割不要
                                break
                            if not next_next_word_norm:
                                # 検証用の次の単語がない場合は最初のマッチを採用
                                best_pos = pos
                                break
                            after = remaining_clean[pos + len(next_word_norm):]
                            if not after or after.startswith(next_next_word_norm):
                                # next_wordがspan末尾に到達、または次の次の単語も連続マッチ
                                best_pos = pos
                                break
                            search_start = pos + 1
                        if best_pos > 0:
                            matched_text += remaining_clean[:best_pos]
                        elif next_word_norm not in remaining_clean:
                            following = "".join(span_readings[position + 1:]) or next_text
                            last_unk_idx = _find_trailing_unk_end(tg_intervals, tg_index - 1, following)
                continue

            # スペース・句読点を除去した残りテキストでマッチング
            remaining_clean = span_reading_clean[len(matched_text):]
            if remaining_clean.startswith(tg_word_norm):
                # マッチ: このインターバルを消費
                if clip_begin is None:
                    clip_begin = tg_begin
                clip_end = tg_end
                matched_text += tg_word_norm
                tg_index += 1

                # span全体をカバーしたら終了
                if matched_text == span_reading_clean:
                    break
            elif tg_word_norm.startswith(remaining_clean) and remaining_clean:
                # 部分マッチ: TGワードがspan読みより長い（複数spanにまたがる）
                consumed_len = len(remaining_clean)
                total_len = len(tg_word_norm)
                duration = tg_end - tg_begin
                split_time = tg_begin + duration * consumed_len / total_len
                if clip_begin is None:
                    clip_begin = tg_begin
                clip_end = split_time
                # 未消費部分を次のspanにキャリーオーバー
                tg_carry = tg_word_norm[consumed_len:]
                tg_carry_begin = split_time
                tg_carry_end = tg_end
                matched_text = span_reading_clean
                # tg_indexは進めない（キャリー消費後に進める）
                break
            else:
                # マッチしない場合、諦める前に前方への復帰を試みる
                # （tg_indexを凍結させたまま次spanに進むと同期喪失が連鎖するため）
                new_idx, skip_len = _find_span_resync(tg_word_norm, remaining_clean, tg_intervals, tg_index)
                if skip_len > 0:
                    matched_text += remaining_clean[:skip_len]
                    continue
                if new_idx > tg_index:
                    tg_index = new_idx
                    continue
                # 復帰できない場合、現在のspanの処理を終了
                break

        # SMIL par要素を生成（タイミングが取得できた場合のみ）
        if clip_begin is not None:
            smil_pars.append(_generate_smil_par(
                el_id, xhtml_path, audio_filename, clip_begin, clip_end
            ))

        span_id += 1

    if result.strip():
        if paragraph.lstrip().startswith('<table') or paragraph.lstrip().startswith('<figure'):
            xhtml_paragraph = f'        {result.strip()}'
        else:
            xhtml_paragraph = f'        <p>{result}</p>'
    else:
        xhtml_paragraph = ""

    return xhtml_paragraph, smil_pars, span_id, tg_index


def process_paragraph(
    paragraph: str,
    tg_intervals: list[tuple[str, float, float]],
    tg_index: int,
    span_id: int,
    element_id_prefix: str,
    xhtml_path: str,
    audio_filename: str,
    highlight_mode: str = "word",
    is_xml: bool = False,
    next_paragraph: str | None = None
) -> tuple[str, list[str], int, int]:
    """
    段落をTextGridにマッチングしてXHTML段落要素とSMILを生成する。

    Parameters
    ----------
    paragraph : str
        処理対象の段落テキスト。XMLの場合はspan data-index付きXHTML。
    tg_intervals : list[tuple[str, float, float]]
        TextGridインターバルのリスト。
    tg_index : int
        処理を開始するtg_intervalsのインデックス。
    span_id : int
        span要素のID番号の開始値。
    element_id_prefix : str
        要素IDのプレフィックス。
    xhtml_path : str
        XHTMLファイルの相対パス。
    audio_filename : str
        音声ファイルの相対パス。
    highlight_mode : str
        ハイライトモード。"word"（単語単位）または"punctuation"（句読点単位）。
        XMLの場合は無視されます（XSLTで事前にspan生成済み）。
    is_xml : bool
        入力がXMLファイルからの場合True。
    next_paragraph : str | None
        次に読み上げる段落（見出しや表のセルを含む）。段落末尾のMFA未認識語が
        どちらの段落の発話かを判断するために使用する。

    Returns
    -------
    tuple[str, list[str], int, int]
        - xhtml_paragraph : str
            生成されたXHTML段落要素（<p>タグ）。空の場合は空文字列。
        - smil_pars : list[str]
            生成されたSMIL par要素のリスト。
        - next_span_id : int
            次に使用すべきspan ID番号。
        - next_tg_index : int
            次に処理すべきtg_intervalsのインデックス。
    """
    # XMLの場合: XSLTで生成されたspan付きXHTMLを処理
    if is_xml:
        # XML でも resync を実行（タイトル分のずれを補正）
        tg_index = _resync_tg_index(paragraph, tg_intervals, tg_index, is_xml=True)
        return process_xml_paragraph(
            paragraph, tg_intervals, tg_index, span_id,
            element_id_prefix, xhtml_path, audio_filename,
            next_paragraph=next_paragraph
        )

    # 段落の最初の単語を探して tg_index を再同期
    # これにより、前の段落でマッチングが失敗しても次の段落で回復できる
    tg_index = _resync_tg_index(paragraph, tg_intervals, tg_index, is_xml=is_xml)

    # テキストファイルの場合: 従来のマッチング処理
    if highlight_mode == "punctuation":
        spans, smil_pars, span_id, tg_index = match_text_to_textgrid_punctuation(
            paragraph, tg_intervals, tg_index, span_id,
            element_id_prefix, xhtml_path, audio_filename,
            is_xml=False,
            next_paragraph=next_paragraph
        )
    else:
        spans, smil_pars, span_id, tg_index = match_text_to_textgrid(
            paragraph, tg_intervals, tg_index, span_id,
            element_id_prefix, xhtml_path, audio_filename,
            is_xml=False
        )

    if spans:
        xhtml_paragraph = f'        <p>{"".join(spans)}</p>'
    else:
        xhtml_paragraph = ""

    return xhtml_paragraph, smil_pars, span_id, tg_index


# =============================================================================
# Strategy Pattern 実装
# =============================================================================

class WordMatchingStrategy(MatchingStrategy):
    """単語単位のマッチング戦略。

    TextGridの各単語に対して1つのspanを生成する。
    """

    def match(self, state: MatchingState) -> None:
        """単語単位でマッチング処理を実行する。"""
        spans, smil_pars, span_id, tg_index = match_text_to_textgrid(
            state.text,
            state.tg_intervals,
            state.tg_index,
            state.span_id,
            self.context.element_id_prefix,
            self.context.xhtml_path,
            self.context.audio_filename,
            is_xml=state.is_xml
        )
        state.spans = spans
        state.smil_pars = smil_pars
        state.span_id = span_id
        state.tg_index = tg_index


class PunctuationMatchingStrategy(MatchingStrategy):
    """句読点単位のマッチング戦略。

    句読点（。、，）までの複数単語を1つのspanにグループ化する。
    """

    def match(self, state: MatchingState) -> None:
        """句読点単位でマッチング処理を実行する。"""
        spans, smil_pars, span_id, tg_index = match_text_to_textgrid_punctuation(
            state.text,
            state.tg_intervals,
            state.tg_index,
            state.span_id,
            self.context.element_id_prefix,
            self.context.xhtml_path,
            self.context.audio_filename,
            is_xml=state.is_xml
        )
        state.spans = spans
        state.smil_pars = smil_pars
        state.span_id = span_id
        state.tg_index = tg_index


class TextGridMatcher:
    """TextGridマッチング処理のファサードクラス。

    Strategy Patternを使用して、単語単位または句読点単位の
    マッチング処理を統一的に扱う。

    Examples
    --------
    >>> context = MatchContext("w", "../text/content.xhtml", "../audio/audio.mp3")
    >>> matcher = TextGridMatcher(context, mode="word")
    >>> state = MatchingState(text, text_reading, tg_intervals)
    >>> matcher.match(state)
    >>> print(state.spans, state.smil_pars)
    """

    def __init__(self, context: MatchContext, mode: str = "word"):
        """
        Parameters
        ----------
        context : MatchContext
            マッチング処理のコンテキスト情報。
        mode : str
            マッチングモード。"word"（単語単位）または"punctuation"（句読点単位）。
        """
        self.context = context
        self.mode = mode
        self._strategy = self._create_strategy(mode)

    def _create_strategy(self, mode: str) -> MatchingStrategy:
        """モードに応じた戦略オブジェクトを作成する。"""
        if mode == "punctuation":
            return PunctuationMatchingStrategy(self.context)
        return WordMatchingStrategy(self.context)

    def match(self, state: MatchingState) -> None:
        """マッチング処理を実行する。"""
        self._strategy.match(state)

    def process_text(
        self,
        text: str,
        tg_intervals: list[tuple[str, float, float]],
        tg_index: int = 0,
        span_id: int = 0,
        is_xml: bool = False
    ) -> tuple[list[str], list[str], int, int]:
        """テキストをマッチング処理する便利メソッド。

        Parameters
        ----------
        text : str
            処理対象のテキスト。
        tg_intervals : list[tuple[str, float, float]]
            TextGridインターバルのリスト。
        tg_index : int
            開始インデックス。
        span_id : int
            開始span ID。
        is_xml : bool
            XML入力かどうか。

        Returns
        -------
        tuple[list[str], list[str], int, int]
            (spans, smil_pars, next_span_id, next_tg_index)
        """
        if is_xml:
            text_reading = normalize_xhtml_text(text).lower()
        else:
            text_reading = normalize_text(text).lower()

        state = MatchingState(
            text=text,
            text_reading=text_reading,
            tg_intervals=tg_intervals,
            reading_pos=0,
            tg_index=tg_index,
            span_id=span_id,
            is_xml=is_xml
        )

        self.match(state)

        return state.spans, state.smil_pars, state.span_id, state.tg_index
