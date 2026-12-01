# Changelog

## 0.1.0 (2026-12-01)

First release.

- Cards for Claude Enterprise (month), Claude Pro/Max (5-hour, weekly), ChatGPT via Codex (5-hour, weekly), SuperGrok (weekly) and GLM (5-hour, weekly), with pace markers.
- Compact view (default) and detailed view (`?view=detailed`).
- Fetch on page load only, with a 4-minute cache; no background work.
- Settings: Claude paste-code login, ChatGPT and SuperGrok link (device-code) login, GLM API key, file upload as fallback; on/off, test and remove per account.
- Logins stored encrypted (Fernet) with the key outside the app folder.
- Claude 28-day login-expiry and GLM plan-end warnings.
- Image published to `ghcr.io/deuts/usage-board` for amd64 and arm64.
