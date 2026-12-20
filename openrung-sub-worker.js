// OpenRung 自动更新订阅 — Cloudflare Worker
//
// 路由:
//   /sub      v2rayN / NekoBox / Shadowrocket 等通用 base64 订阅
//   /clash    Clash Meta (Mihomo) 配置
// 可选环境变量:
//   SUB_TOKEN    设为 xxx 后, 订阅 URL 必须带 ?token=xxx
//   RELAY_LIMIT  节点数 1-20, 默认 20
//
// 部署: dash.cloudflare.com -> Workers & Pages -> Create Worker -> 粘贴本文件 -> Deploy

const UPSTREAM = "https://broker.openrung.org/api/v1/relays?limit=";
const CACHE_TTL = 900; // 目录 not_after 为 30 分钟, 缓存 15 分钟
const CACHE_KEY = "https://openrung-sub.internal/relays-v1";

export default {
  async fetch(request, env) {
    if (request.method !== "GET") {
      return new Response("method not allowed", { status: 405 });
    }
    const url = new URL(request.url);
    if (env.SUB_TOKEN && url.searchParams.get("token") !== env.SUB_TOKEN) {
      return new Response("forbidden", { status: 403 });
    }
    let path = url.pathname;
    while (path.length > 1 && path.endsWith("/")) path = path.slice(0, -1);
    const wantsClash = path === "/clash" || path === "/clash.yaml";
    if (!wantsClash && path !== "/" && path !== "/sub") {
      return new Response("not found", { status: 404 });
    }

    const payload = await getRelays(env);
    if (!payload) {
      return new Response("upstream unavailable, try again later", { status: 502 });
    }

    const headers = {
      "cache-control": "no-store",
      "profile-update-interval": "1",
      "profile-web-page-url": "https://openrung.org/",
    };
    if (wantsClash) {
      headers["content-type"] = "text/yaml; charset=utf-8";
      return new Response(toClash(payload), { headers });
    }
    headers["content-type"] = "text/plain; charset=utf-8";
    return new Response(b64(toLinks(payload).join("\n")), { headers });
  },
};

async function getRelays(env) {
  const cache = caches.default;
  const key = new Request(CACHE_KEY);
  const hit = await cache.match(key);
  if (hit) {
    try {
      const j = await hit.json();
      if (j && j.not_after && Date.now() < Date.parse(j.not_after) - 60000) return j;
    } catch (e) {}
  }

  let limit = parseInt(env.RELAY_LIMIT || "20", 10);
  if (!Number.isFinite(limit)) limit = 20;
  limit = Math.min(20, Math.max(1, limit));

  try {
    const res = await fetch(UPSTREAM + limit, {
      headers: { "accept": "application/json", "user-agent": "openrung-sub-worker/1.0" },
    });
    if (!res.ok) return null;
    const j = await res.json();
    if (!j || !Array.isArray(j.relays)) return null;
    await cache.put(key, new Response(JSON.stringify(j), {
      headers: { "content-type": "application/json", "cache-control": "public, max-age=" + CACHE_TTL },
    }));
    return j;
  } catch (e) {
    return null;
  }
}

function usableRelays(payload) {
  return (payload.relays || []).filter(function (r) {
    return r && r.protocol === "vless-reality-vision" && r.client_id &&
      r.reality_public_key && r.public_host && r.public_port;
  });
}

function nodeName(r, i) {
  const cc = String(r.country_code || "").toUpperCase().replace(/[^A-Z]/g, "").slice(0, 2);
  const label = String(r.label || "relay").replace(/[^A-Za-z0-9._-]+/g, "-").slice(0, 40);
  return "OpenRung-" + (cc ? cc + "-" : "") + label + "-" + (i + 1);
}

function toLinks(payload) {
  return usableRelays(payload).map(function (r, i) {
    const host = String(r.public_host).indexOf(":") >= 0 ? "[" + r.public_host + "]" : r.public_host;
    const q = new URLSearchParams({
      encryption: "none",
      flow: r.flow || "xtls-rprx-vision",
      security: "reality",
      sni: r.server_name || "www.cloudflare.com",
      fp: "chrome",
      pbk: r.reality_public_key,
      sid: r.short_id || "",
      spx: "/",
      type: "tcp",
      headerType: "none",
    });
    return "vless://" + r.client_id + "@" + host + ":" + r.public_port + "?" + q.toString() + "#" + encodeURIComponent(nodeName(r, i));
  });
}

function b64(s) {
  const bytes = new TextEncoder().encode(s);
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin);
}

function yq(v) {
  return JSON.stringify(String(v));
}

function toClash(payload) {
  const relays = usableRelays(payload);
  const lines = [
    "mixed-port: 7890",
    "allow-lan: false",
    "mode: rule",
    "log-level: info",
    "ipv6: true",
    "proxies:",
  ];
  const names = [];
  relays.forEach(function (r, i) {
    const name = nodeName(r, i);
    names.push(name);
    lines.push(
      "  - name: " + yq(name),
      "    type: vless",
      "    server: " + yq(r.public_host),
      "    port: " + (Number(r.public_port) || 443),
      "    uuid: " + yq(r.client_id),
      "    network: tcp",
      "    udp: true",
      "    tls: true",
      "    flow: " + yq(r.flow || "xtls-rprx-vision"),
      "    servername: " + yq(r.server_name || "www.cloudflare.com"),
      "    client-fingerprint: chrome",
      "    reality-opts:",
      "      public-key: " + yq(r.reality_public_key),
      "      short-id: " + yq(r.short_id || "")
    );
  });
  lines.push(
    "proxy-groups:",
    "  - name: \"OpenRung\"",
    "    type: url-test",
    "    url: \"http://www.gstatic.com/generate_204\"",
    "    interval: 300",
    "    tolerance: 50",
    "    proxies:"
  );
  names.forEach(function (n) { lines.push("      - " + yq(n)); });
  lines.push(
    "rules:",
    "  - IP-CIDR,127.0.0.0/8,DIRECT,no-resolve",
    "  - IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
    "  - IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
    "  - IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
    "  - MATCH,OpenRung"
  );
  return lines.join("\n") + "\n";
}
