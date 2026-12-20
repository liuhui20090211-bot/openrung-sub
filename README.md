# OpenRung Local Auto-Updating Subscription Dashboard (Desktop)

**English** | [简体中文](README.zh-CN.md)

<p align="center">
  <img src="preview-en.png" alt="OpenRung dashboard - English UI" width="360">
  <img src="preview.png" alt="OpenRung dashboard - Chinese UI" width="360">
</p>

> Unofficial third-party tool. Not affiliated with, endorsed by, or connected to OpenRung. For personal learning and responsible use only. Follow applicable laws and the upstream network's acceptable-use rules.

OpenRung is a free public-interest relay network operated by a nonprofit foundation (not a commercial VPN). It uses VLESS + REALITY + Vision and covers direct relays only; the official App's WSS/CDN fallback and NAT hole punching cannot be used directly by standard Clash / v2rayN clients.

This project is a desktop local subscription tool reconstructed from a handover document and extended with:

- A local Python subscription service and snapshot generator (standard library only)
- A bilingual English / Chinese web dashboard with auto-refresh, expiry countdown and node list
- One-click import for FlClash; standard-URL import for Clash Verge and other clients
- A standard Clash / Mihomo subscription (`/clash`) refreshed by the client's own auto-update, plus an optional Mihomo `proxy-provider` compatibility config
- An early, optional Cloudflare Worker source for remote subscriptions (not deployed)

## Quick Start (Windows)

Double-click:

```text
启动OpenRung.bat
```

It will:

1. Start the local service (default `127.0.0.1:8787`)
2. Open the dashboard in your browser
3. Let you import the standard subscription from the page
4. Keep the subscription refreshed while this window stays open

The dashboard detects your browser language on first visit (Chinese or English). You can switch manually with the **English / 中文** button in the top-right corner. The choice is stored in the browser.

No FlClash or other client software is modified.

**Keep the console window open.** Closing it stops the local subscription URL and clients can no longer update nodes from it.

For **Clash Verge**: click **Copy Standard Clash URL** on the page, open the **Subscriptions** section in Clash Verge, paste the URL and import it. Clash Verge 2.6.0 cannot be one-click imported while it is already running; see below.

For **v2rayN / NekoBox / Shadowrocket**: copy the **Universal Subscription URL** instead.

## What the Dashboard Does

- **Bilingual UI**: switch between **English** and **中文** in the top-right corner; the choice is remembered by the browser.
- Shows available node count, country distribution (localized names with flags), localized node names, credential expiry time with a live countdown, broker directory refresh advice and the last fetch time.
- Refreshes node data from the OpenRung broker every 15 minutes.
- **Refresh Now** button: manual refresh with a 60-second cooldown to avoid spamming the API.
- Built-in proxy groups: `OpenRung` (master selector), `Auto Select` (lowest latency), `AI Services`, `Streaming`, `Final`.
- Direct routing for Chinese and private destinations.
- **One-click Import to FlClash (Standard)**: opens `flclash://install-config?url=...` and imports a standard `/clash` subscription.
- **Copy Standard Clash URL**: for Clash Verge and other standard Clash clients; import manually.
- **Copy Universal Subscription URL**: for v2rayN / NekoBox / Shadowrocket and other base64 clients.
- **Download Standard Clash Config**: saves the YAML for manual import.

To create a desktop shortcut, right-click `启动OpenRung.bat` -> **Send to** -> **Desktop (create shortcut)**. The repository itself contains no personal shortcuts.

## Client Auto-Update

FlClash and Clash Verge can both auto-update this subscription without modifying the client software:

1. The default import, copy and download links all point to the standard `/clash` subscription. It is a regular Clash YAML profile and can be imported by unmodified FlClash, Clash Verge, Mihomo and similar clients.
2. After importing, open **Auto Update** for this subscription in the client and set the interval to **15 minutes**. If the client only offers whole-hour options, **1 hour** is also sufficient.
3. The local service refreshes its node cache from the broker every 15 minutes, so `/clash` returns the latest snapshot whenever a client requests it. The console window must stay open.

Note: FlClash's default auto-update interval is 1 day, which is too slow for OpenRung's hourly UUID rotation. Set it to 15 minutes. The server also sends a `Profile-Update-Interval` response header, but not every client honors it; trust the interval actually shown in your client.

The optional `/clash-auto` and `/provider` endpoints remain available as an older `proxy-provider` compatibility mode. Normal users do not need them.

## Why Clash Verge Cannot Be One-Click Imported

This is not a broken link or a broken OpenRung service. It is a limitation in **Clash Verge 2.6.0 itself**:

- Its installer registers the `clash-verge://` protocol, so clicking the button activates the running Clash Verge window.
- However, its secondary-instance forwarding code only passes arguments that start with `clash:` to the running instance. `clash-verge://install-config?...` is treated as a plain "show window" request and the import parameter is dropped.
- On machines that also have FlClash installed, `clash://` is usually registered to FlClash, so changing the button to `clash://` is not a general fix.
- Making one-click work would require modifying or replacing Clash Verge itself, which this project does not do.

