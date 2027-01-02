"""句読点単位マッチングの回帰テスト。

実行: python -m unittest tests.test_matcher_sync
"""
import re
import unittest

from audio.textgrid.matcher import _resync_tg_index, match_text_to_textgrid_punctuation, process_paragraph


def run(text: str, words: str) -> list[tuple[str, float, float] | str]:
    """wordsを1語1秒のトークンとして照合し、(spanの文字列, 開始, 終了)を返す。

    spanの外に残ったテキストは文字列のまま返す。
    """
    tokens = [(w, float(i), float(i + 1)) for i, w in enumerate(words.split())]
    spans, pars, _, _ = match_text_to_textgrid_punctuation(
        text, tokens, 0, 0, "w", "x.xhtml", "a.mp3"
    )
    clips = [tuple(float(v) for v in re.findall(r'clip(?:Begin|End)="([\d.]+)', p)) for p in pars]
    result: list = []
    for s in spans:
        m = re.fullmatch(r'<span id="[^"]+">(.*)</span>', s, re.S)
        result.append((m.group(1), *clips.pop(0)) if m else s)
    return result


class UnmatchedTokenTest(unittest.TestCase):
    """照合できないトークンがあっても、本文がspanの外に残らないこと。"""

    def test_curly_apostrophe(self):
        self.assertEqual(
            run("I’ll go, he said.", "i'll go he said"),
            [("I’ll go,", 0, 2), (" he said.", 2, 4)],
        )

    def test_unmatched_token_at_group_head(self):
        self.assertEqual(
            run("御釈迦様は極楽のふちを、歩く。", "X は 極楽 の ふち を 歩く"),
            [("御釈迦様は極楽のふちを、", 0, 6), ("歩く。", 6, 7)],
        )

    def test_extra_token_does_not_abort_paragraph(self):
        self.assertEqual(
            run("朝に、昼に、夜に。", "X 朝 に 昼 に 夜 に"),
            [("朝に、", 1, 3), ("昼に、", 3, 5), ("夜に。", 5, 7)],
        )


class ClosingBracketTest(unittest.TestCase):
    """閉じ括弧の直後の句読点でも区切られること。"""

    def test_comma_after_bracket(self):
        self.assertEqual(
            run("それは「斜陽」、『人間失格』だ。", "それ は 斜陽 人間失格 だ"),
            [("それは「斜陽」、", 0, 3), ("『人間失格』だ。", 3, 5)],
        )

    def test_comma_after_round_bracket(self):
        self.assertEqual(
            run("彼は（昨日）、来た。", "彼 は 昨日 来た"),
            [("彼は（昨日）、", 0, 3), ("来た。", 3, 4)],
        )

    def test_period_inside_and_comma_outside(self):
        self.assertEqual(
            run("法（以下「法」という。）、政令。", "法 以下 法 と いう 政令"),
            [("法（以下「法」という。）、", 0, 5), ("政令。", 5, 6)],
        )

    def test_bracket_followed_by_text_is_unchanged(self):
        self.assertEqual(
            run("小説「斜陽」を読む。", "小説 斜陽 を 読む"),
            [("小説「斜陽」を読む。", 0, 4)],
        )


class DelimiterTest(unittest.TestCase):
    """XML入力と同じ文字で区切られること。"""

    def test_question_and_exclamation(self):
        self.assertEqual(
            run("本当ですか？はい、そうです！また。", "本当 です か はい そう です また"),
            [("本当ですか？", 0, 3), ("はい、", 3, 4), ("そうです！", 4, 6), ("また。", 6, 7)],
        )

    def test_question_inside_bracket_before_comma(self):
        self.assertEqual(
            run("「本当？」、と聞いた。", "本当 と 聞いた"),
            [("「本当？」、", 0, 1), ("と聞いた。", 1, 3)],
        )


