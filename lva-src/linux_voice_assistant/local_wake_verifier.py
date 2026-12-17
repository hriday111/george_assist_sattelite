"""Optional local second-stage wake word verification for the George app."""
import logging
import re
import threading
import time
from collections import deque
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Any, Callable, Optional

import numpy as np

_LOGGER = logging.getLogger(__name__)
SAMPLE_RATE = 16000
DEFAULT_PHRASES = "hej george|hey george|hej georg|hey georg|hej dżordż|hej dżordź|hey dżordż|hey dżordź"


def normalize(text: str) -> str:
    """Ignore punctuation, case, and repeated whitespace."""
    return " ".join(re.sub(r"[^\w\s]", " ", text.casefold()).split())


def matches_phrase(text: str, phrases: tuple[str, ...]) -> bool:
    """Require the wake phrase at the start; never match a mention in mid-sentence."""
    text = normalize(text)
    return any(alias and (text == alias or text.startswith(alias + " ")) for alias in phrases)


def create_verifier(model_name: str, language: str, phrases: str, threads: int) -> Callable[[bytes], bool]:
    """Load the local CPU model once; return a function for one buffered PCM clip."""
    from faster_whisper import WhisperModel

    aliases = tuple(normalize(phrase) for phrase in phrases.split("|") if normalize(phrase))
    if not aliases:
        raise ValueError("At least one verification phrase is required")
    _LOGGER.info("George verifier: loading %s, language=%s, CPU threads=%d", model_name, language, threads)
    model = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=threads)
    _LOGGER.info("George verifier: model ready")

    def verify(pcm: bytes) -> bool:
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        segments, _ = model.transcribe(audio, language=language, beam_size=1, temperature=0.0, condition_on_previous_text=False, vad_filter=True)
        return matches_phrase(" ".join(segment.text for segment in segments), aliases)

    return verify


@dataclass(frozen=True)
class VerifiedWake:
    """A verified candidate and the command audio captured during verification."""

    candidate: Any
    context: tuple
    audio: tuple[tuple[bytes, bytes], ...]


def _submit(verify: Callable[[bytes], bool], pcm: bytes) -> Future:
    future: Future = Future()

    def run() -> None:
        if not future.set_running_or_notify_cancel():
            return
        try:
            future.set_result(verify(pcm))
        except Exception as exc:
            future.set_exception(exc)

    threading.Thread(target=run, name="george-wake-verifier", daemon=True).start()
    return future


class LocalWakeGate:
    """Audio-thread-owned rolling buffer; one independent model job at a time."""

    def __init__(
        self,
        verify: Callable[[bytes], bool],
        buffer_seconds: float,
        timeout: float,
        submit: Callable[[Callable[[bytes], bool], bytes], Future] = _submit,
    ) -> None:
        self.verify = verify
        self.max_bytes = int(buffer_seconds * SAMPLE_RATE) * 2
        self.timeout = timeout
        self.submit = submit
        self._pre: deque[bytes] = deque()
        self._pre_bytes = 0
        self._post: list[tuple[bytes, bytes]] = []
        self._post_bytes = 0
        self._future: Optional[Future] = None
        self._context: Optional[tuple] = None
        self._candidate: Any = None
        self._started: Optional[float] = None

    @property
    def busy(self) -> bool:
        """A candidate is pending, or a cancelled worker is still running."""
        return self._started is not None or (self._future is not None and not self._future.done())

    def clear(self) -> None:
        """Discard all saved audio and invalidate the pending verdict."""
        self._pre.clear()
        self._pre_bytes = 0
        self._post.clear()
        self._post_bytes = 0
        self._candidate = None
        self._started = None
        if self._future is not None:
            self._future.cancel()
        self._context = None

    def observe(self, context: Optional[tuple], data: bytes, raw: bytes, now: float) -> Optional[VerifiedWake]:
        """Capture a block and poll a pending verdict without waiting for the worker."""
        if context != self._context:
            self.clear()
            self._context = context
        if context is None:
            return None

        if self._started is not None:
            assert self._future is not None
            self._post.append((data, raw))
            self._post_bytes += max(len(data), len(raw))
            elapsed = now - self._started
            if elapsed >= self.timeout or self._post_bytes > int((self.timeout + 1) * SAMPLE_RATE * 2):
                _LOGGER.warning("George verifier: rejected (timeout or buffer limit)")
                self.clear()
                return None
            if not self._future.done():
                return None
            try:
                accepted = self._future.result()
            except Exception:
                _LOGGER.exception("George verifier: inference failed; rejected")
                accepted = False
            _LOGGER.info("George verifier: %s in %.0f ms", "ACCEPTED" if accepted else "REJECTED", elapsed * 1000)
            result = VerifiedWake(self._candidate, context, tuple(self._post)) if accepted else None
            self.clear()
            return result

        self._pre.append(data)
        self._pre_bytes += len(data)
        while self._pre and self._pre_bytes - len(self._pre[0]) >= self.max_bytes:
            self._pre_bytes -= len(self._pre.popleft())
        return None

    def begin(self, candidate: Any, context: tuple, now: Optional[float] = None) -> bool:
        """Submit the recent audio for verification, once, on a first-stage hit."""
        if self.busy or self._context != context or not self._pre:
            return False
        pcm = b"".join(self._pre)[-self.max_bytes :]
        self._future = self.submit(self.verify, pcm)
        self._candidate = candidate
        self._started = time.monotonic() if now is None else now
        self._pre.clear()
        self._pre_bytes = 0
        _LOGGER.debug("George verifier: checking %.2f seconds of audio", len(pcm) / (2 * SAMPLE_RATE))
        return True
