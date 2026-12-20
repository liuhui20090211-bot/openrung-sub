# OpenRung 本地自动更新订阅面板（电脑端）

[English](README.md) | **简体中文**

<p align="center">
  <img src="preview.png" alt="OpenRung 中文界面预览" width="360">
  <img src="preview-en.png" alt="OpenRung English UI preview" width="360">
</p>

> 非官方第三方工具，与 OpenRung 官方无隶属关系，也不代表其认可。仅供个人学习与合理使用，请遵守所在地法律法规及上游网络的公益使用规则。

OpenRung 是一个由非营利基金会运营的免费公益中继网络（不是商业 VPN）。它使用 VLESS + REALITY + Vision，只覆盖直连节点；官方 App 的 WSS/CDN 回退和 NAT 打洞无法被标准 Clash / v2rayN 客户端直接使用。

本项目是基于一份交接文档复原并扩展的电脑端本地订阅工具，包含：

- 本地 Python 订阅服务和快照生成器（只依赖 Python 标准库）
- 中英文双语网页控制台（自动刷新、到期倒计时、节点列表，右上角切换语言）
- FlClash 一键导入；Clash Verge 通过复制标准地址手动导入
- 标准 Clash / Mihomo 订阅（`/clash`，由客户端自带自动更新刷新）；可选 Mihomo `proxy-provider` 兼容配置
- Cloudflare Worker 远程订阅源码（早期可选版本，未部署）

## 最简单用法：双击 bat

双击：

```text
启动OpenRung.bat
```

它会：

1. 启动本地服务（默认 `127.0.0.1:8787`）
2. 自动打开浏览器页面
3. 页面里点击「一键导入 FlClash（标准订阅）」
4. FlClash 弹出确认后，选中 OpenRung 订阅并启用
5. 在 FlClash 里打开这个订阅的「自动更新」，间隔设为 15 分钟（或 1 小时）

不需要修改 FlClash 或其他客户端软件。

**保持这个黑色窗口开着。** 关闭窗口后本地订阅地址就失效了，FlClash 也就无法继续从本地更新节点。

如果你用的是 Clash Verge：在页面点 **「复制标准 Clash 订阅地址」**，打开 Clash Verge 的「订阅」页面，粘贴地址并导入，然后同样打开该订阅的自动更新并设为 15 分钟。Clash Verge 2.6.0 运行中不支持这个项目的一键导入，原因见下文。

## 这个网页能做什么

- 页面右上角支持 **中文 / English** 一键切换，选择会保存在浏览器里
- 显示当前可用节点数量、国家分布（本地化国家名 + 旗帜）
- 节点列表按当前语言显示中文或英文国家/城市名称
- 显示当前节点凭证预计到期时间，并每秒倒计时
- 显示 broker 目录快照建议刷新时间
- 每 15 分钟自动向 broker 重新拉取节点
- 「立即刷新」按钮：手动刷新，60 秒冷却，避免刷接口
- 订阅内置自动选择、AI服务、流媒体等分组，以及国内网站直连规则
- 「一键导入 FlClash（标准订阅）」：打开 `flclash://install-config?url=...`，导入标准 `/clash` 订阅
- 「复制标准 Clash 订阅地址」：给 Clash Verge 和其他支持标准 Clash 订阅的客户端手动导入
- 「复制通用订阅地址」：给 v2rayN / NekoBox / Shadowrocket 等
- 「下载标准 Clash 配置」：保存 YAML 后手动导入

想从桌面启动，可以右键 `启动OpenRung.bat` → 「发送到」→「桌面快捷方式」；仓库本身不包含个人桌面快捷方式。

## FlClash 到底能不能自动更新

可以，而且**不需要修改 FlClash，只要改订阅地址**：

1. 页面默认的一键导入、复制地址、下载都指向标准订阅 `/clash`。它就是一个普通的 Clash 配置，任意未修改的 FlClash、Clash Verge、Mihomo 客户端都能导入。
2. 导入后在 FlClash 里打开该订阅的「自动更新」，把间隔设为 **15 分钟**（客户端只有整小时档时选 1 小时也可以）。之后 FlClash 会自己按这个间隔重新请求本地 `/clash`，每次拿到最新节点。
3. 本地服务每 15 分钟向 broker 刷新节点缓存，所以 `/clash` 每次被请求时返回的都是当前最新快照。前提是启动窗口一直开着。

