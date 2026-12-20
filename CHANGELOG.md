# Changelog

## v1.0.0 — 2026-12-21

First public release.

### Added

- Local Python subscription dashboard that fetches and caches OpenRung nodes every 15 minutes, with a bilingual web console.
- Runtime language switch between Chinese and English in the web dashboard (browser-language detection on first visit, saved locally). UI labels, status messages, country/city names, node names, group names and copy/import links follow the active language.
- Subscription endpoints accept `?lang=zh|en`; CLI snapshot generation accepts `--lang en|zh`.
- Standard Clash / Mihomo subscription at `/clash`, imported as an independent profile by unmodified Clash-family clients.
- Universal base64 subscription at `/sub` for v2rayN, NekoBox, Shadowrocket and similar clients.
- Localized node names with country flags, country/city names and index, for example `OpenRung-🇩🇪 德国·纽伦堡·1` or `OpenRung-🇩🇪 Germany·Nuremberg·1`.
- Simplified proxy groups in `/clash`: `OpenRung`, `Auto Select` (lowest latency), `AI Services`, `Streaming`, `Final` (Chinese names in Chinese mode).
- Direct routing for `GEOSITE,cn`, `.cn` domains, common Chinese websites, `GEOIP,CN` and private networks.
- Credential expiry time, live countdown, broker snapshot advice and a manual refresh button with a 60-second cooldown.
- Broker requests prefer the system proxy; when it is disabled the service probes common local mixed ports automatically (Clash Verge 7897, FlClash 7890 and others). `OPENRUNG_PROXY` can override the proxy manually.
- Offline smoke tests in `selftest.py` using only the standard library.
- Early optional Cloudflare Worker source for remote subscriptions.

### Changed

- The standard `/clash` subscription is the default import. The Mihomo `proxy-provider` auto configuration is no longer the default; `/clash-auto` and `/provider` remain as optional compatibility endpoints.
- Removed the non-working Clash Verge "one-click import" from the page: Clash Verge 2.6.0 only activates its window when already running and drops `clash-verge://install-config` import parameters. The page now offers Copy Standard Clash URL for manual import. FlClash one-click import remains.
- Simplified the proxy groups by removing separate fallback, Telegram, Apple and Microsoft groups; their traffic now uses the `Final` catch-all path.
- Documented English as the primary repository documentation language, with a Chinese translation in `README.zh-CN.md`.

### Known Limitations

- The computer needs a reachable network path to the broker. With no proxy and direct access blocked, the first fetch fails and the local service reports an error.
- Clients must enable their own subscription auto-update and set the interval to 15 minutes (or at most 1 hour).
- Depends on the third-party public-interest OpenRung network with no SLA; nodes, APIs or domains may change or stop at any time.
- This project does not modify client software and does not guarantee streaming or AI region unlocking.
