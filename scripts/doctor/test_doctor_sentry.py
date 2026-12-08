"""Tests for the doctor's Sentry round-trip (#461), with HTTP and time faked: no keys, no network.
Run: python3 -m unittest discover -s scripts/doctor -p 'test_*.py'"""
import os, unittest
from unittest import mock

import doctor

ENV = {"SENTRY_DSN_WORKER": "https://pubkey@o1.ingest.de.sentry.io/42", "SENTRY_PROJECT_WORKER": "worker",
       "SENTRY_ORG": "nutrivo", "SENTRY_AUTH_TOKEN": "token-test"}


class Clock:
    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    def sleep(self, s):
        self.now += s


def run(read_ready_after):
    clock, reads = Clock(), []

    def http(method, url, headers=None, data=None, timeout=20):
        if method == "POST":
            return 200, b"{}"
        reads.append(clock.now)
        return (200 if clock.now >= read_ready_after else 404), b"{}"

    with mock.patch.dict(os.environ, ENV), mock.patch.object(doctor, "http", http), \
            mock.patch.object(doctor.time, "time", clock.time), mock.patch.object(doctor.time, "sleep", clock.sleep):
        return doctor._sentry_roundtrip("staging", "SENTRY_DSN_WORKER", "SENTRY_PROJECT_WORKER"), reads


class SentryRoundTrip(unittest.TestCase):
    def test_event_readable_after_more_than_90_s_passes(self):
        result, _ = run(read_ready_after=120)
        self.assertEqual(result, "worker")

    def test_event_never_readable_fails_with_the_last_status(self):
        with self.assertRaises(AssertionError) as e:
            run(read_ready_after=10**9)
        self.assertIn(f"within {doctor.SENTRY_READ_SECONDS} s", str(e.exception))
        self.assertIn("last read returned 404", str(e.exception))


if __name__ == "__main__":
    unittest.main()
