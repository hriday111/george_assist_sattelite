"""Hardware-independent tests for the optional local wake gate."""
import unittest
from concurrent.futures import Future

from linux_voice_assistant.local_wake_verifier import LocalWakeGate, matches_phrase, normalize

ALIASES = ("hej george", "hej dżordż")
CONTEXT = ("satellite", "pipeline", 0)


class LocalWakeGateTests(unittest.TestCase):
    def setUp(self):
        self.jobs = []

        def submit(_verify, pcm):
            future = Future()
            future.set_running_or_notify_cancel()
            self.jobs.append((pcm, future))
            return future

        self.gate = LocalWakeGate(lambda _: False, 0.5, 2.0, submit)

    def start_candidate(self):
        self.gate.observe(CONTEXT, b"a" * 8000, b"r" * 8000, 0)
        self.gate.observe(CONTEXT, b"b" * 12000, b"s" * 12000, 0.2)
        self.assertTrue(self.gate.begin("George", CONTEXT, 0.2))
        self.assertEqual(self.jobs[0][0], b"a" * 4000 + b"b" * 12000)

    def test_phrase_normalization(self):
        self.assertEqual(normalize("Hej,  George!"), "hej george")
        for text in ("Hej, George", "Hej George!", "Hej dżordż włącz światło"):
            self.assertTrue(matches_phrase(text, ALIASES))
        for text in ("", "hej dobrze", "To jest hej George", "hej georgeous"):
            self.assertFalse(matches_phrase(text, ALIASES))

    def test_accept_preserves_post_detection_audio(self):
        self.start_candidate()
        self.assertIsNone(self.gate.observe(CONTEXT, b"first", b"raw1", 0.3))
        self.assertFalse(self.gate.begin("duplicate", CONTEXT, 0.3))
        self.jobs[0][1].set_result(True)
        result = self.gate.observe(CONTEXT, b"second", b"raw2", 0.4)
        self.assertIsNotNone(result)
        self.assertEqual(result.candidate, "George")
        self.assertEqual(result.audio, ((b"first", b"raw1"), (b"second", b"raw2")))
        self.assertIsNone(self.gate.observe(CONTEXT, b"third", b"raw3", 0.5))

    def test_rejected_candidate_does_not_activate(self):
        self.start_candidate()
        self.jobs[0][1].set_result(False)
        self.assertIsNone(self.gate.observe(CONTEXT, b"voice", b"raw", 0.4))
        self.assertFalse(self.gate.busy)

    def test_error_fails_closed(self):
        self.start_candidate()
        self.jobs[0][1].set_exception(RuntimeError("model error"))
        with self.assertLogs(level="ERROR"):
            self.assertIsNone(self.gate.observe(CONTEXT, b"x", b"y", 0.4))

    def test_timeout_does_not_queue_another_job(self):
        self.start_candidate()
        with self.assertLogs(level="WARNING"):
            self.assertIsNone(self.gate.observe(CONTEXT, b"x", b"y", 2.3))
        self.assertTrue(self.gate.busy)
        self.assertFalse(self.gate.begin("another", CONTEXT, 2.4))
        self.jobs[0][1].set_result(True)
        self.assertIsNone(self.gate.observe(CONTEXT, b"x", b"y", 2.5))

    def test_mute_and_unmute_discard_old_result(self):
        self.start_candidate()
        self.assertIsNone(self.gate.observe(None, b"private", b"private", 0.3))
        self.jobs[0][1].set_result(True)
        new_context = ("satellite", "pipeline", 2)
        self.assertIsNone(self.gate.observe(new_context, b"new", b"new", 0.4))
        self.assertTrue(self.gate.begin("George", new_context, 0.4))
        self.assertEqual(self.jobs[1][0], b"new")

    def test_rapid_mute_unmute_or_reconnect_invalidates_result(self):
        for changed in (("satellite", "pipeline", 2), ("other", "pipeline", 0)):
            with self.subTest(changed=changed):
                self.setUp()
                self.start_candidate()
                self.jobs[0][1].set_result(True)
                self.assertIsNone(self.gate.observe(changed, b"x", b"y", 0.4))
                self.assertFalse(self.gate.busy)

    def test_muted_audio_never_enters_worker_buffer(self):
        self.gate.observe(None, b"private", b"private", 0)
        self.assertFalse(self.gate.begin("George", CONTEXT, 0))
        self.gate.observe(CONTEXT, b"public", b"public", 0.2)
        self.assertTrue(self.gate.begin("George", CONTEXT, 0.2))
        self.assertEqual(self.jobs[0][0], b"public")


if __name__ == "__main__":
    unittest.main()