注意：FlClash 的自动更新默认间隔是 1 天，撑不过 OpenRung 的每小时 UUID 轮换，必须把间隔改短。服务器会返回 `Profile-Update-Interval` 响应头，但并非所有客户端都会采用它，请以客户端里实际显示的自动更新间隔为准。

项目里仍保留 `/clash-auto` + `/provider`（Mihomo `proxy-provider`，`interval: 900`）作为兼容旧配置的可选方式；它同样不改软件，只是把刷新交给 Mihomo 内核。正常使用标准订阅**不需要**它。

## 为什么 Clash Verge 不能一键导入？

不是链接写错，也不是 Clash Verge 坏了，而是 **Clash Verge 2.6.0 自己的单实例转发限制**：

- 安装程序确实注册了 `clash-verge://`，所以点按钮时会把已经运行的 Clash Verge 窗口激活；
- 但 Clash Verge 2.6.0 的二次启动转发代码只把 **以 `clash:` 开头** 的参数交给已经运行的实例，`clash-verge://install-config?...` 会被当成普通“显示窗口”请求，导入参数被丢掉；
- 在同时安装了 FlClash 的 Windows 环境中，`clash://` 常被 FlClash 注册占用，所以也不能把按钮改成 `clash://` 来解决；
- 日志里只看到 `Restoring the application window from a secondary instance`（恢复窗口），没有任何成功导入记录，就是这个问题。

要做到一键导入就得修改或替换 Clash Verge 软件本身，这不在本项目的做法里。所以网页把 Clash Verge 的入口改成「复制标准 Clash 订阅地址」，在 Clash Verge 的「订阅」页面粘贴地址手动导入即可。

另外注意：Clash Verge 的「导入订阅」只接受 Clash YAML 配置，**不要粘贴 `/sub` 的 base64 通用地址**；请用 `/clash` 的标准地址。

## 界面语言 / Language

- 网页右上角按钮可在 `English` 与 `中文` 之间切换；首次访问按浏览器语言自动选择，之后选择会保存在浏览器本地。
- 页面文字、动态状态、国家/城市、节点列表都按当前语言显示。
- 订阅里的节点名、分组名和规则目标也会随语言变化：

  ```text
  ?lang=zh    OpenRung-🇩🇪 德国·纽伦堡·1        分组：自动选择 / AI服务 / 流媒体 / 漏网之鱼
  ?lang=en    OpenRung-🇩🇪 Germany·Nuremberg·1  分组：Auto Select / AI Services / Streaming / Final
  ```

- 页面上的复制、导入、下载链接会自动带上当前 `lang`；切换语言后重新复制地址并在客户端更新或重新导入订阅即可。
- 直接调用接口可在 URL 加 `lang=zh` 或 `lang=en`（不写时默认 `zh`），如 `/clash?lang=en`、`/sub?lang=en`、`/api/status?lang=en`；如果同时启用了 token，用 `&` 连接，例如 `/clash?token=...&lang=en`。
- 静态快照可用 `python openrung_sub.py --once --lang en` 生成英文版本。

## 节点命名与代理分组

节点名称改为「旗帜 + 中文国家/城市 + 序号」，例如：

```text
OpenRung-🇩🇪 德国·纽伦堡·1
OpenRung-🇬🇧 英国·伦敦·2
```

中文界面下网页节点列表显示成 `德国·纽伦堡·1`，左侧带国旗；English 界面下显示成 `Germany·Nuremberg·1`。通用订阅里的 VLESS 名称使用同一套本地化命名。

`/clash` 内置以下分组，可在 FlClash 的代理分组里切换：

| 分组 | 类型 | 作用 |
| --- | --- | --- |
| `OpenRung` | select | 总开关，默认选「自动选择」，也可手动选 DIRECT 或具体节点 |
| `自动选择` | url-test | 每 5 分钟测一次延迟，自动选择最低延迟节点，容差 50ms |
| `AI服务` | select | OpenAI、ChatGPT、Claude、Gemini 等域名走这里，默认自动选择，可手动指定国家 |
| `流媒体` | select | YouTube、Netflix、Disney+、Spotify、Twitch 等，默认自动选择 |
| `漏网之鱼` | select | 兜底流量，默认走 `OpenRung` |