class DistantMatchTest(unittest.TestCase):
    """照合できないトークンが、先にある同じ文字列へ飛ばないこと。"""

    def test_does_not_jump_to_same_string_ahead(self):
        # 2番目のトークンが「極楽」ではなく「に」になっている
        self.assertEqual(
            run("或日の極楽の朝、池を見て、地獄に落ちた。",
                "或日 の に の 朝 池 を 見て 地獄 に 落ちた"),
            [("或日の極楽の朝、", 0, 5), ("池を見て、", 5, 8), ("地獄に落ちた。", 8, 11)],
        )

    def test_does_not_match_inside_latin_word(self):
        self.assertEqual(
            run("Well tomorrow, go to him.", "well to go to him"),
            [("Well tomorrow,", 0, 2), ("go to him.", 2, 5)],
        )

    def test_resync_ignores_leading_quote(self):
        # 段落先頭の引用符のために、先の<unk>の後ろへ飛ばないこと
        words = "gut nacht hans er sagt <unk> gut nacht hans schlaf gut".split()
        tokens = [(w, float(i), float(i + 1)) for i, w in enumerate(words)]
        for quote in "»“「":
            with self.subTest(quote=quote):
                self.assertEqual(_resync_tg_index(quote + "Gut Nacht, Hans.", tokens, 0), 0)


class ResyncUnknownTokenTest(unittest.TestCase):
    """再同期で、段落の先頭の直前にある<unk>（前の段落の末尾）を選ばないこと。"""

    def _resync(self, paragraph: str, words: str, tg_index: int = 0) -> int:
        tokens = [(w, float(i), float(i + 1)) for i, w in enumerate(words.split())]
        return _resync_tg_index(paragraph, tokens, tg_index)

    def test_unk_before_paragraph_start_is_not_chosen(self):
        for words, expected in (("はす いけ <unk> やがて 御釈迦様 は その 池", 3),
                                ("はす いけ <unk> <unk> やがて 御釈迦様 は その 池", 4)):
            with self.subTest(words=words):
                self.assertEqual(self._resync("やがて御釈迦様はその池のふちに、", words), expected)

    def test_paragraph_starting_with_unk_is_found(self):
        # 項番号の「2」が<unk>の段落は、その<unk>から始める
        self.assertEqual(self._resync("2　天皇は、国事に関する", "はす いけ <unk> 天皇 は 国事 に 関する"), 2)


class UnknownTokenTest(unittest.TestCase):
    """MFAが認識できない<unk>の直後の区切り文字でも区切られること。"""

    def test_period_and_bracket_after_unk(self):
        self.assertEqual(
            run("「下りろ。」と喚いた。", "<unk> と 喚いた"),
            [("「下りろ。", 0, 1), ("」と喚いた。", 1, 3)],
        )

    def test_comma_and_space_after_unk(self):
        self.assertEqual(
            run("als er schimpfte, wurde er rot.", "als er <unk> wurde er rot"),
            [("als er schimpfte,", 0, 3), (" wurde er rot.", 3, 6)],
        )

    def _clips(self, tokens: list[tuple[str, float, float]]) -> list[list[float]]:
        """「権能を有しない。」「2　天皇は、」を続けて照合し、各spanの発話区間を返す。"""
        clips, tg_index, span_id = [], 0, 0
        for text in ("権能を有しない。", "2　天皇は、"):
            _, pars, span_id, tg_index = match_text_to_textgrid_punctuation(
                text, tokens, tg_index, span_id, "w", "x.xhtml", "a.mp3"
            )
            clips += [[float(v) for v in re.findall(r'clip(?:Begin|End)="([\d.]+)', p)] for p in pars]
        return clips

    def test_paragraph_end_does_not_overlap_next_paragraph(self):
        # 段落末尾の「有しない」と次の段落の「2」がどちらも<unk>
        self.assertEqual(
            self._clips([("権能", 0.0, 0.5), ("を", 0.5, 0.6), ("<unk>", 0.6, 1.3),
                         ("<unk>", 1.6, 1.8), ("天皇", 2.3, 2.8), ("は", 2.8, 3.0)]),
            [[0.0, 1.6], [1.6, 3.0]],
        )

    def test_contiguous_unk_at_paragraph_end_is_not_cut(self):
        # 「有しない」が切れ目のない2つの<unk>に分かれた場合は、両方を含める
        clips = self._clips([("権能", 0.0, 0.5), ("を", 0.5, 0.6), ("<unk>", 0.6, 1.0), ("<unk>", 1.0, 1.3),
                             ("<unk>", 1.6, 1.8), ("天皇", 2.3, 2.8), ("は", 2.8, 3.0)])
        self.assertEqual(clips, [[0.0, 1.6], [1.6, 3.0]])


