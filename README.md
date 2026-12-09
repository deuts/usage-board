# Usage board

A small self-hosted page that shows your AI plan usage as bars, one card per account:

| Account | Bars |
|---|---|
| Claude Enterprise | month |
| Claude Pro / Max | 5-hour, weekly |
| ChatGPT (Plus/Pro, via Codex) | 5-hour, weekly |
| SuperGrok | weekly |
| GLM (Z.ai coding plan) | 5-hour, weekly |
| OpenCode Go | 5-hour, weekly, month |
| Nous Portal | 1-day, weekly, month (and large models, if the plan has it), top-up credits |

## Features

**See where you stand**
- **Pace marker on every bar.** A thin line shows how far through the window the clock is. The bar is **green** while usage is at or behind that line and **red** once it runs ahead, so you can tell at a glance whether you'll run out before the reset. A bar with no reset time has no line and stays green below 90%.
- **Reset times and freshness.** Each card shows when each window resets ("resets in 2d 3h") and how old the figures are ("5m ago").
- **Two views.** `/` is the compact view: one narrow column, one line per bar, thin bars and a Refresh link, handy on a phone or in a side panel. `/?view=detailed` is the wide card view, with full reset dates, fetch times and a Fetch now link per card.
- **Warnings before things break.** A Claude login expires 28 days after sign-in: the card turns amber 7 days ahead and red 2 days ahead, with a link to log in again. GLM and OpenCode Go can warn 7 days before a plan end date you enter.
- **Light and dark** follow your system setting.

**Light on the providers**
- **No background work.** Figures are fetched only when the page is opened or reloaded, then kept for 4 minutes (`CACHE_SECONDS`). **Fetch now** skips the cache but still makes at most one call a minute per account. No cron job, timer or polling.
- **Failures stay contained.** If one provider's endpoint fails or changes, only its card shows an error, with the last good figures greyed out underneath.

**Easy to set up accounts**
- **Log in from the browser.** Claude: open a link, sign in, paste the code back. ChatGPT and SuperGrok: open a link, enter a short code, approve; the page notices by itself. Nous Portal: the same kind of link login as Hermes Agent's. GLM and OpenCode Go: paste an API key. No CLI needs to be installed anywhere.
- **Uploads as a fallback.** If a login flow ever changes, upload the credentials file from a fresh CLI login instead.
- **Per-account controls.** Switch each card on or off, run a one-off **Test** fetch, or remove a login.
- **JSON too.** `/api/usage` returns every card's figures, `/api/usage/<id>` one card, for scripts or other dashboards.

**Careful with your logins**
- **Dedicated logins.** The board keeps its own logins and refreshes them safely (one refresh at a time per account), so it never fights another tool over a rotating token.
- **Encrypted at rest.** Logins are stored encrypted, with the key kept outside the app folder; Settings never shows a saved token, only its last 4 characters.
- **Hardened container.** Read-only filesystem, no capabilities, unprivileged user, no exposed port. CSRF protection on every form.

**Simple to run**
- **Published image** for amd64 and arm64 (`ghcr.io/deuts/usage-board`): two files and a key are the whole install. Update with `docker compose pull && docker compose up -d`; pin a version if you prefer.
- **Version shown** next to the title and in `/health`.

