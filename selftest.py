#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline smoke tests for openrung-sub.

Run from the repository root:
    python selftest.py

No network access or third-party packages are required.
"""
import base64
import unittest
import urllib.parse
from unittest import mock

import openrung_sub as core
import openrung_web as web


def sample_data():
    relays = []
    rows = [
        ("DE", "Germany", "Nuremberg", "relay-de"),
        ("GB", "United Kingdom", "London", "relay-gb"),
        ("AT", "Austria", "Vienna", "relay-at"),
    ]
    for i, (cc, country, city, label) in enumerate(rows):
        relays.append({
            "protocol": "vless-reality-vision",
            "client_id": "11111111-2222-3333-4444-55555555555%d" % i,
            "reality_public_key": "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789abcdefghijk",
            "public_host": "relay%d.example.com" % (i + 1),
            "public_port": 443,
            "country_code": cc,
            "country": country,
            "city": city,
            "label": label,
            "flow": "xtls-rprx-vision",
            "server_name": "www.cloudflare.com",
            "short_id": "abcd",
        })
    return {
        "server_time": "2026-12-21T00:00:00Z",
        "not_after": "2026-12-21T00:30:00Z",
        "relays": relays,
    }


class NamingTests(unittest.TestCase):
    def test_flag_and_chinese_country(self):
        relay = sample_data()["relays"][0]
        self.assertEqual(core.flag_emoji("DE"), "🇩🇪")
        self.assertEqual(core.country_name_zh("GB"), "英国")
        self.assertEqual(core.country_name_zh("FR"), "法国")
        self.assertEqual(core.node_display_name(relay, 0), "德国·纽伦堡·1")
        self.assertEqual(core.node_name(relay, 0), "OpenRung-🇩🇪 德国·纽伦堡·1")

    def test_unknown_country_falls_back_cleanly(self):
        relay = {"country_code": "ZZ", "country": "", "city": ""}
        self.assertEqual(core.node_display_name(relay, 2), "ZZ·3")

    def test_english_names(self):
        relay = sample_data()["relays"][0]
        self.assertEqual(core.normalize_lang("en-US"), "en")
        self.assertEqual(core.normalize_lang("zh-CN"), "zh")
        self.assertEqual(core.node_display_name(relay, 0, "en"), "Germany·Nuremberg·1")
        self.assertEqual(core.node_name(relay, 0, "en"), "OpenRung-🇩🇪 Germany·Nuremberg·1")


class SubscriptionTests(unittest.TestCase):
    def setUp(self):
        self.data = sample_data()
        self.clash = core.build_clash(self.data)
        self.clash_en = core.build_clash(self.data, "en")

    def test_standard_clash_config(self):
        self.assertIn("proxies:\n", self.clash)
        self.assertIn("proxy-groups:\n", self.clash)
        self.assertNotIn("proxy-providers:", self.clash)
        self.assertIn('  - name: "OpenRung-🇩🇪 德国·纽伦堡·1"', self.clash)

    def test_simplified_groups(self):
        for name in ("OpenRung", "自动选择", "AI服务", "流媒体", "漏网之鱼"):
            self.assertIn('  - name: "%s"' % name, self.clash)
        for removed in ("故障转移", "电报消息", "苹果服务", "微软服务"):
            self.assertNotIn(removed, self.clash)

    def test_direct_and_service_rules(self):
        for rule in (
            "  - GEOSITE,cn,DIRECT",
            "  - GEOIP,CN,DIRECT",
            "  - DOMAIN-SUFFIX,openai.com,AI服务",
            "  - DOMAIN-SUFFIX,youtube.com,流媒体",
            "  - MATCH,漏网之鱼",
        ):
            self.assertIn(rule, self.clash)

    def test_universal_links_have_chinese_names(self):
        links = core.build_links(self.data)
        self.assertEqual(len(links), 3)
        fragment = urllib.parse.unquote(links[0].split("#", 1)[1])
        self.assertEqual(fragment, "OpenRung-🇩🇪 德国·纽伦堡·1")
        decoded = base64.b64decode(core.build_sub(self.data)).decode("utf-8")
        self.assertIn("德国", urllib.parse.unquote(decoded))

    def test_english_subscription(self):
        for name in ("OpenRung", "Auto Select", "AI Services", "Streaming", "Final"):
            self.assertIn('  - name: "%s"' % name, self.clash_en)
        for rule in (
            "  - DOMAIN-SUFFIX,openai.com,AI Services",
            "  - DOMAIN-SUFFIX,youtube.com,Streaming",
            "  - MATCH,Final",
        ):
            self.assertIn(rule, self.clash_en)
        self.assertIn('  - name: "OpenRung-🇩🇪 Germany·Nuremberg·1"', self.clash_en)
        fragment = urllib.parse.unquote(core.build_links(self.data, "en")[0].split("#", 1)[1])
        self.assertEqual(fragment, "OpenRung-🇩🇪 Germany·Nuremberg·1")


class WebTests(unittest.TestCase):
    def test_status_contains_chinese_names(self):
        with mock.patch.object(core, "fetch_relays", return_value=sample_data()):
            store = web.Store(20)
            store.get()
            status = store.status()
        self.assertTrue(status["ok"])
        self.assertEqual(status["node_count"], 3)
        self.assertEqual(status["nodes"][0]["name"], "德国·纽伦堡·1")
        self.assertEqual(status["nodes"][0]["country"], "德国")
        countries = {item["code"]: item for item in status["countries"]}
        self.assertEqual(countries["DE"]["name"], "德国")
        self.assertEqual(countries["DE"]["count"], 1)
        self.assertEqual(countries["GB"]["name"], "英国")

    def test_page_uses_working_import_entries_only(self):
        self.assertIn("一键导入 FlClash（标准订阅）", web.HTML)
        self.assertIn("复制标准 Clash 订阅地址", web.HTML)
        self.assertNotIn('id="importClash"', web.HTML)
        self.assertIn("Clash Verge 2.6.0", web.HTML)
        self.assertNotIn("clash-verge://install-config?url=\" +", web.HTML)

    def test_page_has_language_toggle(self):
        self.assertIn('id="langToggle"', web.HTML)
        self.assertIn('Object.assign(I18N.zh,', web.HTML)
        self.assertIn('Object.assign(I18N.en,', web.HTML)
        self.assertIn('data-i18n="appTitle"', web.HTML)

    def test_english_status(self):
        with mock.patch.object(core, "fetch_relays", return_value=sample_data()):
            store = web.Store(20)
            store.get()
            status = store.status("en")
        self.assertTrue(status["ok"])
        self.assertEqual(status["nodes"][0]["name"], "Germany·Nuremberg·1")
        self.assertEqual(status["nodes"][0]["country"], "Germany")
        self.assertEqual(status["nodes"][0]["city"], "Nuremberg")
        countries = {item["code"]: item for item in status["countries"]}
        self.assertEqual(countries["DE"]["name"], "Germany")
        self.assertEqual(countries["GB"]["name"], "United Kingdom")

    def test_proxy_candidate_normalization(self):
        self.assertEqual(core._proxy_url("127.0.0.1:7897"), "http://127.0.0.1:7897")
        self.assertEqual(core._proxy_url(""), "")
        self.assertFalse(core._proxy_reachable("socks5://127.0.0.1:1080"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
