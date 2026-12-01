"""Stdlib-only tests: the pace rule and the credential-file parsers (no network, no Flask)."""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import pace  # noqa: E402
from app.collectors import claude, codex, glm, grok  # noqa: E402

NOW = 1_800_000_000


class Pace(unittest.TestCase):
    def test_behind_marker_is_green(self):
        b = pace.decorate({"name": "5-hour", "pct": 40, "resets_at": NOW + 9000}, NOW)  # half way
        self.assertEqual(b["marker"], 50.0)
        self.assertEqual(b["colour"], "green")

    def test_ahead_of_marker_is_red(self):
        b = pace.decorate({"name": "Weekly", "pct": 60, "resets_at": NOW + 604800 // 2}, NOW)
        self.assertEqual(b["colour"], "red")

    def test_at_marker_is_green(self):
        b = pace.decorate({"name": "x", "pct": 25, "resets_at": NOW + 75, "starts_at": NOW - 25}, NOW)
        self.assertEqual((b["marker"], b["colour"]), (25.0, "green"))

    def test_no_reset_uses_90(self):
        self.assertEqual(pace.decorate({"name": "Weekly", "pct": 89}, NOW)["colour"], "green")
        self.assertEqual(pace.decorate({"name": "Weekly", "pct": 91}, NOW)["colour"], "red")
        self.assertIsNone(pace.decorate({"name": "Weekly", "pct": 1}, NOW)["marker"])

    def test_window_from_seconds(self):
        self.assertEqual(pace.window_seconds({"name": "?", "window_s": 18000}), 18000)
        self.assertEqual(pace.window_seconds({"name": "2-day"}), 172800)


class Parsers(unittest.TestCase):
    def test_claude(self):
        c = claude.parse_upload({"claudeAiOauth": {"accessToken": "a", "refreshToken": "r", "expiresAt": 1}})
        self.assertEqual(c["refreshToken"], "r")
        with self.assertRaises(ValueError):
            claude.parse_upload({"foo": 1})

    def test_claude_login_url(self):
        url, verifier, state = claude.login_start()
        self.assertIn("code_challenge_method=S256", url)
        self.assertIn(state, url)
        self.assertNotIn(verifier, url)

    def test_codex(self):
        c = codex.parse_upload({"tokens": {"access_token": "a", "refresh_token": "r", "account_id": "x"}})
        self.assertEqual(c["tokens"]["account_id"], "x")
        with self.assertRaises(ValueError):
            codex.parse_upload({"OPENAI_API_KEY": "k"})

    def test_grok(self):
        c = grok.parse_upload({"u": {"key": "k", "refresh_token": "r", "oidc_issuer": "https://auth.x.ai",
                                     "oidc_client_id": "c"}})
        self.assertEqual(c["oidc_issuer"], "https://auth.x.ai")

    def test_glm(self):
        self.assertEqual(glm.parse_key("  abcdefghijklmnopqrst  ")["key"], "abcdefghijklmnopqrst")
        with self.assertRaises(ValueError):
            glm.parse_key("short")


if __name__ == "__main__":
    unittest.main()