故障转移、电报消息、苹果服务、微软服务这几个独立分组已去掉，相关流量统一走「漏网之鱼」→ `OpenRung` → 自动选择，配置更简洁。

分流规则还包括：

- 本机、私有网段直连；
- `GEOSITE,cn`、`.cn` 域名、常见国内域名和 `GEOIP,CN` 直连；
- 海外网站和未命中规则的流量走「漏网之鱼」→ OpenRung。

注意：OpenRung 节点是通用直连中继，AI/流媒体分组只是按域名分流并方便手动选地区，不保证每个服务都一定能解锁。

## 有效期怎么看

OpenRung 的 UUID 每小时轮换，当前小时和前一小时都会被接受，所以：

- 一份静态快照通常只能维持 **1–2 小时**
- 页面会显示「当前节点凭证预计到期」：按 broker 的 `server_time` 算，保守取“下一个整点 + 1 小时”
- 页面会显示「broker 目录快照」的 `not_after`：这是目录数据建议刷新时间，通常约 30 分钟
- 本地服务每 15 分钟刷新一次节点缓存，所以正常情况下不会等到过期；客户端也要按上面的说明开启自动更新，间隔不要超过 1 小时

页面上的「到期」指的是**当前这批节点凭证**，不是本地服务永久失效。只要启动窗口开着，服务就会持续刷新。

## 适配情况

| 客户端 | 用法 |
| --- | --- |
| FlClash | 页面点「一键导入 FlClash（标准订阅）」，然后在 FlClash 里开启该订阅的自动更新，间隔设 15 分钟（或 1 小时） |
| Clash Verge | 页面点「复制标准 Clash 订阅地址」，在 Clash Verge 的「订阅」页面粘贴地址并导入，然后开启该订阅的自动更新，间隔设 15 分钟（或 1 小时） |
| Mihomo / 其他 Clash 配置客户端 | 复制「标准 Clash 订阅地址」，导入后在该客户端里开启自动更新 |
| v2rayN / NekoBox / Shadowrocket | 复制「通用订阅地址」（base64），在该客户端里开启订阅自动更新 |
| 其他支持订阅链接的客户端 | 复制通用订阅地址或标准 Clash 地址，视客户端支持格式而定 |

目前只有 FlClash 使用一键导入协议；Clash Verge 2.6.0 请复制地址手动导入，其他客户端同理。如果浏览器没有弹出 FlClash，也改用「复制地址」手动导入。

## 命令行用法（可选）

```powershell
cd openrung-sub

# 启动网页面板
py -3 openrung_web.py --no-browser

# 换端口
py -3 openrung_web.py --port 8790

# 加访问 token（页面 URL 和导入地址都需要 ?token=...）
py -3 openrung_web.py --token mysecret

# 允许局域网访问
py -3 openrung_web.py --host 0.0.0.0
```

主要地址：

- 面板：`http://127.0.0.1:8787/`
- 状态 JSON：`http://127.0.0.1:8787/api/status`
- 手动刷新：`POST http://127.0.0.1:8787/api/refresh`
- 通用订阅：`http://127.0.0.1:8787/sub`
- 标准 Clash 订阅：`http://127.0.0.1:8787/clash`
- （可选）Mihomo 自动配置：`http://127.0.0.1:8787/clash-auto`
- （可选）节点 provider：`http://127.0.0.1:8787/provider`

## 文件说明

| 文件 | 说明 |
| --- | --- |
| `启动OpenRung.bat` | Windows 下双击启动，自动打开浏览器 |
| `openrung_web.py` | 中英文双语网页面板 + 自动更新服务 |
| `openrung_sub.py` | 订阅生成器 / 节点命名 / 分组与分流规则 |
| `openrung-sub-worker.js` | Cloudflare Worker 远程订阅源码（早期可选） |
| `selftest.py` | 离线冒烟测试（`python selftest.py`，不需要网络和第三方库） |
| `CHANGELOG.md` | 版本变更记录 |
| `preview.png` | 中文界面预览截图（模拟节点） |
| `preview-en.png` | English UI preview screenshot (mock nodes) |
| `README.md` | 英文主文档 |
| `README.zh-CN.md` | 中文文档（本文件） |
| `LICENSE` | MIT 许可证 |

以下文件是运行时生成的短时节点凭证快照，**已写入 `.gitignore`，不会提交到仓库**：

