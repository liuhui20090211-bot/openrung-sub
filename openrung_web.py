#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OpenRung 本地网页面板 + 自动更新订阅服务。

默认监听 127.0.0.1:8787，并自动打开浏览器。
页面提供：
  /                 中文控制面板
  /api/status       当前节点、到期时间、刷新状态（JSON）
  /api/refresh      手动刷新（POST，60 秒冷却）
  /sub              v2rayN / NekoBox / Shadowrocket 通用 base64 订阅
  /clash            标准 Clash Meta / Mihomo 订阅（客户端自动更新即可刷新）
  /clash-auto       （可选）Mihomo proxy-provider 配置，节点每 15 分钟自动刷新
  /provider         /clash-auto 使用的节点提供者 YAML
  /health           健康检查

只依赖 Python 3.8+ 标准库。
"""
import argparse
import json
import socket
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import openrung_sub as core

CACHE_TTL = core.CACHE_TTL          # 900 秒，保持与交接书一致
MANUAL_COOLDOWN = 60                # 手动刷新冷却，避免反复请求 broker
DEFAULT_PORT = 8787


class CooldownError(Exception):
    def __init__(self, retry_after):
        super().__init__("refresh cooldown")
        self.retry_after = retry_after


def _iso(timestamp):
    if not timestamp:
        return ""
    return datetime.fromtimestamp(timestamp, timezone.utc).replace(
        microsecond=0
    ).isoformat().replace("+00:00", "Z")


def _parse_iso(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def node_expiry_timestamp(data):
    """UUID 每小时轮换，当前小时和前一小时都可用。

    broker 的 server_time 所在小时的 UUID 在下一小时仍会被接受，
    所以这批节点凭证的保守到期时间是“下一个整点 + 1 小时”。
    """
    server_time = _parse_iso(data.get("server_time")) or datetime.now(timezone.utc)
    next_hour = server_time.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    return (next_hour + timedelta(hours=1)).timestamp()


def not_after_timestamp(data):
    dt = _parse_iso(data.get("not_after"))
    return dt.timestamp() if dt else 0.0


def build_provider(data, lang="zh"):
    """只包含 proxies: 的 Mihomo provider 文件。"""
    cfg = core.build_clash(data, lang)
    start = cfg.index("proxies:\n")
    end = cfg.index("proxy-groups:\n", start)
    return cfg[start:end]


def build_clash_auto(data, provider_url):
    """Clash/Mihomo 配置：节点由 proxy-provider 每 15 分钟自动刷新。"""
    lines = [
        "mixed-port: 7890",
        "allow-lan: false",
        "mode: rule",
        "log-level: info",
        "ipv6: true",
        "proxy-providers:",
        "  openrung:",
        "    type: http",
        "    url: " + core.quote(provider_url),
        "    path: \"./openrung-provider.yaml\"",
        "    interval: 900",
        "    health-check:",
        "      enable: true",
        "      url: \"http://www.gstatic.com/generate_204\"",
        "      interval: 300",
        "      lazy: false",
        "proxy-groups:",
        "  - name: \"OpenRung\"",
        "    type: url-test",
        "    url: \"http://www.gstatic.com/generate_204\"",
        "    interval: 300",
        "    tolerance: 50",
        "    use:",
        "      - openrung",
        "rules:",
        "  - IP-CIDR,127.0.0.0/8,DIRECT,no-resolve",
        "  - IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
        "  - IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
        "  - IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
        "  - MATCH,OpenRung",
    ]
    return "\n".join(lines) + "\n"


class Store:
    def __init__(self, limit):
        self.limit = max(1, min(core.MAX_LIMIT, int(limit)))
        self.lock = threading.Lock()
        self.data = None
        self.fetched_at = 0.0
        self.last_error = ""

    def get(self, force=False):
        with self.lock:
            now = time.time()
            if self.data is not None and not force and now - self.fetched_at < CACHE_TTL:
                return self.data
            if force and self.data is not None:
                remaining = MANUAL_COOLDOWN - (now - self.fetched_at)
                if remaining > 0:
                    raise CooldownError(max(1, int(remaining + 0.999)))
            try:
                data = core.fetch_relays(self.limit)
            except Exception as exc:
                self.last_error = str(exc)
                if self.data is not None:
                    return self.data
                raise
            self.data = data
            self.fetched_at = time.time()
            self.last_error = ""
            return data

    def status(self, lang="zh"):
        lang = core.normalize_lang(lang)
        with self.lock:
            data = self.data
            fetched_at = self.fetched_at
            last_error = self.last_error
        now = time.time()
        if data is None:
            return {
                "ok": False,
                "service": "openrung-sub-web",
                "error": last_error or (
                    "还没有拉到节点，请稍后重试" if lang == "zh"
                    else "No nodes fetched yet. Please try again shortly."
                ),
                "node_count": 0,
            }
        relays = core.usable(data.get("relays") or [])
        countries = {}
        country_names = {}
        nodes = []
        for i, relay in enumerate(relays):
            code = core.country_code(relay) or "??"
            countries[code] = countries.get(code, 0) + 1
            if lang == "zh":
                country = core.country_name_zh(code, relay.get("country") or "")
                city = core.city_name_zh(relay.get("city") or "")
            else:
                country = str(relay.get("country") or code).strip()
                city = str(relay.get("city") or "").strip()
            country_names.setdefault(code, country)
            nodes.append({
                "name": core.node_display_name(relay, i, lang),
                "country_code": code,
                "country": country,
                "city": city,
                "host": relay.get("public_host") or "",
                "port": relay.get("public_port") or "",
            })
        expiry = node_expiry_timestamp(data)
        not_after = not_after_timestamp(data)
        next_refresh = fetched_at + CACHE_TTL
        return {
            "ok": True,
            "service": "openrung-sub-web",
            "node_count": len(relays),
            "countries": [
                {
                    "code": code,
                    "name": core.country_name_zh(code) if lang == "zh" else country_names.get(code, code),
                    "count": count,
                }
                for code, count in sorted(countries.items(), key=lambda item: (-item[1], item[0]))
            ],
            "nodes": nodes,
            "fetched_at": fetched_at,
            "fetched_at_iso": _iso(fetched_at),
            "next_refresh_at": next_refresh,
            "next_refresh_iso": _iso(next_refresh),
            "not_after": not_after,
            "not_after_iso": _iso(not_after),
            "node_expires_at": expiry,
            "node_expires_iso": _iso(expiry),
            "node_expires_in": max(0, int(expiry - now)),
            "directory_expires_in": max(0, int(not_after - now)) if not_after else 0,
            "stale": now >= expiry,
            "last_error": last_error,
            "manual_cooldown_remaining": max(0, int(MANUAL_COOLDOWN - (now - fetched_at))),
            "cache_ttl": CACHE_TTL,
            "provider_interval": 900,
            "source": "https://broker.openrung.org/api/v1/relays",
        }


HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OpenRung Auto Subscription</title>
<style>
  :root {
    --bg: #f3f6fb;
    --card: #ffffff;
    --text: #142033;
    --muted: #61708a;
    --line: #e4eaf3;
    --primary: #2563eb;
    --primary-dark: #1d4ed8;
    --green: #059669;
    --green-bg: #e8f8f0;
    --amber: #b45309;
    --amber-bg: #fff7e6;
    --red: #b91c1c;
    --red-bg: #fef2f2;
    --shadow: 0 10px 30px rgba(24, 39, 75, .07);
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    color: var(--text);
    background: radial-gradient(1200px 500px at 15% -10%, #dbeafe 0, transparent 55%), var(--bg);
    font-family: system-ui, -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif;
    line-height: 1.65;
  }
  code { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; }
  a { color: inherit; }
  .shell { width: min(1080px, calc(100% - 32px)); margin: 0 auto; padding: 30px 0 50px; }
  .hero {
    display: flex; align-items: flex-start; justify-content: space-between; gap: 20px;
    padding: 28px; border-radius: 22px; color: #fff; box-shadow: var(--shadow);
    background: linear-gradient(135deg, #1e3a8a 0%, #2563eb 55%, #0ea5e9 100%);
  }
  .brand { display: flex; gap: 14px; align-items: center; }
  .logo {
    width: 52px; height: 52px; border-radius: 16px; display: grid; place-items: center;
    background: rgba(255,255,255,.18); border: 1px solid rgba(255,255,255,.35);
    font-weight: 800; font-size: 18px; letter-spacing: .5px;
  }
  h1 { margin: 0; font-size: clamp(22px, 3vw, 30px); line-height: 1.25; }
  .hero p { margin: 4px 0 0; color: rgba(255,255,255,.78); }
  .hero-side { display: flex; flex-direction: column; align-items: flex-end; gap: 8px; }
  .lang-toggle {
    white-space: nowrap; padding: 7px 12px; border-radius: 999px; font: inherit; font-size: 13px;
    font-weight: 600; color: #fff; background: rgba(255,255,255,.18);
    border: 1px solid rgba(255,255,255,.38); cursor: pointer;
  }
  .lang-toggle:hover { background: rgba(255,255,255,.3); }
  .pill {
    white-space: nowrap; padding: 7px 12px; border-radius: 999px; font-size: 13px;
    background: rgba(255,255,255,.16); border: 1px solid rgba(255,255,255,.28);
  }
  .pill.ok { background: #dcfce7; color: #166534; border-color: #bbf7d0; }
  .pill.err { background: #fee2e2; color: #991b1b; border-color: #fecaca; }
  .notice {
    margin-top: 16px; padding: 14px 18px; border-radius: 14px; background: #fff;
    border: 1px solid #dbeafe; color: #334155; box-shadow: var(--shadow); font-size: 14px;
  }
  .notice strong { color: #1d4ed8; }
  .stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-top: 16px; }
  .card {
    background: var(--card); border: 1px solid var(--line); border-radius: 18px;
    box-shadow: var(--shadow); padding: 20px; margin-top: 16px;
  }
  .stat { margin-top: 0; padding: 18px; }
  .stat span { display: block; color: var(--muted); font-size: 13px; }
  .stat strong { display: block; margin: 6px 0 2px; font-size: 22px; line-height: 1.25; }
  .stat small { color: var(--muted); font-size: 12px; }
  h2 { margin: 0 0 8px; font-size: 19px; }
  .card > p { margin: 0 0 14px; color: var(--muted); }
  .actions { display: flex; flex-wrap: wrap; gap: 10px; }
  .btn {
    display: inline-flex; align-items: center; justify-content: center; gap: 6px;
    min-height: 42px; padding: 9px 15px; border-radius: 11px; border: 1px solid var(--line);
    background: #fff; color: var(--text); font: inherit; font-size: 14px; font-weight: 600;
    text-decoration: none; cursor: pointer; transition: .15s ease;
  }
  .btn:hover { transform: translateY(-1px); border-color: #bfdbfe; box-shadow: 0 5px 14px rgba(37,99,235,.12); }
  .btn.primary { background: var(--primary); color: #fff; border-color: var(--primary); }
  .btn.primary:hover { background: var(--primary-dark); }
  .btn.ghost { background: #f8fafc; }
  .btn.small { min-height: 34px; padding: 6px 11px; font-size: 13px; }
  .btn:disabled { opacity: .55; cursor: not-allowed; transform: none; box-shadow: none; }
  .hint { margin: 12px 0 0; color: var(--muted); font-size: 13px; }
  .steps { margin-top: 14px; padding: 14px 18px; border-radius: 13px; background: #f8fafc; border: 1px solid var(--line); }
  .steps ol { margin: 0; padding-left: 22px; color: #334155; }
  .steps li { margin: 4px 0; }
  .explain-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }
  .explain-grid > div { padding: 14px; border-radius: 13px; background: #f8fafc; border: 1px solid var(--line); }
  .explain-grid b { display: block; margin-bottom: 4px; }
  .explain-grid p { margin: 0; color: var(--muted); font-size: 13px; }
  .card-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
  .node-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .node {
    display: flex; align-items: center; gap: 10px; padding: 10px 12px; border-radius: 11px;
    background: #f8fafc; border: 1px solid var(--line); min-width: 0;
  }
  .flag { font-size: 18px; line-height: 1; }
  .node-main { min-width: 0; }
  .node-name { font-weight: 650; font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .node-meta { color: var(--muted); font-size: 11px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .empty { color: var(--muted); padding: 14px; text-align: center; grid-column: 1 / -1; }
  footer { margin-top: 18px; color: var(--muted); font-size: 12px; text-align: center; }
  .toast {
    position: fixed; left: 50%; bottom: 28px; transform: translateX(-50%) translateY(20px);
    opacity: 0; pointer-events: none; transition: .2s ease; z-index: 10;
    background: #0f172a; color: #fff; padding: 10px 16px; border-radius: 999px;
    box-shadow: 0 8px 24px rgba(15,23,42,.25); font-size: 13px;
  }
  .toast.show { opacity: 1; transform: translateX(-50%) translateY(0); }
  .warn { color: var(--amber); }
  .error-box {
    margin-top: 16px; padding: 14px 18px; border-radius: 14px; background: var(--red-bg);
    border: 1px solid #fecaca; color: var(--red); display: none;
  }
  @media (max-width: 820px) {
    .stats { grid-template-columns: repeat(2, 1fr); }
    .explain-grid { grid-template-columns: 1fr; }
    .hero { flex-direction: column; }
    .hero-side { flex-direction: row; align-items: center; flex-wrap: wrap; }
  }
  @media (max-width: 560px) {
    .shell { width: min(100% - 20px, 1080px); padding-top: 14px; }
    .hero { padding: 20px; }
    .stats { grid-template-columns: 1fr; }
    .node-list { grid-template-columns: 1fr; }
    .card { padding: 16px; }
  }
</style>
</head>
<body>
<main class="shell">
  <header class="hero">
    <div class="brand">
      <div class="logo">OR</div>
      <div>
        <h1 data-i18n="appTitle">OpenRung 自动订阅</h1>
        <p data-i18n="subtitle">公益中继 · 节点自动更新 · 一键导入</p>
      </div>
    </div>
    <div class="hero-side">
      <button id="langToggle" class="lang-toggle" type="button">English</button>
      <div id="statusPill" class="pill">正在连接本地服务...</div>
    </div>
  </header>

  <div class="notice">
    <strong data-i18n="noticeLabel">先说明：</strong><span data-i18n="noticeText">OpenRung 是由美国 501(c)(3) 非营利基金会运营的免费开源中继网络，不是商业 VPN。它只覆盖直连 VLESS + REALITY + Vision；节点凭证每小时轮换，静态订阅通常只能维持 1–2 小时。本页面运行在你自己的电脑上，会自动向 broker 重新拉取节点。</span>
  </div>

  <div id="errorBox" class="error-box"></div>

  <section class="stats">
    <div class="card stat">
      <span data-i18n="statNodes">可用节点</span>
      <strong id="nodeCount">-</strong>
      <small id="countries">-</small>
    </div>
    <div class="card stat">
      <span data-i18n="statExpiry">当前节点凭证预计到期</span>
      <strong id="expiryTime">-</strong>
      <small id="expiryCountdown">-</small>
    </div>
    <div class="card stat">
      <span data-i18n="statNextRefresh">本地服务下次刷新</span>
      <strong id="nextRefresh">-</strong>
      <small data-i18n="statEvery15">每 15 分钟刷新一次</small>
    </div>
    <div class="card stat">
      <span data-i18n="statFetched">最近抓取</span>
      <strong id="fetchedAt">-</strong>
      <small id="sourceStatus">-</small>
    </div>
  </section>

  <section class="card">
    <h2 data-i18n="importTitle">导入订阅</h2>
    <p data-i18n-html="importIntro">默认导入的是<b>标准 Clash 订阅（<code>/clash</code>）</b>，不会修改任何客户端软件。导入后在 FlClash / Clash Verge 里打开这个订阅的「自动更新」，建议把间隔设为 15 分钟；之后客户端会自己按间隔重新请求本地订阅，每次拿到最新节点。</p>
    <div class="actions">
      <a id="importFlClash" class="btn primary" href="#" data-i18n="btnImportFlclash">一键导入 FlClash（标准订阅）</a>
      <button id="copyClash" class="btn" type="button" data-i18n="btnCopyClash">复制标准 Clash 订阅地址</button>
      <button id="copySub" class="btn" type="button" data-i18n="btnCopySub">复制通用订阅地址</button>
      <a id="downloadClash" class="btn ghost" href="#" download="OpenRung.yaml" data-i18n="btnDownload">下载标准 Clash 配置</a>
    </div>
    <p class="hint" data-i18n-html="hintFlclash"><b>FlClash：</b>点击「一键导入 FlClash」，走 <code>flclash://install-config?url=...</code> 协议自动打开并导入。</p>
    <p class="hint" data-i18n-html="hintClashVerge"><b>Clash Verge：</b>点击「复制标准 Clash 订阅地址」，在 Clash Verge 的「订阅」页面粘贴地址并导入。Clash Verge 2.6.0 在运行中会忽略 <code>clash-verge://install-config</code> 的导入参数，只会把窗口激活，所以这里不提供它的一键导入。</p>
    <p class="hint" data-i18n-html="hintGroups"><b>内置分组：</b>OpenRung（总开关，默认自动选择）、自动选择（最低延迟）、AI服务、流媒体、漏网之鱼。可在 FlClash 的代理分组里按需切换；国内网站默认直连。</p>
    <div class="steps">
      <ol>
        <li data-i18n-html="step1"><b>FlClash：</b>点「一键导入 FlClash」，浏览器询问是否打开时选择允许，然后在 FlClash 里确认导入。</li>
        <li data-i18n-html="step2"><b>Clash Verge：</b>点「复制标准 Clash 订阅地址」，打开 Clash Verge 的「订阅」页面，粘贴地址并导入。</li>
        <li data-i18n-html="step3">打开刚导入订阅的「自动更新」，把间隔设为 15 分钟（客户端只提供整小时档时，选 1 小时也够用）。</li>
        <li data-i18n-html="step4"><b>保持本页面和启动窗口运行</b>；关闭窗口后本地订阅地址会失效。</li>
      </ol>
    </div>
  </section>

  <section class="card">
    <h2 data-i18n="expiryTitle">有效期说明</h2>
    <div class="explain-grid">
      <div>
        <b data-i18n="expiryCard1">当前节点凭证</b>
        <p id="expiryExplain">-</p>
      </div>
      <div>
        <b data-i18n="expiryCard2">broker 目录快照</b>
        <p id="directoryExplain">-</p>
      </div>
      <div>
        <b data-i18n="expiryCard3">为什么静态订阅会过期</b>
        <p data-i18n="expiryWhy">OpenRung 的 UUID 每小时轮换，当前小时和前一小时都会被接受。因此一份静态快照通常只能活 1–2 小时；本页面提供的动态订阅地址会在客户端每次请求时返回最新节点，只要客户端至少每小时更新一次就能持续使用。</p>
      </div>
    </div>
  </section>

  <section class="card">
    <div class="card-head">
      <h2 data-i18n="nodesTitle">节点列表</h2>
      <button id="refreshBtn" class="btn small" type="button" data-i18n="refreshNow">立即刷新</button>
    </div>
    <div id="nodeList" class="node-list"><div class="empty" data-i18n="loadingNodes">正在加载节点...</div></div>
  </section>

  <footer data-i18n="footer">
    OpenRung 是基金会与志愿者提供的免费带宽。不要转卖、公开群发或刷接口。本页面只负责本地拉取和转换，不改变 OpenRung 的公益属性。
  </footer>
</main>
<div id="toast" class="toast"></div>
<script>
(function () {
  "use strict";
  const $ = function (id) { return document.getElementById(id); };
  const pageParams = new URLSearchParams(location.search);
  const token = pageParams.get("token") || "";
  const queryLang = (pageParams.get("lang") || "").toLowerCase();
  const I18N = { zh: {}, en: {} };
  let storedLang = "";
  try { storedLang = localStorage.getItem("openrung.lang") || ""; } catch (e) {}
  let lang = queryLang.indexOf("zh") === 0 ? "zh"
    : queryLang.indexOf("en") === 0 ? "en"
    : (storedLang === "zh" || storedLang === "en") ? storedLang
    : ((navigator.language || "en").toLowerCase().indexOf("zh") === 0 ? "zh" : "en");
  const base = location.origin;
  let lastStatus = null;
  let toastTimer = null;

  function t(key, values) {
    let text = I18N[lang][key];
    if (text === undefined) text = I18N.zh[key];
    if (text === undefined) return key;
    if (values) {
      text = text.replace(/\{(\w+)\}/g, function (_, name) {
        return values[name] === undefined ? "" : String(values[name]);
      });
    }
    return text;
  }

  function apiQuery(value) {
    const p = new URLSearchParams();
    if (token) p.set("token", token);
    p.set("lang", value);
    return "?" + p.toString();
  }

  Object.assign(I18N.zh, {
    appTitle: "OpenRung 自动订阅",
    subtitle: "公益中继 · 节点自动更新 · 一键导入",
    connecting: "正在连接本地服务...",
    noticeLabel: "先说明：",
    noticeText: "OpenRung 是由美国 501(c)(3) 非营利基金会运营的免费开源中继网络，不是商业 VPN。它只覆盖直连 VLESS + REALITY + Vision；节点凭证每小时轮换，静态订阅通常只能维持 1–2 小时。本页面运行在你自己的电脑上，会自动向 broker 重新拉取节点。",
    statNodes: "可用节点",
    statExpiry: "当前节点凭证预计到期",
    statNextRefresh: "本地服务下次刷新",
    statEvery15: "每 15 分钟刷新一次",
    statFetched: "最近抓取",
    importTitle: "导入订阅",
    refreshNow: "立即刷新",
    refreshing: "刷新中...",
    loadingNodes: "正在加载节点...",
    nodesTitle: "节点列表",
    expiryTitle: "有效期说明",
    langButton: "English",
    langTitle: "Switch to English"
  });

  Object.assign(I18N.zh, {
    importIntro: "默认导入的是<b>标准 Clash 订阅（<code>/clash</code>）</b>，不会修改任何客户端软件。导入后在 FlClash / Clash Verge 里打开这个订阅的「自动更新」，建议把间隔设为 15 分钟；之后客户端会自己按间隔重新请求本地订阅，每次拿到最新节点。",
    btnImportFlclash: "一键导入 FlClash（标准订阅）",
    btnCopyClash: "复制标准 Clash 订阅地址",
    btnCopySub: "复制通用订阅地址",
    btnDownload: "下载标准 Clash 配置",
    hintFlclash: "<b>FlClash：</b>点击「一键导入 FlClash」，走 <code>flclash://install-config?url=...</code> 协议自动打开并导入。",
    hintClashVerge: "<b>Clash Verge：</b>点击「复制标准 Clash 订阅地址」，在 Clash Verge 的「订阅」页面粘贴地址并导入。Clash Verge 2.6.0 在运行中会忽略 <code>clash-verge://install-config</code> 的导入参数，只会把窗口激活，所以这里不提供它的一键导入。",
    hintGroups: "<b>内置分组：</b>OpenRung（总开关，默认自动选择）、自动选择（最低延迟）、AI服务、流媒体、漏网之鱼。可在 FlClash 的代理分组里按需切换；国内网站默认直连。"
  });

  Object.assign(I18N.zh, {
    step1: "<b>FlClash：</b>点「一键导入 FlClash」，浏览器询问是否打开时选择允许，然后在 FlClash 里确认导入。",
    step2: "<b>Clash Verge：</b>点「复制标准 Clash 订阅地址」，打开 Clash Verge 的「订阅」页面，粘贴地址并导入。",
    step3: "打开刚导入订阅的「自动更新」，把间隔设为 15 分钟（客户端只提供整小时档时，选 1 小时也够用）。",
    step4: "<b>保持本页面和启动窗口运行</b>；关闭窗口后本地订阅地址会失效。",
    expiryCard1: "当前节点凭证",
    expiryCard2: "broker 目录快照",
    expiryCard3: "为什么静态订阅会过期",
    expiryWhy: "OpenRung 的 UUID 每小时轮换，当前小时和前一小时都会被接受。因此一份静态快照通常只能活 1–2 小时；本页面提供的动态订阅地址会在客户端每次请求时返回最新节点，只要客户端至少每小时更新一次就能持续使用。",
    footer: "OpenRung 是基金会与志愿者提供的免费带宽。不要转卖、公开群发或刷接口。本页面只负责本地拉取和转换，不改变 OpenRung 的公益属性。"
  });

  Object.assign(I18N.zh, {
    connectionFailed: "连接失败",
    statusStale: "节点凭证已到期",
    statusOk: "服务正常",
    sourceVia: "来自 broker.openrung.org",
    sourceFailure: "最近刷新失败：{error}",
    loadNodesError: "无法读取节点，请检查网络后点击刷新。",
    loadServiceError: "无法读取本地服务：{error}",
    emptyNodes: "当前没有可用节点",
    expired: "已到期",
    expiredWaiting: "已到期，等待自动刷新",
    remaining: "还剩 {duration}",
    durationHours: "{hours} 小时 {minutes} 分",
    durationMinutes: "{minutes} 分 {seconds} 秒",
    durationSeconds: "{seconds} 秒",
    cooldown: "冷却 {seconds}s"
  });

  Object.assign(I18N.zh, {
    expiryExplain: "当前这批节点凭证预计有效至 {time}，还剩 {duration}。本地服务会持续刷新节点缓存，客户端按设定间隔拉取即可。",
    directoryExplain: "broker 返回的目录快照建议在 {time} 前刷新（还剩 {duration}）。",
    refreshFailed: "刷新失败：{error}",
    refreshTooFast: "刷新太快了，请 {seconds} 秒后再试",
    nodesUpdated: "节点已更新",
    labelClash: "标准 Clash 订阅地址",
    labelSub: "通用订阅地址",
    copied: "{label}已复制",
    copyFailed: "复制失败，请手动复制：{text}"
  });

  Object.assign(I18N.en, {
    appTitle: "OpenRung Auto Subscription",
    subtitle: "Public-interest relays · Auto-updating nodes · One-click import",
    connecting: "Connecting to local service...",
    noticeLabel: "Note:",
    noticeText: "OpenRung is a free, open-source relay network run by a US 501(c)(3) nonprofit foundation; it is not a commercial VPN. It only covers direct VLESS + REALITY + Vision relays. Node credentials rotate hourly, so a static subscription usually lasts only 1–2 hours. This page runs on your own computer and automatically fetches fresh nodes from the broker.",
    statNodes: "Available Nodes",
    statExpiry: "Current Credential Expiry",
    statNextRefresh: "Next Local Refresh",
    statEvery15: "Refreshes every 15 minutes",
    statFetched: "Last Fetched",
    importTitle: "Import Subscription",
    refreshNow: "Refresh Now",
    refreshing: "Refreshing...",
    loadingNodes: "Loading nodes...",
    nodesTitle: "Nodes",
    expiryTitle: "Expiry Details",
    langButton: "中文",
    langTitle: "切换到中文"
  });

  Object.assign(I18N.en, {
    importIntro: "The default import is a <b>standard Clash subscription (<code>/clash</code>)</b>; no client software is modified. After importing, turn on <b>Auto Update</b> for this subscription in FlClash / Clash Verge and set the interval to <b>15 minutes</b>. The client then re-fetches the local subscription at that interval and always gets the latest nodes.",
    btnImportFlclash: "One-click Import to FlClash (Standard)",
    btnCopyClash: "Copy Standard Clash URL",
    btnCopySub: "Copy Universal Subscription URL",
    btnDownload: "Download Standard Clash Config",
    hintFlclash: "<b>FlClash:</b> Click “One-click Import to FlClash” to open FlClash through the <code>flclash://install-config?url=...</code> protocol and import automatically.",
    hintClashVerge: "<b>Clash Verge:</b> Click “Copy Standard Clash URL” and paste it on the <b>Subscriptions</b> page of Clash Verge to import. While already running, Clash Verge 2.6.0 ignores the <code>clash-verge://install-config</code> import parameter and only activates its window, so one-click import is not offered for Clash Verge here.",
    hintGroups: "<b>Built-in groups:</b> OpenRung (master selector, Auto Select by default), Auto Select (lowest latency), AI Services, Streaming, Final. Switch them in FlClash's proxy groups as needed; Chinese sites go DIRECT by default."
  });

  Object.assign(I18N.en, {
    step1: "<b>FlClash:</b> Click “One-click Import to FlClash”, allow the browser prompt, then confirm the import in FlClash.",
    step2: "<b>Clash Verge:</b> Click “Copy Standard Clash URL”, open the <b>Subscriptions</b> page in Clash Verge, paste the URL and import.",
    step3: "Open the imported subscription's <b>Auto Update</b> setting and set the interval to <b>15 minutes</b> (1 hour is also fine if the client only offers whole-hour options).",
    step4: "<b>Keep this page and the launcher window running.</b> Closing the window makes the local subscription URL unavailable.",
    expiryCard1: "Current Node Credentials",
    expiryCard2: "Broker Directory Snapshot",
    expiryCard3: "Why Static Subscriptions Expire",
    expiryWhy: "OpenRung UUIDs rotate every hour, and both the current hour and the previous hour are accepted. A static snapshot therefore usually lasts only 1–2 hours. The dynamic subscription served by this page returns fresh nodes on every client request, so it keeps working as long as the client updates at least once per hour.",
    footer: "OpenRung is free bandwidth provided by the foundation and volunteers. Do not resell, mass-distribute, or abuse the API. This page only fetches and converts data locally and does not change OpenRung's public-interest nature."
  });

  Object.assign(I18N.en, {
    connectionFailed: "Connection Failed",
    statusStale: "Node credentials expired",
    statusOk: "Service OK",
    sourceVia: "From broker.openrung.org",
    sourceFailure: "Last refresh failed: {error}",
    loadNodesError: "Unable to load nodes. Check your network and try refreshing.",
    loadServiceError: "Unable to read local service: {error}",
    emptyNodes: "No nodes available right now",
    expired: "Expired",
    expiredWaiting: "Expired, waiting for auto-refresh",
    remaining: "{duration} remaining",
    durationHours: "{hours}h {minutes}m",
    durationMinutes: "{minutes}m {seconds}s",
    durationSeconds: "{seconds}s",
    cooldown: "Cooldown {seconds}s"
  });

  Object.assign(I18N.en, {
    expiryExplain: "These node credentials are expected to remain valid until {time} ({duration} remaining). The local service keeps refreshing its node cache; clients only need to pull at their configured interval.",
    directoryExplain: "The broker directory snapshot recommends refreshing before {time} ({duration} remaining).",
    refreshFailed: "Refresh failed: {error}",
    refreshTooFast: "Too soon. Please wait {seconds} seconds and try again.",
    nodesUpdated: "Nodes updated",
    labelClash: "Standard Clash subscription URL",
    labelSub: "Universal subscription URL",
    copied: "Copied: {label}",
    copyFailed: "Copy failed. Please copy manually: {text}"
  });

  function toast(message) {
    const el = $("toast");
    el.textContent = message;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.remove("show"); }, 2600);
  }

  function flag(code) {
    if (!code || code.length !== 2 || code === "??") return "🌐";
    return String.fromCodePoint(0x1F1E6 + code.charCodeAt(0) - 65, 0x1F1E6 + code.charCodeAt(1) - 65);
  }

  function fmtTime(ms) {
    if (!ms) return "-";
    const d = new Date(ms);
    const pad = function (n) { return String(n).padStart(2, "0"); };
    return pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + " " + pad(d.getHours()) + ":" + pad(d.getMinutes());
  }

  function fmtDuration(seconds) {
    seconds = Math.max(0, Math.floor(seconds));
    if (seconds <= 0) return t("expired");
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = seconds % 60;
    if (h > 0) return t("durationHours", { hours: h, minutes: m });
    if (m > 0) return t("durationMinutes", { minutes: m, seconds: s });
    return t("durationSeconds", { seconds: s });
  }

  function setLink(id, href) {
    const el = $(id);
    if (el) el.href = href;
  }

  function renderLinks() {
    const lock = apiQuery(lang);
    const clashUrl = base + "/clash" + lock;
    const subUrl = base + "/sub" + lock;
    setLink("importFlClash", "flclash://install-config?url=" + encodeURIComponent(clashUrl));
    setLink("downloadClash", clashUrl);
    $("copyClash").onclick = function () { copyText(clashUrl, t("labelClash")); };
    $("copySub").onclick = function () { copyText(subUrl, t("labelSub")); };
  }

  function copyText(text, label) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { toast(t("copied", { label: label })); }, function () { fallbackCopy(text, label); });
    } else {
      fallbackCopy(text, label);
    }
  }

  function fallbackCopy(text, label) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); toast(t("copied", { label: label })); }
    catch (e) { toast(t("copyFailed", { text: text })); }
    document.body.removeChild(ta);
  }

  function updateCountdowns() {
    if (!lastStatus || !lastStatus.ok) return;
    const now = Date.now();
    const exp = lastStatus.node_expires_at * 1000;
    const left = (exp - now) / 1000;
    $("expiryCountdown").textContent = left > 0 ? t("remaining", { duration: fmtDuration(left) }) : t("expiredWaiting");
    const next = lastStatus.next_refresh_at * 1000;
    const nextLeft = (next - now) / 1000;
    $("nextRefresh").textContent = nextLeft > 0 ? fmtDuration(nextLeft) : t("refreshing");
    if (lastStatus.not_after) {
      const dirLeft = (lastStatus.not_after * 1000 - now) / 1000;
      $("directoryExplain").textContent = t("directoryExplain", {
        time: fmtTime(lastStatus.not_after * 1000),
        duration: fmtDuration(dirLeft)
      });
    }
    const remaining = Math.max(0, Math.ceil((lastStatus.fetched_at + 60) - now / 1000));
    const btn = $("refreshBtn");
    if (btn) {
      if (remaining > 0) {
        btn.disabled = true;
        btn.textContent = t("cooldown", { seconds: remaining });
      } else {
        btn.disabled = false;
        btn.textContent = t("refreshNow");
      }
    }
  }

  function render(status) {
    lastStatus = status;
    if (!status || !status.ok) {
      $("statusPill").textContent = t("connectionFailed");
      $("statusPill").className = "pill err";
      $("errorBox").style.display = "block";
      $("errorBox").textContent = (status && status.error) || t("loadNodesError");
      return;
    }
    $("errorBox").style.display = "none";
    $("statusPill").textContent = status.stale ? t("statusStale") : t("statusOk");
    $("statusPill").className = "pill " + (status.stale ? "err" : "ok");
    $("nodeCount").textContent = String(status.node_count);
    $("countries").textContent = (status.countries || []).map(function (c) {
      return flag(c.code) + " " + (c.name || c.code) + " × " + c.count;
    }).join(" · ") || "-";
    $("expiryTime").textContent = fmtTime(status.node_expires_at * 1000);
    $("expiryCountdown").textContent = status.stale ? t("expiredWaiting") : t("remaining", { duration: fmtDuration(status.node_expires_in) });
    $("nextRefresh").textContent = fmtDuration(status.next_refresh_at - Date.now() / 1000);
    $("fetchedAt").textContent = fmtTime(status.fetched_at * 1000);
    $("sourceStatus").textContent = status.last_error ? t("sourceFailure", { error: status.last_error }) : t("sourceVia");
    $("expiryExplain").textContent = t("expiryExplain", {
      time: fmtTime(status.node_expires_at * 1000),
      duration: fmtDuration(status.node_expires_in)
    });
    const list = $("nodeList");
    list.innerHTML = "";
    (status.nodes || []).forEach(function (node) {
      const item = document.createElement("div");
      item.className = "node";
      const flagEl = document.createElement("span");
      flagEl.className = "flag";
      flagEl.textContent = flag(node.country_code);
      const main = document.createElement("div");
      main.className = "node-main";
      const name = document.createElement("div");
      name.className = "node-name";
      name.textContent = node.name;
      const meta = document.createElement("div");
      meta.className = "node-meta";
      meta.textContent = [node.country, node.city, node.host + ":" + node.port].filter(Boolean).join(" · ");
      main.appendChild(name);
      main.appendChild(meta);
      item.appendChild(flagEl);
      item.appendChild(main);
      list.appendChild(item);
    });
    if (!status.nodes || status.nodes.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty";
      empty.textContent = t("emptyNodes");
      list.appendChild(empty);
    }
    updateCountdowns();
  }

  async function loadStatus() {
    try {
      const res = await fetch("/api/status" + apiQuery(lang), { cache: "no-store" });
      const status = await res.json();
      if (!res.ok) throw new Error(status.error || ("HTTP " + res.status));
      render(status);
    } catch (e) {
      $("statusPill").textContent = t("connectionFailed");
      $("statusPill").className = "pill err";
      $("errorBox").style.display = "block";
      $("errorBox").textContent = t("loadServiceError", { error: e.message });
    }
  }

  async function manualRefresh() {
    const btn = $("refreshBtn");
    btn.disabled = true;
    btn.textContent = t("refreshing");
    try {
      const res = await fetch("/api/refresh" + apiQuery(lang), { method: "POST" });
      const data = await res.json();
      if (res.status === 429) {
        toast(t("refreshTooFast", { seconds: data.retry_after || 60 }));
        loadStatus();
        return;
      }
      if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
      render(data);
      toast(t("nodesUpdated"));
    } catch (e) {
      toast(t("refreshFailed", { error: e.message }));
    }
  }

  function applyLanguage() {
    document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
    document.title = t("appTitle");
    document.querySelectorAll("[data-i18n]").forEach(function (el) {
      el.textContent = t(el.getAttribute("data-i18n"));
    });
    document.querySelectorAll("[data-i18n-html]").forEach(function (el) {
      el.innerHTML = t(el.getAttribute("data-i18n-html"));
    });
    const btn = $("langToggle");
    if (btn) {
      btn.textContent = t("langButton");
      btn.title = t("langTitle");
    }
    if (!lastStatus) $("statusPill").textContent = t("connecting");
    else if (!lastStatus.ok) $("statusPill").textContent = t("connectionFailed");
  }

  function setLanguage(next) {
    lang = next === "zh" ? "zh" : "en";
    try { localStorage.setItem("openrung.lang", lang); } catch (e) {}
    applyLanguage();
    renderLinks();
    $("statusPill").textContent = t("connecting");
    loadStatus();
  }

  applyLanguage();
  renderLinks();
  $("langToggle").onclick = function () { setLanguage(lang === "zh" ? "en" : "zh"); };
  $("refreshBtn").onclick = manualRefresh;
  loadStatus();
  setInterval(loadStatus, 15000);
  setInterval(updateCountdowns, 1000);
})();
</script>
</body>
</html>
"""