Therefore the dashboard offers **Copy Standard Clash URL** for Clash Verge and expects manual import on its **Subscriptions** page. Also note: Clash Verge's import expects Clash YAML; do **not** paste the base64 `/sub` URL there. Use `/clash`.

## Interface Language

- Use the top-right toggle to switch between `English` and `中文`; first visit follows the browser language, then the choice is stored locally.
- All UI labels, status messages, country/city names, node list entries and dynamic text follow the selected language.
- Subscription node names, group names and rule targets also follow the language:

```text
?lang=zh    OpenRung-🇩🇪 德国·纽伦堡·1        groups: 自动选择 / AI服务 / 流媒体 / 漏网之鱼
?lang=en    OpenRung-🇩🇪 Germany·Nuremberg·1  groups: Auto Select / AI Services / Streaming / Final
```

- Copy, import and download links on the page automatically include the current `lang` value. To change the language of an already imported profile, switch the language, copy the new URL and update or re-import the subscription in your client.
- Direct API calls accept `lang=zh` or `lang=en` (default: `zh`), for example `/clash?lang=en`, `/sub?lang=en`, `/api/status?lang=en`. With a token enabled use `&`, for example `/clash?token=...&lang=en`.
- CLI snapshots: `python openrung_sub.py --once --lang en`.

## Node Names and Proxy Groups

Node names use "flag + localized country/city + index", for example:

```text
OpenRung-🇩🇪 德国·纽伦堡·1
OpenRung-🇬🇧 英国·伦敦·2
```

In the English UI the web list shows `Germany·Nuremberg·1`; in the Chinese UI it shows `德国·纽伦堡·1` with a flag. VLESS names in the universal subscription use the same localized naming.

`/clash` includes these proxy groups, switchable in FlClash or other Mihomo clients:

| Group | Type | Purpose |
| --- | --- | --- |
| `OpenRung` | select | Master selector; defaults to Auto Select and also allows DIRECT or a specific node |
| `Auto Select` | url-test | Tests latency every 5 minutes and picks the lowest-latency node; 50 ms tolerance |
| `AI Services` | select | Routes OpenAI, ChatGPT, Claude, Gemini and related domains here; defaults to Auto Select, manual country/node choice allowed |
| `Streaming` | select | YouTube, Netflix, Disney+, Spotify, Twitch and related domains; defaults to Auto Select |
| `Final` | select | Catch-all traffic, defaulting to `OpenRung` |

Separate fallback, Telegram, Apple and Microsoft groups were intentionally removed; that traffic now uses the simpler `Final` -> `OpenRung` -> `Auto Select` path.

Routing rules also include:

- DIRECT for loopback and private networks
- DIRECT for `GEOSITE,cn`, `.cn` domains, common Chinese site domains and `GEOIP,CN`

Overseas traffic and unmatched traffic go through `Final` -> OpenRung.

Note: OpenRung nodes are general-purpose direct relays. The AI/Streaming groups only route domains and let you pin a region manually; they do not guarantee that every service is unlocked or faster.

## Expiry Details

OpenRung rotates UUIDs hourly and accepts both the current hour and the previous hour:

- A static snapshot usually remains valid for only **1-2 hours**.
- The dashboard shows the estimated **current node credential expiry**, calculated conservatively from the broker's `server_time` as the next full hour plus one hour.
- The broker directory `not_after` value is advisory and usually about 30 minutes ahead.
- The local service refreshes its cache every 15 minutes, so normally it never serves an expired snapshot. Clients should enable auto-update with an interval of 15 minutes (or at most 1 hour).

The expiry shown is for **the current batch of node credentials**, not the lifetime of the local service. Keep the console window open and the service keeps refreshing.

## Client Compatibility

| Client | How to use |
| --- | --- |
| FlClash | Click **One-click Import to FlClash (Standard)**, then enable Auto Update for this subscription and set 15 minutes (or 1 hour) |
| Clash Verge | Click **Copy Standard Clash URL**, paste it on the **Subscriptions** page in Clash Verge, import, then enable Auto Update and set 15 minutes (or 1 hour) |
| Mihomo / other Clash clients | Copy the **Standard Clash URL**, import it, then enable subscription auto-update in the client |
| v2rayN / NekoBox / Shadowrocket | Copy the **Universal Subscription URL** (base64) and enable subscription auto-update |
| Other subscription clients | Use either URL depending on which format the client supports |

Only FlClash is offered one-click import. Clash Verge 2.6.0 and other clients should copy the URL and import manually. If the browser does not open FlClash, use **Copy Standard Clash URL** instead.

## Command Line Usage (Optional)

```powershell
cd openrung-sub

# Start the web dashboard
py -3 openrung_web.py --no-browser

# Use a different port
py -3 openrung_web.py --port 8790

# Require ?token=... on the page and subscription URLs
py -3 openrung_web.py --token mysecret

# Allow LAN access (assess the risk first)
py -3 openrung_web.py --host 0.0.0.0

# Generate static snapshots in English or Chinese (default: zh)
py -3 openrung_sub.py --once --lang en
```

