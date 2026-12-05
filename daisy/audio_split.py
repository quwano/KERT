"""DAISY 2.02 出力用の音声処理。

EPUB3 の音声（MP3）を 44.1kHz モノラル WAV にデコードし、
サンプル単位で切り出し・連結して SMIL ごとの MP3 を生成する。
"""
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

from core.exceptions import AudioGenerationError

SAMPLE_RATE = 44100
CHANNELS = 1
MP3_BITRATE = "64k"


@dataclass
class DecodedAudio:
    """デコード済み音声（WAV）。"""
    wav_path: Path
    n_frames: int

    @property
    def duration(self) -> float:
        return self.n_frames / SAMPLE_RATE


def _run_ffmpeg(args: list[str]) -> None:
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", *args],
                       check=True, capture_output=True, text=True)
    except FileNotFoundError as e:
        raise AudioGenerationError(
            "FFmpegが見つかりません。FFmpegをインストールしてください。") from e
    except subprocess.CalledProcessError as e:
        raise AudioGenerationError(f"FFmpeg実行エラー: {e.stderr.strip()}") from e


def decode_to_wav(src: Path, dst: Path) -> DecodedAudio:
    """音声ファイルを 44.1kHz/モノラル/16bit WAV に変換する。"""
    _run_ffmpeg(["-i", str(src), "-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS),
                 "-c:a", "pcm_s16le", str(dst)])
    with wave.open(str(dst), "rb") as w:
        n = w.getnframes()
    return DecodedAudio(dst, n)


def sec_to_frame(t: float) -> int:
    return int(round(t * SAMPLE_RATE))


def write_segment(pieces: list[tuple[DecodedAudio, int, int]], tmp_wav: Path, out_mp3: Path) -> int:
    """複数の (音声, 開始フレーム, 終了フレーム) を連結して MP3 に書き出す。

    Returns
    -------
    int
        書き出したフレーム数。
    """
    total = 0
    with wave.open(str(tmp_wav), "wb") as out:
        out.setnchannels(CHANNELS)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        for audio, start, end in pieces:
            if end <= start:
                continue
            with wave.open(str(audio.wav_path), "rb") as src:
                src.setpos(start)
                out.writeframes(src.readframes(end - start))
            total += end - start
    _run_ffmpeg(["-i", str(tmp_wav), "-c:a", "libmp3lame", "-b:a", MP3_BITRATE,
                 "-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS), str(out_mp3)])
    tmp_wav.unlink(missing_ok=True)
    return total