def make_handler(store, token):
    class Handler(BaseHTTPRequestHandler):
        server_version = "OpenRungWeb/1.0"

        def log_message(self, fmt, *args):
            pass

        def _token_ok(self, query):
            return not token or (query.get("token") or [""])[0] == token

        def _send(self, code, body, ctype, extra_headers=None, head=False):
            if isinstance(body, str):
                raw = body.encode("utf-8")
            else:
                raw = body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for key, value in extra_headers.items():
                    self.send_header(key, value)
            self.end_headers()
            if not head:
                try:
                    self.wfile.write(raw)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def _send_json(self, code, payload, head=False):
            self._send(
                code,
                json.dumps(payload, ensure_ascii=False),
                "application/json; charset=utf-8",
                head=head,
            )

        def _base_url(self):
            host = self.headers.get("Host") or ("127.0.0.1:%d" % self.server.server_port)
            proto = self.headers.get("X-Forwarded-Proto") or "http"
            return proto + "://" + host

        def _token_query(self):
            return ("?token=" + urllib.parse.quote(token)) if token else ""

        def _lang(self, query):
            return core.normalize_lang((query.get("lang") or [""])[0])

        def _token_lang_query(self, lang):
            parts = []
            if token:
                parts.append("token=" + urllib.parse.quote(token))
            if lang:
                parts.append("lang=" + urllib.parse.quote(lang))
            return ("?" + "&".join(parts)) if parts else ""

        def _handle(self, head=False):
            parsed = urllib.parse.urlparse(self.path)
            query = urllib.parse.parse_qs(parsed.query)
            if not self._token_ok(query):
                self._send(403, "forbidden\n", "text/plain; charset=utf-8", head=head)
                return
            path = parsed.path.rstrip("/") or "/"
            lang = self._lang(query)

            if path == "/health":
                self._send_json(200, {"ok": True, "service": "openrung-sub-web"}, head=head)
                return
            if path in ("/", "/index.html"):
                self._send(200, HTML, "text/html; charset=utf-8", head=head)
                return
            if path == "/api/status":
                try:
                    store.get()
                except Exception:
                    pass
                self._send_json(200, store.status(lang), head=head)
                return
            if path == "/api/refresh":
                self._send(405, "use POST\n", "text/plain; charset=utf-8", head=head)
                return
            if path in ("/sub", "/clash", "/clash.yaml", "/clash-auto", "/provider", "/provider.yaml"):
                try:
                    data = store.get()
                except Exception as exc:
                    self._send(502, "upstream unavailable: %s\n" % exc, "text/plain; charset=utf-8", head=head)
                    return
                expiry = int(node_expiry_timestamp(data))
                if path == "/sub":
                    self._send(
                        200,
                        core.build_sub(data, lang),
                        "text/plain; charset=utf-8",
                        extra_headers={
                            "Content-Disposition": 'attachment; filename="OpenRung-sub.txt"',
                            "Profile-Update-Interval": "1",
                            "Subscription-Userinfo": "upload=0; download=0; total=0; expire=%d" % expiry,
                        },
                        head=head,
                    )
                    return
                if path == "/provider" or path == "/provider.yaml":
                    self._send(200, build_provider(data, lang), "text/yaml; charset=utf-8", head=head)
                    return
                if path == "/clash-auto":
                    provider_url = self._base_url() + "/provider" + self._token_lang_query(lang)
                    self._send(
                        200,
                        build_clash_auto(data, provider_url),
                        "text/yaml; charset=utf-8",
                        extra_headers={
                            "Content-Disposition": 'attachment; filename="OpenRung-auto.yaml"',
                            "Profile-Update-Interval": "1",
                            "Subscription-Userinfo": "upload=0; download=0; total=0; expire=0",
                        },
                        head=head,
                    )
                    return
                self._send(
                    200,
                    core.build_clash(data, lang),
                    "text/yaml; charset=utf-8",
                    extra_headers={
                        "Content-Disposition": 'attachment; filename="OpenRung.yaml"',
                        "Profile-Update-Interval": "1",
                        "Subscription-Userinfo": "upload=0; download=0; total=0; expire=%d" % expiry,
                    },
                    head=head,
                )
                return
            self._send(404, "not found\n", "text/plain; charset=utf-8", head=head)

        def do_GET(self):
            self._handle(False)

        def do_HEAD(self):
            self._handle(True)

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            query = urllib.parse.parse_qs(parsed.query)
            if not self._token_ok(query):
                self._send_json(403, {"ok": False, "error": "forbidden"})
                return
            path = parsed.path.rstrip("/") or "/"
            lang = self._lang(query)
            if path != "/api/refresh":
                self._send_json(404, {"ok": False, "error": "not found"})
                return
            try:
                store.get(force=True)
            except CooldownError as exc:
                self._send_json(429, {
                    "ok": False,
                    "error": "cooldown",
                    "retry_after": exc.retry_after,
                })
                return
            except Exception as exc:
                self._send_json(502, {"ok": False, "error": str(exc)})
                return
            self._send_json(200, store.status(lang))

    return Handler


