# Changelog

## 0.3.0 (2026-12-09)

- New card: Nous Portal (1-day, weekly, month, plus large models when the plan has that allowance), from the portal account endpoint Hermes Agent's `/usage` reads, with the top-up credit balance as a note. Log in from Settings with Hermes's link (device-code) login. Off until a login is saved.

## 0.2.0 (2026-12-07)

- New card: OpenCode Go (5-hour, weekly, month), from its documented usage endpoint with an API key. The month's pace marker follows the billing date. Off until a key is saved in Settings.

## 0.1.1 (2026-12-02)

- SuperGrok: right after the weekly reset the billing endpoint omits `creditUsagePercent` until there is some use; read that as 0% instead of showing an error.

## 0.1.0 (2026-12-01)

First release.

- Cards for Claude Enterprise (month), Claude Pro/Max (5-hour, weekly), ChatGPT via Codex (5-hour, weekly), SuperGrok (weekly) and GLM (5-hour, weekly), with pace markers.
- Compact view (default) and detailed view (`?view=detailed`).
- Fetch on page load only, with a 4-minute cache; no background work.
- Settings: Claude paste-code login, ChatGPT and SuperGrok link (device-code) login, GLM API key, file upload as fallback; on/off, test and remove per account.
- Logins stored encrypted (Fernet) with the key outside the app folder.
- Claude 28-day login-expiry and GLM plan-end warnings.
- Image published to `ghcr.io/deuts/usage-board` for amd64 and arm64.