> [!WARNING]
> **Unofficial, and no login of its own.**
> - Every endpoint below except OpenCode Go's is **undocumented**. The app signs in with the official CLIs' own OAuth clients (Claude Code, Codex, Grok CLI, Hermes Agent) and reads the usage pages those tools use. It is not affiliated with or endorsed by Anthropic, OpenAI, xAI, Zhipu, OpenCode or Nous Research, it may break whenever they change something, and using it is at your own risk under their terms.
> - The board has **no password**. It must sit behind a reverse proxy that admits only your private network or VPN (see [Security model](#security-model)). Never expose it to the internet: anyone who reaches Settings can replace or remove your logins.

## Accounts and their sources

When an endpoint breaks, only its card fails, and it shows the last good figures greyed out with the error.

| Account | Endpoint | Login |
|---|---|---|
| Claude Enterprise, Claude Pro | `GET https://api.anthropic.com/api/oauth/usage` | Claude Code's OAuth client: sign in from Settings, or upload a `.credentials.json` |
| ChatGPT | `GET https://chatgpt.com/backend-api/wham/usage`, the endpoint the Codex CLI uses | Codex CLI's link login from Settings, or upload its `auth.json` |
| SuperGrok | `GET https://cli-chat-proxy.grok.com/v1/billing?format=credits` | Grok CLI's link login from Settings, or upload its `auth.json` |
| GLM (Z.ai) | `GET https://open.bigmodel.cn/api/monitor/usage/quota/limit` (fallback `api.z.ai`) | API key |
| OpenCode Go | `GET https://opencode.ai/inference/go/v1/usage` ([documented](https://opencode.ai/docs/go/)) | API key |
| Nous Portal | `GET https://portal.nousresearch.com/api/oauth/account`, the endpoint Hermes Agent's `/usage` reads | Hermes Agent's link login from Settings (an API key cannot read plan usage) |

The account list is in `app/main.py` (`ACCOUNTS`); edit it to add, drop or rename cards.

## Security model

- **Network:** no host port. The reverse proxy reaches the board as `usage-board:8000` on a shared Docker network, and must refuse anything outside private addresses and your VPN. There is no login or password anywhere, board or Settings: the network is the gate.
- **Settings:** never shows a saved token (only its last 4 characters), so reaching the page cannot leak a login; the worst anyone on the network can do is remove or replace one, which costs a re-login. Every form carries a CSRF token tied to a `SameSite=Strict` cookie, so another website cannot post to it.
- **Stored logins:** one file per account in `data/accounts/<id>.enc`, mode 600, encrypted with Fernet. The key is `master.key` in `SECRETS_DIR`, which sits **outside** the app folder and is mounted read-only. A copy of `data/` alone holds no usable token. The cookie-signing key is derived from the same master key.
- **The container:** runs as an unprivileged user, with a read-only filesystem, no capabilities and `no-new-privileges`. It contains no Claude, Codex or Grok CLI.
- **The repo holds no secrets.** `.gitignore` covers `.env`, `data/`, keys and credential files. `tools/hooks/pre-commit` and the GitHub check run `tools/check_secrets.py`.

### Dedicated logins: the rule that matters

Claude, Codex, Grok and Nous refresh tokens **rotate on every use**. If two programs refresh the same login, one of them ends up holding a dead token. So every OAuth login saved here must be made **for this board only**. Never upload:

- a login that a Claude Code, Codex or Grok session on any machine uses (for example your own `~/.claude`, `~/.codex` or `~/.grok`);
- a login that another usage tool, script or agent uses.

For the same reason, **never run two copies of the board with the same `data/`** (see "Moving to another host").

## First run

Needs Docker with Compose, and a reverse proxy container (Caddy below) on an external Docker network. The image is published as `ghcr.io/deuts/usage-board` (amd64 and arm64), so nothing is built and no clone is needed: two files and a key are the whole install.

```bash
mkdir usage-board && cd usage-board
curl -fsSLo compose.yml https://raw.githubusercontent.com/deuts/usage-board/main/compose.example.yml
curl -fsSLo .env https://raw.githubusercontent.com/deuts/usage-board/main/.env.example
chmod 600 .env && nano .env                       # set DOCKER_NETWORK, SECRETS_DIR, APP_USER, TZ, USAGE_BOARD_TAG

. ./.env                                          # load SECRETS_DIR for the next lines
mkdir -p data "$SECRETS_DIR" && chmod 700 data "$SECRETS_DIR"   # both owned by the APP_USER uid
[ -e "$SECRETS_DIR/master.key" ] || docker run --rm ghcr.io/deuts/usage-board \
  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" > "$SECRETS_DIR/master.key"
chmod 600 "$SECRETS_DIR/master.key"

docker compose pull && docker compose up -d
```

`compose.yml` and `.env` are yours: the repo ships only `compose.example.yml` and `.env.example`, and ignores your copies, so a `git pull` in a clone never overwrites them. Compare with `compose.example.yml` after an upgrade in case it gained something.

Then add a site to the reverse proxy. With Caddy:

```
usage.example.internal {
	tls internal                 # or your own certificate setup
	@outside not remote_ip private_ranges 100.64.0.0/10   # LAN + Tailscale only
	respond @outside 403
	reverse_proxy usage-board:8000
}
```

## Adding each account (Settings)

Each card in Settings has an **On/Off** switch, a **Test** button that makes one live fetch, and **Remove login**.

- **Claude Enterprise, Claude Pro:** click **Log in**, open the sign-in link, sign in to the **right account**, then paste the code Claude shows back into the board. If that flow ever breaks, use the upload instead: run `CLAUDE_CONFIG_DIR=$(mktemp -d) claude`, then `/login`, then `/exit`. Upload that folder's `.credentials.json`, then delete the folder.
- **ChatGPT, SuperGrok:** click **Log in**. The board shows a sign-in link and a short code: open the link on any device, sign in, enter the code and approve. The page checks every few seconds until you approve, and only while it is open (the one repeating request in the app). These are the same link logins as `codex login --device-auth` and `grok login --device-code`.
  If that ever breaks, upload a file instead. For ChatGPT, run `CODEX_HOME=$(mktemp -d) codex login --device-auth` and upload `$CODEX_HOME/auth.json`. For SuperGrok, run `HOME=$(mktemp -d) grok login` and upload `<that folder>/.grok/auth.json`. Delete the folder afterwards either way.
- **GLM:** paste an API key from the Z.ai console. You can also enter the plan's end date, so the card warns 7 days ahead.
- **Nous Portal:** click **Log in**, open the link, sign in to the Nous account that holds the subscription and approve the code within 10 minutes (an expired code reads "code expired or refused": start again). There is no upload fallback: the Hermes CLI keeps its login in a shared file you should not copy.
- **OpenCode Go:** paste an API key from the OpenCode console, from the workspace that holds the Go subscription. The figures cover the whole subscription; pay-as-you-go (Zen) credits are not included.

## The 28-day Claude re-login

A Claude login's refresh token dies 28 days after login, however often it is refreshed. From 7 days before, the card shows an amber "Login expires …" line, which turns red 2 days out and links to Settings. Click **Log in again** on that account: it takes about a minute. Grok and ChatGPT publish no expiry, so a dead login shows as a red "login" error on the card.

## Updating

```bash
docker compose pull && docker compose up -d
```

With `USAGE_BOARD_TAG=latest` this moves to the newest release; pin a version (for example `0.1.0`) to update only when you change it. Updating leaves `data/` and the secrets alone. To roll back, set the previous version in `USAGE_BOARD_TAG` and run the same two commands. The running version shows next to the title and in `/health`. Releases and what changed: [CHANGELOG.md](CHANGELOG.md).

### Building from source (development)

```bash
git clone https://github.com/deuts/usage-board && cd usage-board
cp compose.example.yml compose.yml && cp .env.example .env   # then set up as in "First run"
git config core.hooksPath tools/hooks                        # secret check before every commit
docker build -t ghcr.io/deuts/usage-board:dev .
USAGE_BOARD_TAG=dev docker compose up -d                     # or set USAGE_BOARD_TAG=dev in .env
```

Tests: `python3 -m unittest discover -s tests`.

### Publishing a release (maintainer)

Set the new version in `app/__init__.py`, add it to `CHANGELOG.md`, commit, then tag and push: `git tag v0.2.0 && git push origin main v0.2.0`. The `release` workflow checks that the tag matches the version, runs the secret scan and tests, builds for amd64 and arm64, pushes the image tags `0.2.0`, `0.2` and `latest`, and creates the GitHub release.

## Backup and restore

Back up `data/` (the encrypted logins and the cache) and `SECRETS_DIR` **separately**. Keep `master.key` out of the same backup as `data/`, or the encryption gains nothing. Losing either one only costs a fresh round of logins.

## Moving to another host

The token chains move with `data/`, and only one host may hold them at a time:

1. On the old host: `docker compose down`. Do not start it again.
2. Copy `data/` and `SECRETS_DIR` to the new host over a private link, keeping mode 600 and 700.
3. On the new host: copy `compose.yml` and `.env` too (or fetch them as in "First run"), then run `docker compose pull && docker compose up -d`. Add the proxy site, open the page, and check every card.
4. On the old host: delete `data/` and `SECRETS_DIR`, and remove the proxy site.

If step 3 fails, make fresh logins on the new host. Do not restart the old one.

## Troubleshooting

| Card says | Meaning | Fix |
|---|---|---|
| No login saved | No credentials for this account | Add one in Settings |
| `HTTP 400 invalid_grant` / `401` during a token refresh | The login is dead (expired, or another program refreshed it) | Log in again or upload a new file. Check that the login isn't shared. |
| `HTTP 401/403` from the usage endpoint | The token was refused | Test in Settings. If it keeps failing, make a new login. |
| `… shape changed?` | The endpoint answered with a layout the board doesn't know | See below |
| `network error` | DNS or connection failure | Reload later |
| `cannot decrypt` | `master.key` differs from the one the logins were saved with | Restore the right key, or remove the logins and log in again |

## When an endpoint changes

- The collectors are `app/collectors/<vendor>.py`, one file each, and each starts with where its constants came from.
- The Claude OAuth constants (client id, token URL, authorise URL, redirect) were read from the Claude Code binary: `grep -a -o -E '(CLAUDE_AI_AUTHORIZE_URL|MANUAL_REDIRECT_URL|TOKEN_URL|CLIENT_ID):"[^"]+"' $(readlink -f ~/.local/bin/claude)`.
- The Codex constants were read from the Codex binary: `grep -a -o -E 'app_[A-Za-z0-9]{24}|https://auth.openai.com/oauth/token|/wham/usage' <codex binary>`.
- Tests: `python3 -m unittest discover -s tests` (stdlib only, no network).

## Licence

MIT, see [LICENSE](LICENSE).