| 生成文件 | 说明 |
| --- | --- |
| `openrung-sub.txt` | `python openrung_sub.py --once` 生成的静态 base64 快照 |
| `openrung-clash.yaml` | 静态 Clash 配置快照（约 1–2 小时失效） |
| `openrung-links.txt` | 明文 VLESS 链接快照（约 1–2 小时失效） |

## 运行要求与隐私

- Windows 10/11；Python 3.8+（命令行 `py -3` 或 `python` 可用）。
- 运行时不需要任何 pip 第三方包；`selftest.py` 同样只用标准库。
- 本工具不收集遥测、不包含任何节点、账号或密钥；运行时只访问 `broker.openrung.org`。
- 默认只监听 `127.0.0.1`，仅本机可访问。可用 `--token` 为页面和订阅加访问参数；用 `--host 0.0.0.0` 对局域网开放时请自行评估风险。
- 仓库不包含任何实时节点凭证或部署令牌；请不要把本地生成的快照、token 或 `.env` 提交到 Git。

## 远程 Worker（可选）

`openrung-sub-worker.js` 是早期的 Cloudflare Worker 远程订阅源码，可以把 broker 反向代理到 `https://<worker>.workers.dev/sub` 或 `/clash`。它目前是**未部署的实验版本**；`*.workers.dev` 在部分网络可能不可访问，需要绑定自定义域名。

注意：这份 Worker 源码还是早期版本，未同步本地版的中文节点名、精简分组和国内直连规则。如以后要部署远程版，需要先同步这些改动；当前本地版不依赖它，双击 bat 即可使用。

如果以后要远程网页 + 远程订阅服务，可以继续扩展 Worker 的 `/` 页面等路由，再部署到 Cloudflare。

## 注意事项

- 这是公益网络提供的免费带宽，请勿转卖、公开群发或滥用；不要公开分享包含实时凭证的快照。
- 每次 broker 最多返回 20 个节点；本地服务刷新缓存保持 15 分钟，遇到 429 会退回上一份数据。客户端请把订阅自动更新间隔设为 15 分钟（或不超过 1 小时）。
- 本地服务访问 broker 时会优先使用系统代理；如果系统代理关闭，会自动探测本机常见本地混合端口（Clash Verge 默认 7897、FlClash 默认 7890 等），也可以用环境变量 `OPENRUNG_PROXY=http://127.0.0.1:端口` 手动指定。没有任何可用代理路径时，直连 broker 可能超时，页面会先显示等待/失败，等服务恢复后重试。
- 本地面板只监听 `127.0.0.1`，默认只有本机能访问；用 `--host 0.0.0.0` 才会对局域网开放。
- 静态快照只适合临时测试；长期使用请用本地面板或远程订阅地址。
- 依赖第三方公益服务且无 SLA：OpenRung 的节点、接口或域名可能随时变化或停止。本项目不提供任何节点、带宽或可用性保证。

## 许可证与免责声明

- 代码以 [MIT License](LICENSE) 发布。
- 本项目是非官方第三方客户端工具，与 OpenRung 官方无隶属、合作或背书关系；OpenRung 名称及相关权益归其各自所有者。
- 本项目不提供代理服务器、节点或网络带宽，也不托管任何用户流量；所有节点由第三方 OpenRung 网络提供。
- 请遵守所在地法律法规、网络服务条款及 OpenRung 的公益使用规则；因使用或无法使用本软件造成的任何损失，作者不承担责任。
- 如果在其他来源的交接代码中包含不同的版权声明或许可证，请以原声明为准。

## English Overview

OpenRung Sub is an unofficial, local-first subscription dashboard for the OpenRung public relay network. It polls the public broker every 15 minutes, renders a bilingual Chinese/English web UI with expiry countdowns, and serves a standard Clash/Mihomo YAML subscription (`/clash`) plus a base64 subscription (`/sub`). Node names include country flags and localized country/city names; append `?lang=en` or `?lang=zh` to choose the language, and use the top-right toggle in the web UI. The generated Clash profile includes auto latency selection, AI services, streaming and a final catch-all selector, and direct routing for Chinese and private destinations. Only the Python standard library is required; no client software is modified. MIT licensed.

> Unofficial project, not affiliated with OpenRung. No nodes, bandwidth, or uptime are provided or guaranteed. Use responsibly and comply with applicable laws and upstream terms.