Main endpoints:

- Dashboard: `http://127.0.0.1:8787/`
- Status JSON: `http://127.0.0.1:8787/api/status`
- Manual refresh: `POST http://127.0.0.1:8787/api/refresh`
- Universal subscription: `http://127.0.0.1:8787/sub`
- Standard Clash subscription: `http://127.0.0.1:8787/clash`
- Optional Mihomo auto config: `http://127.0.0.1:8787/clash-auto`
- Optional node provider: `http://127.0.0.1:8787/provider`

Add `?lang=en` or `?lang=zh` to `/clash`, `/sub`, `/api/status` and related endpoints. When `--token` is enabled, combine parameters with `&`: `/clash?token=mysecret&lang=en`.

## Repository Files

| File | Description |
| --- | --- |
| `启动OpenRung.bat` | Windows launcher: starts the service and opens the browser |
| `openrung_web.py` | Bilingual web dashboard + auto-refresh service |
| `openrung_sub.py` | Subscription generator, localized node naming, groups and routing rules |
| `openrung-sub-worker.js` | Early optional Cloudflare Worker source for remote subscriptions |
| `selftest.py` | Offline smoke tests (`python selftest.py`; no network or third-party packages required) |
| `CHANGELOG.md` | Release history |
| `preview-en.png` | Dashboard preview screenshot, English UI (mock nodes) |
| `preview.png` | Dashboard preview screenshot, Chinese UI (mock nodes) |
| `README.md` | English documentation (primary) |
| `README.zh-CN.md` | Chinese documentation |
| `LICENSE` | MIT License |

The following files are generated at runtime and contain short-lived node credentials. They are listed in `.gitignore` and are **not** committed to this repository:

| Generated file | Description |
| --- | --- |
| `openrung-sub.txt` | Static base64 snapshot produced by `python openrung_sub.py --once` |
| `openrung-clash.yaml` | Static Clash config snapshot (expires in about 1-2 hours) |
| `openrung-links.txt` | Plain-text VLESS link snapshot (expires in about 1-2 hours) |

## Requirements and Privacy

- Windows 10/11; Python 3.8 or newer available as `py -3` or `python`.
- No pip packages are required at runtime; `selftest.py` also uses only the standard library.
- No telemetry, accounts, nodes or secrets are included. At runtime the local service only contacts `broker.openrung.org`.
- The dashboard binds to `127.0.0.1` by default and is reachable only from the local machine. Use `--token` to protect page and subscription URLs; when using `--host 0.0.0.0`, assess the LAN exposure yourself.
- No live node credentials or deployment tokens are stored in this repository. Do not commit generated snapshots, tokens or `.env` files.

## Remote Worker (Optional, Experimental)

`openrung-sub-worker.js` is an early Cloudflare Worker source for remote subscriptions, exposing `/sub` and `/clash` through a Worker. It is experimental and not deployed. `*.workers.dev` may be unreachable on some networks, so a custom domain may be required.

This Worker source is from an earlier revision and does not yet include the bilingual node naming, simplified groups or domestic direct rules of the local release. Sync those changes before deploying it as a remote version. The local release does not depend on it.

## Notes and Known Limitations

- This is free bandwidth provided by a public-interest network. Do not resell it, mass-distribute node credentials or abuse the API. Do not publish live snapshots containing node credentials.
- The broker returns at most 20 nodes per request. The local service caches for 15 minutes and falls back to the last good data on transient failures such as HTTP 429.
- The local service prefers system proxy settings when contacting the broker. If the system proxy is disabled, it automatically probes common local mixed proxy ports (Clash Verge 7897, FlClash 7890, and others). You can override this with `OPENRUNG_PROXY=http://127.0.0.1:PORT`. With no reachable proxy path, a direct broker request may time out and the dashboard will report an error until connectivity returns.
- The dashboard listens only on `127.0.0.1` by default. Use `--host 0.0.0.0` only if you accept the LAN exposure.
- Static snapshots are for temporary testing only; use the local dashboard or a remote subscription for regular use.
- This project depends on a third-party public-interest service with no SLA. OpenRung nodes, APIs or domains may change or stop at any time. No nodes, bandwidth or availability are provided or guaranteed.
- AI and Streaming groups are routing conveniences, not guarantees of service availability or region unlocking.

## License and Disclaimer

- Code is released under the [MIT License](LICENSE).
- This is an unofficial third-party client tool with no affiliation, partnership or endorsement from OpenRung. The OpenRung name and related rights belong to their respective owners.
- This project does not provide proxy servers, nodes or network bandwidth and does not host user traffic. All nodes are supplied by the third-party OpenRung network.
- Follow applicable local laws, service terms and OpenRung's acceptable-use rules. The authors accept no liability for loss or damage arising from use or inability to use this software.
- If code reproduced from another handover source carries a different copyright or license notice, the original notice takes precedence.

## Documentation Languages

- English (this file): `README.md`
- Chinese: [README.zh-CN.md](README.zh-CN.md)

The web dashboard itself switches between English and Chinese at runtime; see [Interface Language](#interface-language).
