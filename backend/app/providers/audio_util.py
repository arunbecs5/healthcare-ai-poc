from __future__ import annotations

import io
import re
import wave

from app.providers.errors import ProviderError


SPEECH_LIMIT_NOTICE = (
    "Only the opening of the answer was spoken. The speech provider reached its daily limit."
)


def spoken_excerpt(text: str, limit: int = 48) -> str:
    """Keep a short opening that can still be spoken when a longer request is over the provider limit."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= limit:
        return cleaned
    window = cleaned[:limit]
    stop = max(window.rfind(". "), window.rfind("! "), window.rfind("? "))
    if stop >= 20:
        return window[: stop + 1].strip()
    space = window.rfind(" ")
    if space >= 20:
        return window[:space].strip()
    return window.strip()


def split_for_tts(text: str, limit: int | None) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    if not limit or limit <= 0 or len(cleaned) <= limit:
        return [cleaned]
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    chunks: list[str] = []
    buffer = ""
    for sentence in sentences:
        if len(sentence) > limit:
            if buffer:
                chunks.append(buffer)
                buffer = ""
            for start in range(0, len(sentence), limit):
                chunks.append(sentence[start : start + limit])
            continue
        candidate = sentence if not buffer else f"{buffer} {sentence}"
        if len(candidate) <= limit:
            buffer = candidate
        else:
            chunks.append(buffer)
            buffer = sentence
    if buffer:
        chunks.append(buffer)
    return chunks


def wav_duration_seconds(blob: bytes) -> float | None:
    try:
        with wave.open(io.BytesIO(blob), "rb") as handle:
            rate = handle.getframerate()
            if rate <= 0:
                return None
            return handle.getnframes() / float(rate)
    except wave.Error:
        return None


def concat_wavs(blobs: list[bytes]) -> bytes:
    if not blobs:
        raise ProviderError("The speech provider returned no audio.")
    params = None
    frames: list[bytes] = []
    for blob in blobs:
        try:
            with wave.open(io.BytesIO(blob), "rb") as handle:
                current = handle.getparams()
                width = current.nchannels * current.sampwidth
                if width <= 0:
                    raise ProviderError("The speech provider returned a WAV file with no sample width.")
                if current.comptype != "NONE":
                    raise ProviderError("The speech provider returned compressed audio that cannot be joined as WAV.")
                # Read the bytes that are actually in the file. Orpheus writes the
                # RIFF and data sizes as 0xFFFFFFFF, so the declared frame count is not usable.
                raw = handle.readframes(current.nframes)
                raw = raw[: (len(raw) // width) * width]
        except wave.Error as exc:
            raise ProviderError("The speech provider returned audio that is not a readable WAV file.") from exc
        if params is None:
            params = current
        elif (
            current.nchannels != params.nchannels
            or current.framerate != params.framerate
            or current.sampwidth != params.sampwidth
        ):
            raise ProviderError("Speech chunks did not share a WAV format, so they were not concatenated.")
        frames.append(raw)
    frame_width = params.nchannels * params.sampwidth
    nframes = sum(len(frame) for frame in frames) // frame_width
    output = io.BytesIO()
    with wave.open(output, "wb") as handle:
        handle.setnchannels(params.nchannels)
        handle.setsampwidth(params.sampwidth)
        handle.setframerate(params.framerate)
        handle.setnframes(nframes)
        for frame in frames:
            if frame:
                handle.writeframes(frame)
    return output.getvalue()