class OpenRungHTTPServer(ThreadingHTTPServer):
    """避免 Windows 上 SO_REUSEADDR 允许两个进程同时监听同一端口。"""

    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def _probe_existing(port, token):
    suffix = ("?token=" + urllib.parse.quote(token)) if token else ""
    url = "http://127.0.0.1:%d/health%s" % (port, suffix)
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return payload.get("service") == "openrung-sub-web"
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser(description="OpenRung 本地网页订阅面板")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址 (默认 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="监听端口 (默认 8787)")
    parser.add_argument("--limit", type=int, default=core.DEFAULT_LIMIT, help="节点数 1-20")
    parser.add_argument("--token", default="", help="URL 需要带 ?token=...")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args()

    store = Store(args.limit)
    handler = make_handler(store, args.token)
    httpd = None
    actual_port = args.port
    for candidate in range(args.port, args.port + 20):
        if _probe_existing(candidate, args.token):
            url = "http://127.0.0.1:%d/%s" % (
                candidate,
                ("?token=" + urllib.parse.quote(args.token)) if args.token else "",
            )
            print("OpenRung 订阅服务已经在运行：" + url)
            if not args.no_browser:
                webbrowser.open(url)
            return 0
        try:
            httpd = OpenRungHTTPServer((args.host, candidate), handler)
            actual_port = candidate
            break
        except OSError:
            continue
    if httpd is None:
        print("无法监听端口 %d-%d，请检查端口占用。" % (args.port, args.port + 19), file=sys.stderr)
        return 1

    def refresher():
        while True:
            time.sleep(30)
            try:
                store.get()
            except Exception:
                pass

    threading.Thread(target=refresher, daemon=True).start()
    threading.Thread(target=lambda: _warm_up(store), daemon=True).start()

    display_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    suffix = ("?token=" + urllib.parse.quote(args.token)) if args.token else ""
    url = "http://%s:%d/%s" % (display_host, actual_port, suffix)
    print("OpenRung 本地订阅面板：" + url)
    print("  FlClash / Clash Verge 一键导入（标准订阅）：页面里的按钮")
    print("  通用订阅：http://%s:%d/sub%s" % (display_host, actual_port, suffix))
    print("  标准 Clash 订阅：http://%s:%d/clash%s" % (display_host, actual_port, suffix))
    print("  （可选）Mihomo 自动配置：http://%s:%d/clash-auto%s" % (display_host, actual_port, suffix))
    print("保持此窗口运行；关闭窗口即停止服务。")
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


def _warm_up(store):
    try:
        store.get()
    except Exception:
        pass


if __name__ == "__main__":
    sys.exit(main())
