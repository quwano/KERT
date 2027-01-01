"""括弧による間の短縮のテスト（VOICEVOXは使わず、クエリ作成を差し替える）。

実行: python -m unittest tests.test_bracket_pause
"""
import re
import unittest
from unittest.mock import patch

from audio import tts
from audio.textgrid.generator import _normalize_text_for_mfa
from core.config import BRACKET_PAUSE_LENGTH
from text.common import BRACKET_SPACE, TextNormalizer

FULL = 0.4


def fake_query(text: str, speaker_id: int) -> dict:
    """1文字1モーラとし、記号・空白の並びごとに間を1つ入れる。"""
    assert BRACKET_SPACE not in text
    words = [w for w in re.split(r'[\W_]+', text) if w]
    return {'accent_phrases': [
        {'moras': [{'text': c} for c in w],
         'pause_mora': {'vowel_length': FULL} if i < len(words) - 1 else None}
        for i, w in enumerate(words)
    ]}


def pauses(source: str) -> list[float]:
    text = TextNormalizer.to_reading(source).strip()
    with patch.object(tts, '_create_audio_query', fake_query):
        query = fake_query(text.replace(BRACKET_SPACE, ' '), 0)
        tts._shorten_bracket_pauses(query, text, 0)
    return [p['pause_mora']['vowel_length'] for p in query['accent_phrases'] if p['pause_mora']]


class BracketPauseTest(unittest.TestCase):
    S = BRACKET_PAUSE_LENGTH

    def test_all_brackets_become_marked_space(self):
        for ch in "（）()「」『』〔〕〈〉《》【】":
            with self.subTest(ch=ch):
                self.assertEqual(TextNormalizer.to_reading(ch), BRACKET_SPACE)

    def test_only_bracket_pauses_are_shortened(self):
        self.assertEqual(pauses("令和「平成」七年、春"), [self.S, self.S, FULL])

    def test_punctuation_next_to_bracket_keeps_pause(self):
        self.assertEqual(pauses("彼は（昨日）、来た"), [self.S, FULL])

    def test_plain_space_keeps_pause(self):
        self.assertEqual(pauses("赤　青「白」黒"), [FULL, self.S, self.S])

    def test_leading_and_trailing_brackets(self):
        self.assertEqual(pauses("「赤」と「青」"), [self.S, self.S])

    def test_mfa_text_has_plain_space(self):
        self.assertEqual(_normalize_text_for_mfa(TextNormalizer.to_reading("「赤」と")), " 赤 と")


if __name__ == "__main__":
    unittest.main()