class SkippedMarkupTest(unittest.TestCase):
    """段落の先頭が照合できなくても、書式記法の途中では区切られないこと。"""

    def test_image_path_is_not_split(self):
        # 「2」の音声が前の段落に取り込まれ、「問」から照合が始まる場合
        for words in ("問 <unk>", "問 <unk> 次 の 段落"):
            with self.subTest(words=words):
                result = run("![2-問2](zuhan/250300090010.svg)", words)
                self.assertEqual(len(result), 1)
                content, begin, end = result[0]
                self.assertRegex(content, r'^<img [^>]*src="[^"]*250300090010\.svg"[^>]*/>$')
                self.assertEqual((begin, end), (0, 2))

    def test_delimiter_in_alt_text_is_not_split(self):
        result = run("![図、地図](zuhan/a.svg)", "地図")
        self.assertEqual(len(result), 1)
        self.assertRegex(result[0][0], r'^<img [^>]*alt="図、地図"[^>]*/>$')

    def test_image_after_word_is_not_split(self):
        # 画像記法の先頭の「!」を、直前の語に続く感嘆符として扱わないこと
        for text in ("本文![地図](zuhan/a.svg)", "「本文」![地図](zuhan/a.svg)"):
            with self.subTest(text=text):
                html = "".join(r if isinstance(r, str) else r[0] for r in run(text, "本文 地図"))
                self.assertRegex(html, r'本文」?<img [^>]*src="[^"]*a\.svg"[^>]*/>$')

    def test_plain_text_is_still_split(self):
        # 書式記法の外にある区切り文字では、これまでどおり区切る
        self.assertEqual(run("序、本文だ。", "本文 だ"), ["序、", ("本文だ。", 0, 2)])


class BackwardAudioTest(unittest.TestCase):
    """再生済みの音声に戻ったり、次の段落の音声を取り込んだりしないこと。"""

    def _clips(self, paragraphs: list[str], words: str) -> list[tuple[float, float]]:
        """段落を順に処理し、各spanの発話区間を返す（1語1秒）。"""
        tokens = [(w, float(i), float(i + 1)) for i, w in enumerate(words.split())]
        clips, span_id, tg_index = [], 0, 0
        for paragraph in paragraphs:
            _, pars, span_id, tg_index = process_paragraph(
                paragraph, tokens, tg_index, span_id, "w", "x.xhtml", "a.mp3",
                highlight_mode="punctuation",
            )
            clips += [tuple(float(v) for v in re.findall(r'clip(?:Begin|End)="([\d.]+)', p)) for p in pars]
        return clips

    def test_short_heading_read_as_unk_does_not_go_back(self):
        # 「メモⅢ」全体が<unk>のとき、前の「メモⅠ」にも後の「メモⅠ」にも移動しない
        self.assertEqual(
            self._clips(["メモⅠ", "会議の内容。", "メモⅢ", "島が陥落した。", "メモⅠだ。"],
                        "メモ いち 会議 の 内容 <unk> 島 が 陥落 した メモ いち だ"),
            [(0, 2), (2, 5), (5, 6), (6, 10), (10, 13)],
        )

    def test_formatting_is_kept_when_whole_paragraph_is_unk(self):
        for words in ("<unk>", "<unk> 次 の 段落"):
            with self.subTest(words=words):
                self.assertEqual(run("**メモ**Ⅲ", words), [("<strong>メモ</strong>Ⅲ", 0, 1)])

    def test_leftover_unk_before_short_heading_is_skipped(self):
        # 前の段落の<unk>が残っていても、直後の正しい位置に同期できること
        self.assertEqual(
            _resync_tg_index("メモⅠ", [("<unk>", 0.0, 1.0), ("メモ", 1.0, 2.0), ("いち", 2.0, 3.0)], 0), 0
        )
        self.assertEqual(self._clips(["メモⅠ"], "<unk> メモ いち"), [(1, 3)])

    def test_trailing_punctuation_does_not_take_next_paragraph(self):
        # 「]{.underline}。」の「。」だけが残った段落に、次の段落の<unk>を含めない
        self.assertEqual(
            self._clips(["旅を[考えよう]{.underline}。", "資料３　西部の旅"], "旅 を 考えよう <unk> 西部 の 旅"),
            [(0, 3), (3, 7)],
        )


if __name__ == "__main__":
    unittest.main()
