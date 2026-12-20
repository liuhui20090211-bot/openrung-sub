#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OpenRung 自动更新订阅生成器 (v2rayN base64 + Clash Meta YAML)

用法:
  python3 openrung_sub.py --once
      在当前目录生成 openrung-sub.txt 和 openrung-clash.yaml
  python3 openrung_sub.py --serve --port 8787
      启动本地订阅服务:
        http://127.0.0.1:8787/sub     -> v2rayN / NekoBox / Shadowrocket
        http://127.0.0.1:8787/clash   -> Clash Meta / Mihomo
      可选: --token xxx 要求 URL 带 ?token=xxx; --host 0.0.0.0 允许局域网访问

只依赖 Python 3.8+ 标准库。
"""
import argparse
import base64
import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = "https://broker.openrung.org/api/v1/relays?limit={limit}"
CACHE_TTL = 900          # 15 分钟; broker 目录 not_after 为 30 分钟
DEFAULT_LIMIT = 20
MAX_LIMIT = 20
HEALTH_CHECK_URL = "http://www.gstatic.com/generate_204"
LOCAL_PROXY_PORTS = (7897, 7890, 7891, 7892, 10808, 10809)
GROUP_NAMES = {
    "zh": {"auto": "自动选择", "ai": "AI服务", "media": "流媒体", "final": "漏网之鱼"},
    "en": {"auto": "Auto Select", "ai": "AI Services", "media": "Streaming", "final": "Final"},
}

COUNTRY_NAMES_ZH = {
    "AE": "阿联酋", "AR": "阿根廷", "AT": "奥地利", "AU": "澳大利亚",
    "BD": "孟加拉国", "BE": "比利时", "BG": "保加利亚", "BR": "巴西",
    "CA": "加拿大", "CH": "瑞士", "CL": "智利", "CN": "中国",
    "CZ": "捷克", "DE": "德国", "DK": "丹麦", "EE": "爱沙尼亚",
    "ES": "西班牙", "FI": "芬兰", "FR": "法国", "GB": "英国",
    "GR": "希腊", "HK": "香港", "HR": "克罗地亚", "HU": "匈牙利",
    "ID": "印度尼西亚", "IE": "爱尔兰", "IL": "以色列", "IN": "印度",
    "IS": "冰岛", "IT": "意大利", "JP": "日本", "KH": "柬埔寨",
    "KR": "韩国", "KZ": "哈萨克斯坦", "LA": "老挝", "LK": "斯里兰卡",
    "LT": "立陶宛", "LU": "卢森堡", "LV": "拉脱维亚", "MM": "缅甸",
    "MN": "蒙古", "MO": "澳门", "MX": "墨西哥", "MY": "马来西亚",
    "NL": "荷兰", "NO": "挪威", "NZ": "新西兰", "PH": "菲律宾",
    "PK": "巴基斯坦", "PL": "波兰", "PT": "葡萄牙", "QA": "卡塔尔",
    "RO": "罗马尼亚", "RS": "塞尔维亚", "RU": "俄罗斯", "SA": "沙特阿拉伯",
    "SE": "瑞典", "SG": "新加坡", "SI": "斯洛文尼亚", "SK": "斯洛伐克",
    "TH": "泰国", "TR": "土耳其", "TW": "台湾", "UA": "乌克兰",
    "UK": "英国", "US": "美国", "VN": "越南", "ZA": "南非",
}

CITY_NAMES_ZH = {
    "Amsterdam": "阿姆斯特丹", "Ashburn": "阿什本", "Bangkok": "曼谷",
    "Barcelona": "巴塞罗那", "Berlin": "柏林", "Brussels": "布鲁塞尔",
    "Bucharest": "布加勒斯特", "Budapest": "布达佩斯", "Chicago": "芝加哥",
    "Copenhagen": "哥本哈根", "Dallas": "达拉斯", "Dubai": "迪拜",
    "Dublin": "都柏林", "Falkenstein": "法尔肯施泰因",
    "Falkenstein/Vogtl.": "法尔肯施泰因", "Frankfurt": "法兰克福",
    "Geneva": "日内瓦", "Hanoi": "河内", "Helsinki": "赫尔辛基",
    "Ho Chi Minh City": "胡志明市", "Hong Kong": "香港", "Istanbul": "伊斯坦布尔",
    "Jakarta": "雅加达", "Kuala Lumpur": "吉隆坡", "Lisbon": "里斯本",
    "London": "伦敦", "Los Angeles": "洛杉矶", "Madrid": "马德里",
    "Manchester": "曼彻斯特", "Manila": "马尼拉", "Marseille": "马赛",
    "Melbourne": "墨尔本", "Milan": "米兰", "Montreal": "蒙特利尔",
    "Moscow": "莫斯科", "Mumbai": "孟买", "Munich": "慕尼黑",
    "New York": "纽约", "Nuremberg": "纽伦堡", "Osaka": "大阪",
    "Oslo": "奥斯陆", "Paris": "巴黎", "Prague": "布拉格",
    "Riga": "里加", "Rome": "罗马", "San Francisco": "旧金山",
    "San Jose": "圣何塞", "Seattle": "西雅图", "Seoul": "首尔",
    "Singapore": "新加坡", "Sofia": "索非亚", "Stockholm": "斯德哥尔摩",
    "Sydney": "悉尼", "Taipei": "台北", "Tallinn": "塔林",
    "Tokyo": "东京", "Toronto": "多伦多", "Vancouver": "温哥华",
    "Vienna": "维也纳", "Vilnius": "维尔纽斯", "Warsaw": "华沙",
    "Washington": "华盛顿", "Zurich": "苏黎世",
}


def _proxy_url(value):
    value = str(value or "").strip()
    if not value:
        return ""
    if "://" not in value:
        value = "http://" + value
    return value


def _proxy_reachable(proxy_url, timeout=0.3):
    try:
        parts = urllib.parse.urlsplit(proxy_url)
        if parts.scheme not in ("http", "https"):
            return False
        port = parts.port or (443 if parts.scheme == "https" else 80)
        if not parts.hostname:
            return False
        with socket.create_connection((parts.hostname, port), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


def _broker_proxy_candidates():
    """按优先级返回可能可用的 HTTP 代理。

    系统代理开启时优先用系统代理；关闭时自动探测常见本地混合端口，
    Clash Verge（7897）或 FlClash（7890）运行中也能拉到 broker。
    可用环境变量 OPENRUNG_PROXY=http://127.0.0.1:端口 手动指定。
    """
    candidates = []
    explicit = _proxy_url(os.environ.get("OPENRUNG_PROXY"))
    if explicit:
        candidates.append(explicit)
    proxies = urllib.request.getproxies()
    for key in ("https", "http"):
        value = _proxy_url(proxies.get(key))
        if value:
            candidates.append(value)
    for port in LOCAL_PROXY_PORTS:
        candidates.append("http://127.0.0.1:%d" % port)
    unique = []
    for value in candidates:
        if value not in unique:
            unique.append(value)
    return unique


def _broker_opener():
    for proxy in _broker_proxy_candidates():
        if _proxy_reachable(proxy):
            return urllib.request.build_opener(
                urllib.request.ProxyHandler({"http": proxy, "https": proxy})
            )
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def fetch_relays(limit=DEFAULT_LIMIT):
    limit = max(1, min(MAX_LIMIT, int(limit)))
    req = urllib.request.Request(
        UPSTREAM.format(limit=limit),
        headers={"Accept": "application/json", "User-Agent": "openrung-sub-python/1.0"},
    )
    with _broker_opener().open(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not isinstance(data.get("relays"), list):
        raise ValueError("unexpected broker response")
    return data


def usable(relays):
    return [
        r for r in relays
        if r.get("protocol") == "vless-reality-vision"
        and r.get("client_id") and r.get("reality_public_key")
        and r.get("public_host") and r.get("public_port")
    ]


def country_code(r):
    return "".join(
        ch for ch in str(r.get("country_code") or "").upper() if ch.isalpha()
    )[:2]


def flag_emoji(code):
    cc = "".join(ch for ch in str(code or "").upper() if ch.isalpha())[:2]
    if len(cc) == 2:
        return (chr(0x1F1E6 + ord(cc[0]) - 65)
                + chr(0x1F1E6 + ord(cc[1]) - 65))
    return "🌐"


def country_name_zh(code, fallback=""):
    cc = "".join(ch for ch in str(code or "").upper() if ch.isalpha())[:2]
    return COUNTRY_NAMES_ZH.get(cc) or str(fallback or cc or "未知地区")


def city_name_zh(city):
    city = str(city or "").strip()
    return CITY_NAMES_ZH.get(city, city)


def normalize_lang(lang, default="zh"):
    value = str(lang or "").strip().lower()
    if value.startswith("zh"):
        return "zh"
    if value.startswith("en"):
        return "en"
    return default


def node_display_name(r, i, lang="zh"):
    """网页节点列表使用：本地化国家/城市 + 序号，不重复加旗帜。"""
    lang = normalize_lang(lang)
    if lang == "zh":
        country = country_name_zh(country_code(r), r.get("country") or "")
        city = city_name_zh(r.get("city") or "")
    else:
        country = str(r.get("country") or country_code(r) or "Unknown").strip()
        city = str(r.get("city") or "").strip()
    parts = [country]
    if city and city.casefold() != country.casefold():
        parts.append(city)
    parts.append(str(i + 1))
    return "·".join(parts)


def node_name(r, i, lang="zh"):
    """订阅节点名：旗帜 + 本地化国家/城市 + 序号。"""
    return "OpenRung-" + flag_emoji(country_code(r)) + " " + node_display_name(r, i, lang)


def quote(value):
    return json.dumps(str(value), ensure_ascii=False)


def build_links(data, lang="zh"):
    links = []
    for i, r in enumerate(usable(data.get("relays") or [])):
        host = str(r["public_host"])
        if ":" in host and not host.startswith("["):
            host = "[" + host + "]"
        name = node_name(r, i, lang)
        query = "&".join([
            "encryption=none",
            "flow=" + urllib.parse.quote(str(r.get("flow") or "xtls-rprx-vision"), safe=""),
            "security=reality",
            "sni=" + urllib.parse.quote(str(r.get("server_name") or "www.cloudflare.com"), safe=""),
            "fp=chrome",
            "pbk=" + urllib.parse.quote(str(r["reality_public_key"]), safe=""),
            "sid=" + urllib.parse.quote(str(r.get("short_id") or ""), safe=""),
            "spx=%2F",
            "type=tcp",
            "headerType=none",
        ])
        links.append("vless://%s@%s:%s?%s#%s" % (
            r["client_id"], host, r["public_port"], query,
            urllib.parse.quote(name, safe=""),
        ))
    return links


def build_sub(data, lang="zh"):
    body = "\n".join(build_links(data, lang))
    return base64.b64encode(body.encode("utf-8")).decode("ascii")


DOMESTIC_DIRECT_DOMAINS = [
    "baidu.com", "bdstatic.com", "qq.com", "tencent.com", "wechat.com",
    "taobao.com", "tmall.com", "alicdn.com", "alipay.com", "1688.com",
    "jd.com", "360buyimg.com", "bilibili.com", "bilivideo.com",
    "weibo.com", "sina.com.cn", "sohu.com", "163.com", "126.com",
    "youku.com", "iqiyi.com", "douyin.com", "bytedance.com",
    "toutiao.com", "meituan.com", "dianping.com", "pinduoduo.com",
    "xiaohongshu.com", "zhihu.com", "csdn.net", "gitee.com",
    "mi.com", "xiaomi.com",
]

AI_DOMAINS = [
    "openai.com", "chatgpt.com", "oaistatic.com", "oaiusercontent.com",
    "anthropic.com", "claude.ai", "claudeusercontent.com", "perplexity.ai",
    "openrouter.ai", "huggingface.co", "poe.com", "midjourney.com",
    "x.ai", "grok.com", "gemini.google.com", "aistudio.google.com",
    "bard.google.com", "generativelanguage.googleapis.com", "ai.google.dev",
    "copilot.microsoft.com", "githubcopilot.com",
]

STREAMING_DOMAINS = [
    "youtube.com", "youtu.be", "googlevideo.com", "ytimg.com",
    "youtubei.googleapis.com", "netflix.com", "netflix.net", "nflxso.net",
    "nflxvideo.net", "disneyplus.com", "disney-plus.net", "spotify.com",
    "scdn.co", "twitch.tv", "hbomax.com", "primevideo.com",
]


def _group_lines(name, kind, members, url=None, interval=None, tolerance=None):
    lines = [
        "  - name: " + quote(name),
        "    type: " + kind,
    ]
    if url is not None:
        lines.append("    url: " + quote(url))
    if interval is not None:
        lines.append("    interval: " + str(int(interval)))
    if tolerance is not None:
        lines.append("    tolerance: " + str(int(tolerance)))
    lines.append("    proxies:")
    if members:
        lines.extend("      - " + quote(member) for member in members)
    else:
        lines.append('      - "DIRECT"')
    return lines


def build_clash(data, lang="zh"):
    lang = normalize_lang(lang)
    labels = GROUP_NAMES[lang]
    relays = usable(data.get("relays") or [])
    lines = [
        "mixed-port: 7890",
        "allow-lan: false",
        "mode: rule",
        "log-level: info",
        "ipv6: true",
        "proxies:",
    ]
    names = []
    for i, r in enumerate(relays):
        name = node_name(r, i, lang)
        names.append(name)
        lines += [
            "  - name: " + quote(name),
            "    type: vless",
            "    server: " + quote(r["public_host"]),
            "    port: " + str(int(r["public_port"])),
            "    uuid: " + quote(r["client_id"]),
            "    network: tcp",
            "    udp: true",
            "    tls: true",
            "    flow: " + quote(r.get("flow") or "xtls-rprx-vision"),
            "    servername: " + quote(r.get("server_name") or "www.cloudflare.com"),
            "    client-fingerprint: chrome",
            "    reality-opts:",
            "      public-key: " + quote(r["reality_public_key"]),
            "      short-id: " + quote(r.get("short_id") or ""),
        ]

    group_defs = [
        ("OpenRung", "select", [labels["auto"], "DIRECT"] + names,
         None, None, None),
        (labels["auto"], "url-test", names, HEALTH_CHECK_URL, 300, 50),
        (labels["ai"], "select", [labels["auto"], "OpenRung"] + names,
         None, None, None),
        (labels["media"], "select", [labels["auto"], "OpenRung", "DIRECT"] + names,
         None, None, None),
        (labels["final"], "select", ["OpenRung", labels["auto"], "DIRECT"] + names,
         None, None, None),
    ]
    lines.append("proxy-groups:")
    for group_def in group_defs:
        lines += _group_lines(*group_def)

    rules = [
        "IP-CIDR,127.0.0.0/8,DIRECT,no-resolve",
        "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
        "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
        "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
        "IP-CIDR6,::1/128,DIRECT,no-resolve",
        "IP-CIDR6,fc00::/7,DIRECT,no-resolve",
        "IP-CIDR6,fe80::/10,DIRECT,no-resolve",
        "DOMAIN,localhost,DIRECT",
        "DOMAIN-SUFFIX,local,DIRECT",
        "DOMAIN-SUFFIX,lan,DIRECT",
        "GEOSITE,cn,DIRECT",
        "DOMAIN-SUFFIX,cn,DIRECT",
    ]
    rules += ["DOMAIN-SUFFIX,%s,DIRECT" % d for d in DOMESTIC_DIRECT_DOMAINS]
    rules += ["DOMAIN-SUFFIX,%s,%s" % (d, labels["ai"]) for d in AI_DOMAINS]
    rules += ["DOMAIN-SUFFIX,%s,%s" % (d, labels["media"]) for d in STREAMING_DOMAINS]
    rules += [
        "GEOIP,CN,DIRECT",
        "MATCH," + labels["final"],
    ]
    lines.append("rules:")
    lines += ["  - " + rule for rule in rules]
    return "\n".join(lines) + "\n"


class Store:
    def __init__(self, limit):
        self.limit = limit
        self.lock = threading.Lock()
        self.data = None
        self.fetched_at = 0.0

    def get(self):
        with self.lock:
            if self.data is not None and time.time() - self.fetched_at < CACHE_TTL:
                return self.data
            try:
                data = fetch_relays(self.limit)
            except Exception as exc:  # 上游 429 / 断网时退回旧数据
                if self.data is not None:
                    print("refresh failed: %s" % exc, file=sys.stderr)
                    return self.data
                raise
            self.data = data
            self.fetched_at = time.time()
            return data


def make_handler(store, token):
    class Handler(BaseHTTPRequestHandler):
        server_version = "OpenRungSub/1.0"

        def log_message(self, fmt, *args):
            pass

        def send_text(self, code, body, ctype):
            raw = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Profile-Update-Interval", "1")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            if token and (qs.get("token") or [""])[0] != token:
                self.send_text(403, "forbidden\n", "text/plain; charset=utf-8")
                return
            path = parsed.path.rstrip("/") or "/"
            if path not in ("/", "/sub", "/clash", "/clash.yaml"):
                self.send_text(404, "not found\n", "text/plain; charset=utf-8")
                return
            lang = normalize_lang((qs.get("lang") or [""])[0])
            try:
                data = store.get()
            except Exception as exc:
                self.send_text(502, "upstream unavailable: %s\n" % exc, "text/plain; charset=utf-8")
                return
            if path in ("/clash", "/clash.yaml"):
                self.send_text(200, build_clash(data, lang), "text/yaml; charset=utf-8")
            else:
                self.send_text(200, build_sub(data, lang), "text/plain; charset=utf-8")

    return Handler


def main():
    parser = argparse.ArgumentParser(description="OpenRung 自动更新订阅生成器")
    parser.add_argument("--once", action="store_true", help="生成静态订阅文件后退出")
    parser.add_argument("--serve", action="store_true", help="启动本地 HTTP 订阅服务")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址 (默认 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8787, help="监听端口 (默认 8787)")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="节点数 1-20")
    parser.add_argument("--token", default="", help="订阅 URL 需要带 ?token=...")
    parser.add_argument("--lang", choices=("zh", "en"), default="zh", help="节点和分组显示语言 (默认 zh)")
    args = parser.parse_args()

    if args.once:
        data = fetch_relays(args.limit)
        with open("openrung-sub.txt", "w", encoding="utf-8") as fh:
            fh.write(build_sub(data, args.lang))
        with open("openrung-clash.yaml", "w", encoding="utf-8") as fh:
            fh.write(build_clash(data, args.lang))
        print("wrote openrung-sub.txt and openrung-clash.yaml")
        return

    if not args.serve:
        parser.print_help()
        return

    store = Store(args.limit)

    def refresher():
        while True:
            time.sleep(CACHE_TTL + 5)
            try:
                store.get()
            except Exception:
                pass

    threading.Thread(target=refresher, daemon=True).start()
    httpd = ThreadingHTTPServer((args.host, args.port), make_handler(store, args.token))
    base = "http://%s:%d" % (args.host, args.port)
    suffix = ("?token=" + args.token) if args.token else ""
    print("OpenRung subscription server: " + base)
    print("  v2rayN / NekoBox / Shadowrocket : " + base + "/sub" + suffix)
    print("  Clash Meta / Mihomo             : " + base + "/clash" + suffix)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
