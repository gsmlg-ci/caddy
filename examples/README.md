# Caddy v2.11.9 配置指南

这个发行包在同一个 Caddy 中提供 GSMLG 正向代理、PAC、VPN 服务端和 Go 客户端。只启用 Caddyfile 里配置的功能。第一次部署内网访问时，建议先用 **VPN 本地代理** 验证连通性，再按需启用 TUN。

**请先核对插件版本。** 本次重新发布的 Caddy `v2.11.9` 内置 [caddy-plugins v0.7.1-0.20261226095117-54eea8849426](https://github.com/gsmlg-dev/caddy-plugins/commit/54eea8849426050987ba87ef7b64c0af9a08ca1e)，支持[双节点 mTLS](#vpn-mtls)。旧版 `v0.5.0` 插件只支持 Token。升级时重新下载二进制、校验文件和配置包，或重新拉取镜像。两个认证模式下的 VPN 发现请求都需要凭据，请同步调整匿名探测。

升级时请检查 Go 客户端的本地监听地址。使用数字回环地址，同一地址上的 SOCKS、HTTP 和 DNS 监听器需要不同的固定端口。DNS 的 UDP 和 TCP 共用端口。`v0.7.0` 新增的[逐请求事件](https://github.com/gsmlg-dev/caddy-plugins/blob/54eea8849426050987ba87ef7b64c0af9a08ca1e/rust/README.md#observing-http-proxy-requests)供内嵌 Rust 客户端的应用按需订阅。

[下载与准备](#prepare) · [VPN 本地代理](#vpn-proxy) · [后台启动与重连](#vpn-recovery) · [正向代理与 PAC](#forward-proxy) · [规则订阅](#rule-lists) · [共享 443](#shared) · [VPN 参数与规则](#vpn-options) · [Linux TUN](#tun) · [FreeBSD / OPNsense](#freebsd-tun) · [容器](#docker) · [systemd](#systemd) · [故障排查](#troubleshooting)

## 选一组配置

| 需求 | 服务端 | 客户端 |
| --- | --- | --- |
| 在 Linux 上通过 SecretHub Agent 验证网站和正向代理凭据 | [Caddyfile.secrethub](Caddyfile.secrethub) | 分别使用 HTTP Basic 和 Proxy Basic |
| 网站、正向代理、VPN 共用 443 | [Caddyfile.gateway](Caddyfile.gateway) | 按需使用下方两种本地代理 |
| [两个使用 mTLS 的 VPN 节点](#vpn-mtls)与普通站点共用 443 | [vpn-mtls/Caddyfile](vpn-mtls/Caddyfile) | [客户端入口](Caddyfile.vpn-client) 加 [vpn-mtls/client.json](vpn-mtls/client.json) |
| 公网 HTTP 和 HTTPS CONNECT 代理 | [Caddyfile.forward-proxy](Caddyfile.forward-proxy) 或 [Caddyfile.proxy-server](Caddyfile.proxy-server) | [Caddyfile.proxy-client](Caddyfile.proxy-client) 提供本地中继和 PAC，也可直接用支持 HTTPS 代理的客户端 |
| 向指定 LAN 或 VPN 网段共享 HTTP 代理 | 网关运行 [Caddyfile.proxy-shared](Caddyfile.proxy-shared) | 在应用中[指定网关地址和端口](#trusted-clients) |
| 通过 SOCKS5、HTTP、DNS 访问内网 | [Caddyfile.vpn-server](Caddyfile.vpn-server) | [Caddyfile.vpn-client](Caddyfile.vpn-client) 加 [vpn-client.json](vpn-client.json) |
| 两个 VPN 出口、故障切换和按来源分流 | 两个独立的 [VPN 服务端](Caddyfile.vpn-server) | [客户端入口](Caddyfile.vpn-client) 加 [vpn-client-rules.json](vpn-client-rules.json) |
| Linux、FreeBSD 或 OPNsense 按路由访问内网 | Linux [Caddyfile.vpn-tun](Caddyfile.vpn-tun) | [客户端入口](Caddyfile.vpn-client) 加 [vpn-client-tun.json](vpn-client-tun.json) |
| 已有 DHCPv4 服务、跨网段发现和会话通知 | [Caddyfile.vpn-dhcp](Caddyfile.vpn-dhcp) | [客户端入口](Caddyfile.vpn-client) 加 [vpn-client-dhcp.json](vpn-client-dhcp.json) |

每份 Caddyfile 都是独立入口。在网关和工作站分别运行选中的文件。不要在同一台机器同时启动多个占用 443 的模板。多个进程默认还会争用管理端口 `localhost:2019`。需要共存时，在第二个进程的全局选项块内加 `admin 127.0.0.1:2020`，之后给它的 `reload` 和 `stop` 命令加 `--address 127.0.0.1:2020`。管理端口只留在本机。

<a id="prepare"></a>
## 下载与准备

在空目录中执行。以下命令使用 Linux amd64、GNU 工具和 Bash。ARM64 主机将 `binary` 改成 `caddy_linux_arm64`。其他平台的文件名见[本次构建下载页](https://github.com/gsmlg-ci/caddy/releases/tag/v2.11.9)。

```bash
(
  set -e
  base=https://github.com/gsmlg-ci/caddy/releases/download/v2.11.9
  binary=caddy_linux_amd64
  for name in "$binary" caddy-config.tar.gz SHA256SUMS; do
    curl -fL --retry 3 "$base/$name" -o "$name"
  done
  grep -E "  ($binary|caddy-config[.]tar[.]gz)$" SHA256SUMS > selected.sha256
  test "$(wc -l < selected.sha256)" -eq 2
  sha256sum --check selected.sha256
  install -m 0755 "$binary" ./caddy
  tar -xzf caddy-config.tar.gz
)
./caddy list-modules --skip-standard --packages --versions | grep -F 'github.com/gsmlg-dev/caddy-plugins'
cd examples
export GODEBUG=http2xconnect=1
```

确认二进制和配置包各有一行 `OK`，GSMLG 模块版本均为 `v0.7.1-0.20261226095117-54eea8849426`。模块列表应包含 `http.handlers.forward_proxy`、`http.handlers.proxy_server`、`http.handlers.proxy_client`、`http.handlers.proxy_pac`、`vpn`、`http.handlers.vpn` 和 `caddy.packetconns.vpn`。下文的 `../caddy` 均从解压后的 `examples/` 执行。使用容器可直接跳到[容器部署](#docker)，仍需下载、校验和修改配置包。

### 准备域名、端口和内网地址

- 把选中模板中的 `vpn.example.com`、`proxy.example.com`、`www.example.com` 分别替换为自己的域名，包括匹配表达式、客户端 JSON 和上游 URL。将所用域名的 A / AAAA 记录指向可达的网关。没有 IPv6 连通性时不要发布错误的 AAAA 记录。
- 默认由 Caddy 自动管理 HTTPS 证书。允许公网访问 TCP 80、TCP 443 和 UDP 443，分别用于 HTTP 跳转及证书验证、HTTPS/H2、H3/原生 QUIC。上层负载均衡也要转发 UDP 并保留对应的 TLS 握手。不要让另一个进程抢占这些端口。
- 示例内网是 `10.20.0.0/16`，DNS 是 `10.20.0.53:53`，HTTP 测试站是 `10.20.0.10:80`。按实际网络同时改服务端访问授权、客户端路由、探测 URL 和测试命令。网关本身要能访问这些服务。
- 纯代理无需 TUN 或修改系统路由。Linux 绑定低端口可能需要 `CAP_NET_BIND_SERVICE`，可用下方 systemd 示例授予。H2 的 VPN IP/UDP 需要在 **启动 Caddy 进程之前** 设置 `GODEBUG=http2xconnect=1`。放进 Caddyfile、运行后加载的环境文件或只执行 reload 都不能启用该开关。

### 准备凭据

| 环境变量 | 哪些进程需要 | 填写方式 |
| --- | --- | --- |
| `PROXY_USER`、`PROXY_PASSWORD` | 正向代理服务端和对应中继 | 两端填相同的账号与密码。这里使用 Basic 代理认证，填实际密码，传输启用 TLS |
| `VPN_TOKEN` | VPN 服务端和对应客户端 | 每台设备单独生成，服务端 `identity` 和客户端出口使用同一份，长度 16–8192 字节 |
| `VPN_BACKUP_TOKEN` | 多出口示例的客户端 | 填备用网关为该设备分配的令牌，备用服务端仍可用自己的 `VPN_TOKEN` |
| `VPN_CLIENT_CONFIG` | Caddy 内嵌 VPN 客户端 | 指向一个客户端 JSON，默认 `./vpn-client.json`。相对路径从执行命令的工作目录解析，服务部署建议用绝对路径 |

在网关首次部署时，按需生成两个独立文件。下例不会把密码打印到终端，已有凭据请直接复用。通过受保护的渠道将对应文件交给工作站，只分发该设备需要的凭据。不要将文件提交到仓库、写进镜像或启用 `caddy run --environ`。

```bash
(
  set -eC
  umask 077
  mkdir -p ../secrets
  printf 'VPN_TOKEN=%s\n' "$(openssl rand -hex 32)" > ../secrets/vpn.env
  printf 'PROXY_USER=alice\nPROXY_PASSWORD=%s\n' "$(openssl rand -hex 32)" > ../secrets/proxy.env
)
```

服务端的 `{env.VPN_TOKEN}` 和 `{env.PROXY_PASSWORD}` 在模块加载时读取。客户端 JSON 的 `token_env` 填变量名，避免把令牌写入 JSON。`{$VPN_CLIENT_CONFIG:./vpn-client.json}` 在 Caddyfile 转换时展开，所以校验、启动、重新加载都要用相同的路径。凭据变更后重启使用它的进程。

<a id="vpn-proxy"></a>
## 用 VPN 本地代理访问内网

**网关**使用 [Caddyfile.vpn-server](Caddyfile.vpn-server)。示例允许设备 `laptop` 通过 TCP 和 UDP 访问 `10.20.0.0/16` 内的 22、53、80、443 端口。服务端负责解析目的域名并检查解析后的地址。需要其他目标时修改该身份的授权。

```bash
../caddy validate --adapter caddyfile --config Caddyfile.vpn-server --envfile ../secrets/vpn.env
../caddy run --adapter caddyfile --config Caddyfile.vpn-server --envfile ../secrets/vpn.env
```

**工作站**修改 [vpn-client.json](vpn-client.json) 的 `outbounds.office.address`、`server_name` 和 `dns_upstream`，再启动 [Caddyfile.vpn-client](Caddyfile.vpn-client)。`validate` 会加载 JSON 和检查参数，实际连接要用下方请求验证。

```bash
export VPN_CLIENT_CONFIG="$PWD/vpn-client.json"
../caddy validate --adapter caddyfile --config Caddyfile.vpn-client --envfile ../secrets/vpn.env
../caddy run --adapter caddyfile --config Caddyfile.vpn-client --envfile ../secrets/vpn.env
```

在工作站另开终端检查三个入口。把测试地址和查询名改为内网中确实存在的服务。前两项应返回站点内容，后两项应分别通过 UDP 和 TCP 得到 DNS 应答。

```bash
curl --noproxy '' --proxy socks5h://127.0.0.1:1080 http://10.20.0.10/
curl --noproxy '' --proxy http://127.0.0.1:8080 http://10.20.0.10/
dig @127.0.0.1 -p 1053 app.office.example.com A
dig @127.0.0.1 -p 1053 +tcp app.office.example.com A
```

`socks5h` 将域名交给代理处理。SOCKS5 还支持 UDP ASSOCIATE，HTTP 入口支持普通 HTTP 和 HTTPS CONNECT。三个地址都只接受数字形式的回环监听地址。删除不需要的 `*_listen` 字段即可关掉对应入口。DNS 监听不会自动修改系统解析器，应用要显式使用该端口。

<a id="vpn-recovery"></a>
## 内嵌 VPN 客户端的后台启动与重连

每个命名客户端独立在后台启动，无需增加配置。网关离线或握手超时时，普通网站和其他客户端仍能启动和重载。缺少凭据、CA 文件不可读或规则无效等本地配置错误仍会导致校验或加载失败。VPN 服务端仍在启动时检查监听器和设备。

- **纯代理模式**省略 `tun`。本地代理和 DNS 可以先监听，实际请求或健康探测需要出口时才连接网关。
- **TUN 模式**包括 `configure: false`。客户端先固定出口地址、建立主隧道并准备设备，再开启自己的 SOCKS、HTTP 和 DNS 入口。网关掉线后，客户端保留已有接口和监听器，空闲时也会重连主隧道。
- **临时故障**包括出口解析失败、发出 Open 前连接失败、DHCP 租约暂不可用和本地运行故障。重试间隔依次为 1、2、4、8、16 秒，此后每 30 秒一次。启动成功后重置等待时间。
- **证书、认证或策略拒绝，以及发出 Open 后结果不明**会停止本次自动重试，不会将请求重放到其他协议或改走直连。首次启动遇到这类错误时，排除原因后先移除该客户端并重载，再加回并重载。若它是全局 `vpn` 块中唯一的配置，第一次重载时应连同空块一起移除。未变更的客户端会在普通重载中保留原状态。

路由器开机时即使 WAN 尚未就绪，也可以一次加载网站和所有 `apps.vpn.clients`。为每个受管客户端配置独立的接口名和互不重叠的网段。日志中的 `client` 标明客户端名称，`VPN client unavailable, retrying` 的 `retry_in` 给出下次重试前的等待时间。网关恢复后无需手动重载。

启动后查看对应客户端的 `VPN client ready` 日志。用 `on_connect` 和 `on_disconnect` 跟踪 IP 会话，结合上面的代理请求或目标网段测试确认连通性。网站返回 200 或 `caddy validate` 成功都不能证明隧道已连通。

**UDP 受限时**，在客户端出口中保留 `"protocols": ["h3", "quic", "h2"]`，并在启动网关前设置 `GODEBUG=http2xconnect=1`。Go 1.27 的默认构建已支持 CONNECT-IP 和 CONNECT-UDP，无需额外构建标签。前两种传输无法建立时，客户端可选用 `h2-capsule` 可靠传输。若需单独验证 H2，可暂时只配置 `["h2"]`，重启测试客户端并通过隧道收发数据，验证后恢复协议列表。

**与网站共用主机时**，自动配置的路由和 DNS 可能影响网站回程和解析。只将需要的网段引到 TUN。若必须接管默认路由，可将 VPN 客户端放在独立网络命名空间中。

## 使用 SecretHub Agent 验证客户端

在 Linux 上用 `../caddy list-modules | grep secrethub` 确认包含 `tls.client_auth.verifier.secrethub_client_auth`、`http.handlers.secrethub_client_auth` 和 `http.handlers.secrethub_http_auth`。按 [Agent 与客户端 CA、CRL 配置说明](https://github.com/gsmlg-dev/secrethub/blob/b3e1780965e18fb42fac339c881d56b5e463f82f/docs/deployment/caddy-authentication.md) 准备独立的绑定、授权和套接字。保持 SecretHub 管理入口的强制 mTLS。

[Caddyfile.secrethub](Caddyfile.secrethub) 中的网站使用 `secrethub_http_auth` 的 `basic` 模式，正向代理在 `forward_proxy` 内配置 `secrethub_auth`。同一个代理只能选择一种认证方式。缺少凭据或校验失败时，网站返回 401，代理返回 407。Agent 或 Core 不可用时返回 503。禁用或轮换绑定会影响后续请求，既有 CONNECT 隧道保持到连接结束。先在隔离环境中验证，生产切换前确认恢复路径可用。

<a id="forward-proxy"></a>
## 正向代理与 PAC

### 远端配置

[Caddyfile.forward-proxy](Caddyfile.forward-proxy) 适用于访问公网 HTTP 和 HTTPS 站点。[Caddyfile.proxy-server](Caddyfile.proxy-server) 使用同一转发实现，两个模板选一个即可。下面以独立正向代理为例。

```bash
../caddy validate --adapter caddyfile --config Caddyfile.forward-proxy --envfile ../secrets/proxy.env
../caddy run --adapter caddyfile --config Caddyfile.forward-proxy --envfile ../secrets/proxy.env
```

| 配置 | 含义 |
| --- | --- |
| `forward_proxy proxy.example.com` 或 `proxy_server proxy.example.com` | 参数是入站 TLS SNI 域名。保留站点地址里的 `https://,` 和显式的 `route` 顺序，HTTP Host 或 CONNECT authority 表示代理目标 |
| `basic_auth {env.PROXY_USER} {env.PROXY_PASSWORD}` | 静态模式至少配置一个账号，可重复添加不同用户。与 `secrethub_auth` 互斥。无效凭据返回 407 |
| `protocols h3 h2` | 服务端允许的协议集合，可列 `h1`、`h2`、`h3`。省略时 `forward_proxy` 默认 H3/H2，`proxy_server` 也接受 H1。两个示例都显式限制为 H3/H2 |
| `ports 80 443` | 目的 TCP 端口白名单，默认为 80 和 443。要增加 8443 写 `ports 80 443 8443`，列表会整体替换 |
| `hide_via true` | 默认移除普通 HTTP 请求头、请求尾部字段和最终响应头里的 `Via`。设为 `false` 时保留原有链路信息，并在请求头和响应头中追加 Caddy 的 `Via` |
| `hide_ip true` | 默认不发送客户端 IP。设为 `false` 时根据连接对端 IP 生成 `Forwarded` 和 `X-Forwarded-For`，不包含来源端口。无法解析对端地址时两者都省略 |

两个开关相互独立。省略、只写选项名和显式写 `true` 效果相同。每项只能写一次。JSON 使用同名布尔字段。例如 `"hide_via": false, "hide_ip": true` 会标明经过代理，同时隐藏客户端 IP。

服务端始终清除客户端在请求头和请求尾部字段中传入的 `Forwarded`、`X-Forwarded-For`、`X-Original-Forwarded-For`、`X-Real-IP`、`Client-IP`、`X-Client-IP`、`CF-Connecting-IP`、`CF-Connecting-IPv6`、`True-Client-IP`。CONNECT 隧道内的数据原样传输。目标仍能看到代理的出口 IP，应用也可能通过 Cookie、自定义字段或隧道内容提供身份信息。以上开关不改变访问日志。

### 从 3proxy 迁移到直接代理

1. 保留现有 TLS 证书和 SNI 分流。为每个代理域名配置独立的 `forward_proxy <域名>`，在同一 `route` 中按顺序排列。保留入口的 `basic_auth`，凭据由服务管理器注入。已暴露的凭据应轮换。
2. 从服务端移除 `upstream` 和 `acl`，不再需要 3proxy 账号。原来的 `hide_ip` 和 `hide_via` 可保留。使用 HTTP/1.1 的客户端需要 `protocols h3 h2 h1`。
3. 核对目标端口、DNS 和出口限制，先用上面的命令校验，再分别测试普通 HTTP 和 HTTPS CONNECT。在自己控制的 HTTP 站点核对收到的请求头。确认其他应用也不再依赖 3proxy 后再停用它。下文的本地中继是可选的，工作站上的 3128 与远端出口无关。

**迁移时重新核对访问范围。** 新服务端直接拨号到通过检查的公网 IP，拒绝私网、回环、链路本地等地址，也不读取环境代理。旧插件的上游转发和 `acl` 规则不会迁移。若要求更细的出口限制，先配置相应网络策略。访问私有网段请使用带 `allowed_cidrs` 的 [VPN 方案](#vpn-proxy)。

### 工作站中继

将 [Caddyfile.proxy-client](Caddyfile.proxy-client) 的 `upstream` 改成远端代理地址。使用远端同一份账号密码。工作站示例绑定回环地址。默认仅允许回环来源的 HTTP/1.1 代理请求。这里的 `upstream` 属于 **`proxy_client`**，不能写在 `forward_proxy` 中。

```bash
../caddy validate --adapter caddyfile --config Caddyfile.proxy-client --envfile ../secrets/proxy.env
../caddy run --adapter caddyfile --config Caddyfile.proxy-client --envfile ../secrets/proxy.env
```

另开终端验证。前两项分别走普通 HTTP 和 HTTPS CONNECT，第三项检查 PAC 脚本。

```bash
curl --noproxy '' --proxy http://127.0.0.1:3128 http://example.org/
curl --noproxy '' --proxy http://127.0.0.1:3128 https://example.org/
curl --noproxy '*' -fsS http://localhost:3128/pac | grep FindProxyForURL
```

- `upstream https://proxy.example.com:443` 搭配 **单数** `protocol h3 h2`，中继先等最多 2 秒建立 H3 并接收设置，失败后尝试 H2，30 秒后新请求可再试 H3。可用 `h3://` 或 `h2://` 固定协议并去掉混合顺序。固定 H3 且上游只收 CONNECT 时，可加 `tunnel_http`。证书校验失败要修复信任链和域名。
- 普通 HTTP 在 H2/H3 上需要一个 `Proxy-Target-Scheme: http` 头，中继自动添加。升级时先更新中继。访问 HTTPS 使用 CONNECT，目标证书由应用校验。已经提交且结果不确定的请求不会自动重发。
- 支持 `--proxy-http2` 的 curl 可直接测试远端 HTTPS CONNECT，命令会提示输入密码。将 `alice` 和代理域名替换为实际值。

```bash
curl --noproxy '' --proxy-http2 --proxy https://proxy.example.com:443 --proxy-user alice https://example.org/
```

<a id="trusted-clients"></a>
### 向指定网段共享中继

网关可使用 [Caddyfile.proxy-shared](Caddyfile.proxy-shared)。先把 `bind` 换成网关实际拥有的内网地址，删除不用的地址族，修改上游域名和 `trusted_clients`。示例允许 `10.20.0.0/24`、`10.77.0.0/24` 和 `fd42:4::/64`。在防火墙中也限制 TCP 3128 的来源。

- `trusted_clients` 检查 TCP 对端地址，IPv4 映射地址按 IPv4 匹配。`Forwarded`、`X-Forwarded-For` 和 `X-Real-IP` 不参与授权。未获准的 GET 或 CONNECT 在分流前返回 403。
- 显式名单会替换默认回环范围。需要本机访问时，将 `127.0.0.0/8` 和 `::1/128` 加入名单，并绑定所需的回环地址。单台设备用 `/32` 或 `/128`。名单不能为空，不能使用 `/0` 或带主机位的网段。
- `basic_auth` 用于中继向上游认证，所有获准的客户端共享这份权限。默认全部走上游。启用 `pac_routing` 后，直连目标由网关访问，请核对出口策略。已选上游的请求在认证失败或上游不可用时不会改为直连。获准的客户端也能从代理端口下载三种规则文件，请注意其中的内部域名和网段。

共享示例还启用了三项可选的[目标访问规则](https://github.com/gsmlg-dev/caddy-plugins/tree/54eea8849426050987ba87ef7b64c0af9a08ca1e/proxy-server#destination-policy)。已有配置省略这些选项时，行为保持不变。

- `allowed_http_ports 80` 只允许 HTTP 访问 80 端口，`allowed_connect_ports 443` 只允许 CONNECT 到 443。可组合多个端口和闭区间，例如 `allowed_http_ports 80 8000-8100`。两种路由都在连接前检查端口。
- `denied_destination_cidrs 127.0.0.0/8 ::1/128` 禁止访问回环地址。中继在分流前检查 IP 字面量，直连时还会检查 DNS 解析出的每个待连接地址。IPv4 映射地址按 IPv4 匹配。拒绝时返回 403。
- 经上游访问域名时，由上游解析并执行目标地址限制。请在上游同步设置所需的出口策略。浏览器 PAC 直接放行、未经过中继的流量不受这些规则约束。

先在网关上校验配置并启动中继。

```bash
../caddy validate --adapter caddyfile --config Caddyfile.proxy-shared --envfile ../secrets/proxy.env
../caddy run --adapter caddyfile --config Caddyfile.proxy-shared --envfile ../secrets/proxy.env
```

在允许的网段和名单外分别测试普通 HTTP 和 HTTPS CONNECT。将下方地址替换成网关的实际监听地址。名单外的请求应被防火墙阻止，或在到达中继后收到 403。

```bash
curl --noproxy '' --proxy http://10.20.0.1:3128 http://example.org/
curl --noproxy '' --proxy http://10.20.0.1:3128 https://example.org/
```

使用示例规则时，在获准的客户端上通过代理访问 `http://127.0.0.1/` 和 `https://example.org:8443/` 都应收到 403。测试时保留 `--noproxy ''`，以免 curl 绕过中继。

<a id="rule-lists"></a>
### 浏览器自动代理与规则订阅

[工作站示例](Caddyfile.proxy-client) 只需一个 `proxy_client`，默认在代理端口提供以下三种格式。直接访问订阅地址即可，无需开启 `pac_routing`。如果配置了 Caddy 路径匹配器，请允许需要的路径。

| 客户端格式 | 订阅地址 | 内容 |
| --- | --- | --- |
| 浏览器 PAC | `http://localhost:3128/pac` | 由 JavaScript 选择代理或直连 |
| AutoProxy 0.2.9 | `http://localhost:3128/auto-proxy` | 域名和顶级域规则，省略 IP 与 CIDR |
| YellowDogxy Conditions | `http://localhost:3128/yellow-dogxy` | 域名后缀、IPv4、IPv6 和 CIDR 规则 |

三个路径均支持直接 GET 和 HEAD，可带查询参数，末尾不加斜杠。通过代理访问其他网站的同名路径时仍会正常转发。两个规则列表都是 UTF-8 纯文本，无需 Base64 解码。请在订阅客户端另选 HTTP 代理 `127.0.0.1:3128`。如需从其他机器访问，请换成客户端可达的地址，并按[共享中继说明](#trusted-clients)限制来源。

从旧示例迁移时，先升级程序，将自定义规则路径移到 `proxy_client`，再更新客户端订阅地址。仍有客户端使用 1081 端口时，可以保留独立的 `proxy_pac` 站点。该站点的 `/` 和 `/proxy.pac` 仍返回 PAC，访问控制需单独配置。

运行以下命令检查首行，应依次看到 `[AutoProxy 0.2.9]` 和 `[YellowDogxy Conditions]`。如果看到 JavaScript，请检查路径和插件版本。

```bash
curl --noproxy '*' -fsS http://localhost:3128/auto-proxy | sed -n '1p'
curl --noproxy '*' -fsS http://localhost:3128/yellow-dogxy | sed -n '1p'
```

浏览器 PAC 默认使用接收请求的本地 IP 和端口，例如 `PROXY 127.0.0.1:3128`。地址或端口经过映射时，可在 `proxy_client` 中设置 `pac_proxy "PROXY gateway.example.com:3128"`。需要全部请求走代理时，直接在应用中指定 `127.0.0.1:3128`，并保持中继的 `pac_routing` 关闭。

规则优先级依次为 `noproxy` 直连、`domains` 代理、`gfwlist` 代理、默认直连。默认文件为工作目录下的 `noproxy.txt`、`domains.txt`、`gfwlist.txt`。前两个可选，每行可填域名后缀、顶级域、IP 或 CIDR。缺少默认 gfwlist 时使用内置列表。文件修改后会在使用时重新读取，浏览器可能另有 PAC 缓存。

例如在 `domains.txt` 中写 `example.org`，在 `noproxy.txt` 中写 `intranet.example.org`。AutoProxy 会先列出 `@@||intranet.example.org`，再列出 `||example.org`。YellowDogxy 对应 `!Suffix: intranet.example.org` 和 `Suffix: example.org`。自定义网段使用 `!Ip:` 表示直连例外、`Ip:` 表示代理。

如需中继也执行分流，在 `proxy_client` 内加 `pac_routing` 即可与订阅文件共用规则。可在同一配置块内指定 `domains /绝对路径/domains.txt`、`noproxy /绝对路径/noproxy.txt` 和 `gfwlist` 路径。仅 IPv6 CIDR 的浏览器 PAC 有[已知限制](https://github.com/gsmlg-ci/proxy-server/issues/1)。

<a id="shared"></a>
## 网站、代理与 VPN 共享 443

[Caddyfile.gateway](Caddyfile.gateway) 包含三个域名和同一个 `route`。先替换所有出现的域名，再将 `respond @web "Ordinary site"` 换成自己的站点处理逻辑，如 `reverse_proxy @web 127.0.0.1:9000`。保持 `forward_proxy` 在最前、VPN 匹配器在普通网站之前、兜底 404 在最后。

```bash
../caddy validate --adapter caddyfile --config Caddyfile.gateway \
  --envfile ../secrets/proxy.env --envfile ../secrets/vpn.env
../caddy run --adapter caddyfile --config Caddyfile.gateway \
  --envfile ../secrets/proxy.env --envfile ../secrets/vpn.env
```

| 从客户端访问 | 网关如何处理 |
| --- | --- |
| `www.example.com` | 同时检查 SNI 和 Host，普通 HTTPS/H3 网站仍由 Caddy 处理 |
| `proxy.example.com` | TLS SNI 选择代理，HTTP Host 可以是另一个目标。不要在该监听器全局启用 `strict_sni_host` |
| `vpn.example.com` | `packet_conn_wrappers` 将该 SNI 的原生 QUIC 和 H3 分给 VPN，站点里的 `vpn @vpn office` 提供 H2。VPN 的 SNI 与 HTTP authority 要一致 |

VPN 域名专用于隧道，普通网页另用域名。全局 `server office`、UDP 包装器和站点处理器必须引用同一个服务名。共享端口时不要再为该服务单独写 UDP `listen`。先用 `curl --http2 https://www.example.com/` 检查站点，有 H3 支持时再用 `curl --http3-only https://www.example.com/`。接着运行前两节的代理、VPN 和 DNS 测试，普通网页成功只说明网站可访问。

<a id="vpn-mtls"></a>
## 用 mTLS 区分共享 443 的 VPN 节点

**版本要求**　用 `caddy list-modules --skip-standard --packages --versions` 查看 `vpn` 模块。本次发行包使用 `v0.7.1-0.20261226095117-54eea8849426`。可按[构建说明](https://github.com/gsmlg-ci/caddy#build)运行 `./scripts/check-vpn-mtls.sh ./caddy`，使用配套插件源码验证两个 Go 客户端和网关的真实握手。

[网关示例](vpn-mtls/Caddyfile)为 `vpn.example.com` 单独启用客户端证书校验。`www.example.com` 沿用普通 HTTPS。为每个节点签发独立的客户端私钥和证书，证书必须带 `clientAuth` 扩展用途和唯一的 DNS SAN。

| 节点 | 证书 DNS SAN | 可访问的目标 |
| --- | --- | --- |
| laptop | `laptop.nodes.example.com` | `10.20.0.0/16` 的 TCP 和 UDP 22、53、443 |
| router | `router.nodes.example.com` | `10.30.0.0/16` 的 TCP 443 |

1. 在网关安装专用的客户端 CA 公钥证书，默认路径为 `/etc/caddy/vpn/nodes-ca.pem`。也可设置 `VPN_CLIENT_CA_FILE`。Caddy 的 H2 站点用 `tls.client_auth`，VPN 引擎的 H3 和原生 QUIC 用 `client_ca_file`。两处都要配置。普通站点和代理不需要这套 CA。
2. 为每个节点复制一份 [client.json](vpn-mtls/client.json)，把 `client_certificate_file` 和 `client_key_file` 改为该节点的证书链及私钥路径。即使拨号地址是 IP，`server_name` 仍填网关域名。私有网关证书可另配 `ca_file`。证书模式禁止同时设置 `token` 或 `token_env`。
3. 在网关和对应客户端分别校验配置。H2 的 IP 与 UDP 隧道需要在网关进程启动前设置 `GODEBUG=http2xconnect=1`。

```sh
../caddy validate --adapter caddyfile --config vpn-mtls/Caddyfile
VPN_CLIENT_CONFIG="$PWD/vpn-mtls/client.json" ../caddy validate --adapter caddyfile --config Caddyfile.vpn-client
```

未通过认证且已交给 VPN 处理器的 HTTP 请求（含 `GET /.well-known/vpn`）只收到普通 400。证书链错误可能在 TLS 握手时直接失败。原生 QUIC 拒绝连接或流，不返回 HTTP 状态。已认证节点访问被禁止的目标仍会收到策略拒绝。有效 Token 仍可连接独立的旧模式入口。新版 Token 入口也需要凭据才能读取发现信息。

启用站点客户端认证后，Caddy 默认会在同一 HTTP 服务器上严格检查 SNI 和 Host，域名不符可能先返回 421。正向代理的目标域名通常与代理 SNI 不同。若还需共用正向代理，请单独核对监听地址和路由策略，保留代理的 SNI 选择与 Basic 认证，避免直接合并两个模板。

迁移时先保留原 Token 入口，在另一监听地址或端口验证 mTLS 节点，逐台更换客户端，最后再切换 443 的包装器。一个命名服务只接受一种认证方式。撤销节点时在对应 `identity` 加上 `disabled` 并重载，服务的现有会话会断开并按新策略重新认证。同 SAN 续签不会撤销旧证书，私钥丢失时应停用该授权或换用新的 SAN。修改同一路径的 CA 文件后使用 `reload --force`。

<a id="vpn-options"></a>
## VPN 参数和分流

### 服务端授权

| 字段 | 用途与约束 |
| --- | --- |
| `server_names` | 用空格分隔的精确 TLS 域名，不支持通配符。默认由 Caddy 管理证书，独立 VPN TLS 也可配置 `certificate <cert.pem> <key.pem>`，HTTP 站点仍需正确的 TLS 配置 |
| `auth_mode`、`client_ca_file` | 默认使用 `token`。选择 `mtls` 时必须配置专用客户端 CA，并在 VPN 站点配置相应的 `tls.client_auth` |
| `mtu`、`max_connections`、`idle_timeout` | 默认内层 MTU 1280、QUIC 连接上限 256、空闲时间 2 分钟。Caddyfile 时长写作 `2m`，原生 JSON 时长为纳秒 |
| `identity <名称>` | 每台设备配置独立身份，Token 模式使用唯一 `token`，mTLS 模式使用唯一 `client_dns_name`。每个身份的 `max_flows` 默认为 256 |
| `modes` | `tcp` 支持 SOCKS/HTTP 的 TCP 流和 DNS TCP，`udp` 支持 UDP 关联和 DNS UDP，`ip` 传递完整 IP 包并需要 TUN。按需组合 |
| `allowed_cidrs`、`allowed_ports` | 必须明确列出允许的目标网段。省略端口限制表示允许这些网段中的所有端口。端口列表不能留空。IP 模式逐包检查源地址和目标授权 |
| `addresses`、`routes`、`dns` | 身份的 `addresses` 授权客户端源地址，静态地址用 IPv4 /32 或 IPv6 /128。`routes` 和 `dns` 下发给客户端，不会扩大访问授权 |
| `device` | 服务端 TUN 的 `name`、`addresses`、`routes`、`dns`、`mtu` 和开关 `configure`。这里的地址属于网关，不能填成客户端地址 |

也可在全局 `vpn`、单个 `server` 或单个 `client` 块中用 `config /绝对路径/文件.json` 加载相应层级的对象。完整 Caddy JSON 的位置为 `apps.vpn.servers.<名称>` 和 `apps.vpn.clients.<名称>`。配置包中的客户端 JSON 都是单个客户端对象，不能直接作为整份 Caddy JSON 启动。

### 客户端出口与传输选择

| JSON 字段 | 用法 |
| --- | --- |
| `outbounds.<名称>.address` | 实际拨号目标，必须带端口，如 `vpn.example.com:443`。IPv6 字面地址要写成 `[地址]:443` |
| `server_name`、`ca_file` | `server_name` 用于 SNI、证书校验和 HTTP authority，即使拨数字 IP 也需填写证书域名。私有 CA 可用 `ca_file` 加载 PEM 根证书 |
| `token_env` 或 `token` | Token 模式每个出口只选一种凭据来源。建议使用环境变量。备用出口也要有正确的凭据 |
| `client_certificate_file`、`client_key_file` | Go 客户端的 mTLS 出口必须成对设置，不能同时指定 Token。证书链依次放节点证书和中间 CA，私钥只允许服务账号读取 |
| `protocols`、`dial_timeout_ms` | 默认依次尝试 `quic`、`h3`、`h2`，默认每种传输建立超时 3000 毫秒，范围 100–120000 毫秒。已知 UDP 不通可直接设置 `["h2"]` |
| `default_outbound` | 必填。纯代理可指定出口、组、`REJECT` 或明确的 `DIRECT`。TUN 必须能从默认出口获得 VPN 地址 |
| `socks_listen`、`http_listen`、`dns_listen` | 分别配置 SOCKS5、HTTP 和 DNS 本地监听。示例端口为 1080、8080、1053。DNS 同时绑定 UDP 和 TCP |
| `dns_upstream`、`dns_outbound` | 启用 DNS 时指定上游地址和端口。显式 `dns_outbound` 优先于本地 DNS 规则。省略它即可按请求来源、查询名、协议和入口分流 |
| `tun`、`egress_interface`、`direct_device` | 无 `tun` 为纯代理模式。Linux 可用 `egress_interface` 指定物理出口。TUN 的 `DIRECT` 需要额外的包出口和系统路由策略 |

原生 QUIC 和 H3 都依赖 UDP 443，IP/UDP 数据使用 DATAGRAM。H2 使用 TCP 443 上的可靠 Capsule。TCP 代理走独立双向流。切换协议只适用于允许重试的建连失败，证书、认证和访问策略失败会终止本次请求。已发送 Open 且结果不明确的请求不会自动跨协议、跨节点或改成直连重放。

### 多出口示例

在 [vpn-client-rules.json](vpn-client-rules.json) 替换两个网关、内网域名和探测 URL。使用与主网关不同的凭据，把备用令牌以 `VPN_BACKUP_TOKEN=实际值` 单独保存在受保护的 `../secrets/backup.env`。确保两个网关都允许访问 DNS 和探测目标。停止之前的同端口客户端，再启动这份配置。

```bash
export VPN_CLIENT_CONFIG="$PWD/vpn-client-rules.json"
../caddy validate --adapter caddyfile --config Caddyfile.vpn-client \
  --envfile ../secrets/vpn.env --envfile ../secrets/backup.env
../caddy run --adapter caddyfile --config Caddyfile.vpn-client \
  --envfile ../secrets/vpn.env --envfile ../secrets/backup.env
```

规则自上而下，首次命中生效。该示例按以下顺序处理。

1. 来自 `127.0.0.2/32` 的请求命中 `SRC-IP-CIDR` 并被拒绝。使用实际对端地址，HTTP 请求头不能改变来源。
2. 其他 DNS 入口请求走 `available` 组，`fallback` 按成员顺序选择可用节点。
3. 目标域名后缀为 `office.example.com` 或目标地址落在 `10.20.0.0/16` 时命中 `internal` 规则集，走 `fast` 组。`url-test` 按示例每 60 秒通过各节点探测配置的 HTTP 地址（默认 30 秒，范围 5–3600 秒），健康状态只影响新流。探测依赖服务端的 TCP 授权。
4. 其余请求由 `default_outbound` 拒绝。需要手动指定节点时，可配置 `{"type":"select","members":["office","backup"],"selected":"office"}` 作为一个组。组成员为具体出口或显式直连，不能嵌套组。

其他匹配类型还包括 `DOMAIN`、`DOMAIN-KEYWORD`、`DST-PORT`、`NETWORK` 和 `MATCH`。入口名为 `socks`、`http`、`dns`、`tun`。规则集成员只写匹配条件，出口写在引用它的顶层规则上。使用独立加密 DNS 或多个域名共用同一 IP 时，TUN 可能无法确定域名，请同时配置适用的 IP 规则。

<a id="tun"></a>
## Linux TUN

### 静态地址

网关选 [Caddyfile.vpn-tun](Caddyfile.vpn-tun)，工作站选 [vpn-client-tun.json](vpn-client-tun.json)。两端需要 Linux、`/dev/net/tun`、`iproute2` 和 `CAP_NET_ADMIN`。绑定物理接口有时还需要 `CAP_NET_RAW`。选择未使用的设备名和不与现有网络重叠的网段。

| 位置 | 示例值 | 含义 |
| --- | --- | --- |
| 网关 `identity.device` | `vpn-laptop`、`10.77.0.1/30` | 网关启动时创建，设备离线后仍存在 |
| 网关 `identity.addresses` | `10.77.0.2/32` | 只授权这台工作站使用该地址 |
| 工作站 `tun.addresses` | `10.77.0.2/30` | 本地 `vpn0` 的接口地址，Linux 自动生成直连网段路由 |
| 网关 `identity.routes` | `10.20.0.0/16` | 下发内网路由。示例还授权访问网关 `10.77.0.1/32`，便于测试 |

网关和工作站分别执行对应命令。工作站启动前确认 VPN 域名及备用节点都能通过原网络解析。自动配置路由前会固定端点并保护物理出口。保留默认 MTU 1280，遇到大包问题还应检查路径 MTU 和 ICMP 回报。

```bash
# 网关
../caddy validate --adapter caddyfile --config Caddyfile.vpn-tun --envfile ../secrets/vpn.env
../caddy run --adapter caddyfile --config Caddyfile.vpn-tun --envfile ../secrets/vpn.env
```

```bash
# 工作站
export VPN_CLIENT_CONFIG="$PWD/vpn-client-tun.json"
../caddy validate --adapter caddyfile --config Caddyfile.vpn-client --envfile ../secrets/vpn.env
../caddy run --adapter caddyfile --config Caddyfile.vpn-client --envfile ../secrets/vpn.env
```

在工作站另开终端验证。到内网的路由应经过 `vpn0`，到公网 VPN 端点仍应走原物理出口。

```bash
ip address show dev vpn0
ip route get 10.20.0.10
ping -c 3 10.77.0.1
curl --noproxy '*' http://10.20.0.10/
```

- **网关转发和回程**需要运维配置。在网关检查 `sysctl net.ipv4.ip_forward` 和防火墙转发策略。在内网路由器上将 `10.77.0.0/30` 的下一跳设为网关的内网地址，或按本地策略配置源 NAT。插件不会自动开启全局转发、NAT 或改防火墙。全网出口还需要显式授权和下发所需的默认路由。
- `tun.configure: true` 自动配置地址和路由。`false` 仍是 TUN 模式，接口和路由由运维管理，必须保证端点不递归进入隧道。删除整个 `tun` 才进入纯代理模式。手动指定的 `tun.routes`、`tun.dns` 各自优先于下发配置。自动设置接口 DNS 需要 systemd-resolved 和 `resolvectl`。
- 如需网关主动 ping 工作站，在静态示例的 `outbounds.office` 内加入 `"allow_ping_from": "10.77.0.1"`。仅允许指定对端向本地显式配置、且本次会话分配的地址发起受限 ICMP Echo。默认仍拒绝无对应流的入站包。
- TUN 规则使用 `DIRECT` 时须配置 `direct_device`，并自行提供策略路由、转发与回程。单独增加一块 TUN 不会产生可用的直连出口。现有流固定出口，重连不保证已有 TCP 流继续。规则路由丢弃分片 IP 包。

### 外部 DHCPv4、mDNS 与通知脚本

使用 [Caddyfile.vpn-dhcp](Caddyfile.vpn-dhcp) 替换静态网关配置，工作站将 `VPN_CLIENT_CONFIG` 改为 `"$PWD/vpn-client-dhcp.json"`。按静态地址一节的命令分别校验和启动，网关命令中的文件名也要换成 `Caddyfile.vpn-dhcp`。

1. **DHCPv4** 由现有 DHCP 服务器分配地址。示例向 `10.20.0.2` 单播中继，网关 `vpn-laptop` 使用 `10.77.0.1/24`。为 `10.77.0.0/24` 建作用域，排除网关地址，按 `giaddr` 选择地址池。配置到中继地址及租约网段的回程，允许双方 UDP 67。网关需要绑定低端口的权限。工作站不运行 DHCP 客户端，也不要配置静态 IPv4，成功后会得到租约地址 /32。
2. **路由与 DNS** 以身份显式配置为先。若需接收 DHCP 指定的无类别路由或 DNS，在 `dhcp` 内分别设置 `allowed_routes`、`allowed_dns` 白名单。默认不采纳，DHCP DNS 仅为会话信息。租约失效会结束关联。多设备使用不同 TUN 名、不同网关 /32 和各自租约的回程路由。
3. **mDNS** 必须双端启用。分别把 `interfaces` 改为本机的 TUN 名和支持组播的 LAN 网卡，示例为服务端 `vpn-laptop eth0`、客户端 `vpn0 eth0`。按需启用 IPv4 / IPv6，允许共享 UDP 5353 和绑定接口所需的权限。示例只反射双方共同允许的 `_ssh._tcp`、`_ipp._tcp`。省略 `services` 会扩大发现范围。只用 DHCP 时删除两端的 `mdns`。服务发现不会自动授权访问。
4. **连接通知** 可取消服务器模板中的 `on_connect`、`on_disconnect` 注释，或在客户端对应出口配置同名 JSON 字段。路径必须指向受保护的绝对可执行文件。程序以服务身份直接运行，不传参数，不继承服务环境，输出会被丢弃。可读取 `VPN_EVENT`、`VPN_ROLE`、`VPN_SESSION_ID`、`VPN_INTERFACE`、`VPN_CLIENT_IP`、`VPN_PROTOCOL` 和断开时的 `VPN_DISCONNECT_REASON`。按会话 ID 幂等处理。事件代表已认证 IP 会话的建立和断开，接口可以一直存在。

<a id="freebsd-tun"></a>
## FreeBSD 与 OPNsense 客户端

使用本版 `caddy_freebsd_amd64`，按 `SHA256SUMS` 校验后安装为 `../caddy`。Linux 网关沿用[静态地址配置](#tun)。客户端使用 [Caddyfile.vpn-client](Caddyfile.vpn-client) 和 [vpn-client-tun.json](vpn-client-tun.json)，替换域名并准备同一设备的 `VPN_TOKEN`。进程需要创建接口、打开 `/dev/tunN` 和配置路由的权限。

- 选择未占用的接口名和网段。示例在 `vpn0` 上配置 `10.77.0.2/30`，自动生成直连路由。无需再下发 `10.77.0.0/30`。
- 自动配置只支持分流。不要配置默认路由、`/1`、覆盖 VPN 端点的网段或 `egress_interface`。由系统管理 DNS，省略客户端和网关下发的接口 DNS。
- 如需网关主动 ping，在 `outbounds.office` 内加入 `"allow_ping_from": "10.77.0.1"`，同时在 OPNsense 上允许从 `10.77.0.1` 到 `10.77.0.2` 的 ICMP Echo Request 进入 `vpn0`。Caddy 不修改 PF 规则。

在解压后的 `examples/` 目录用 `/bin/sh` 启动。先记录默认路由，停止客户端后再核对。

```sh
route -n get default
export GODEBUG=http2xconnect=1 VPN_CLIENT_CONFIG="$PWD/vpn-client-tun.json"
../caddy validate --adapter caddyfile --config Caddyfile.vpn-client --envfile ../secrets/vpn.env
../caddy run --adapter caddyfile --config Caddyfile.vpn-client --envfile ../secrets/vpn.env
```

另开终端执行以下检查。前两条路由查询应指向 `vpn0`，默认路由应保持不变。允许双向 ping 后，在 Linux 网关执行 `ping -c 3 10.77.0.2`。客户端退出时会销毁自己创建的临时接口及其路由。

```sh
ifconfig vpn0
route -n get 10.77.0.1
route -n get 10.20.0.10
route -n get default
ping -c 3 10.77.0.1
```

<a id="docker"></a>
## 容器部署

以下命令从 `examples/` 启动共享网关。只用 VPN 时将源文件改为 `Caddyfile.vpn-server` 并去掉代理凭据。镜像也可换成 `ghcr.io/gsmlg-dev/caddy:v2.11.9`。镜像已设置 Extended CONNECT 开关并安装 `iproute2`。

```bash
image=gsmlg/caddy:v2.11.9
docker pull "$image"
docker run --rm --env-file ../secrets/proxy.env --env-file ../secrets/vpn.env \
  -v "$PWD:/etc/caddy:ro" "$image" \
  caddy validate --adapter caddyfile --config /etc/caddy/Caddyfile.gateway
docker run -d --name caddy-gateway --restart unless-stopped \
  -p 80:80/tcp -p 443:443/tcp -p 443:443/udp \
  --env-file ../secrets/proxy.env --env-file ../secrets/vpn.env \
  -v "$PWD:/etc/caddy:ro" -v caddy_data:/data -v caddy_config:/config \
  "$image" caddy run --adapter caddyfile --config /etc/caddy/Caddyfile.gateway
docker logs --tail 50 caddy-gateway
```

保留 `/data` 中的证书和 `/config` 中的状态。更换镜像或环境变量后重建容器，复用相同的命名卷。只有配置内容变动时可在容器内加载。

```bash
docker exec caddy-gateway caddy validate --adapter caddyfile --config /etc/caddy/Caddyfile.gateway
docker exec caddy-gateway caddy reload --adapter caddyfile --config /etc/caddy/Caddyfile.gateway
```

- 运行 TUN 模板时另加 `--device=/dev/net/tun --cap-add=NET_ADMIN`，按实际需要授予 `NET_RAW`。TUN、路由、转发和 mDNS 都在容器网络命名空间内生效。Alpine 不带 `resolvectl`，请在外部管理接口 DNS。
- 本地代理绑定回环，常规端口映射无法直接访问容器自己的 `127.0.0.1`。Linux 工作站可直接运行二进制，或在明确允许共享主机网络时使用以下命令。确认主机的管理和代理端口空闲。

```bash
docker run --rm --network host --env-file ../secrets/vpn.env \
  -e VPN_CLIENT_CONFIG=/etc/caddy/vpn-client.json \
  -v "$PWD:/etc/caddy:ro" "$image" \
  caddy run --adapter caddyfile --config /etc/caddy/Caddyfile.vpn-client
```

<a id="systemd"></a>
## systemd 部署

以下示例用于有 `caddy` 服务账号的 Linux 网关。先把校验过的二进制安装为 `/usr/local/bin/caddy`，将选好的网关模板保存为 `/etc/caddy/Caddyfile`，将所需凭据文件放到 `/etc/caddy/`，所有者为 root、权限 0600。确保服务账号可读配置并可执行二进制。已有 Caddy 服务时修改原服务，避免重复监听。

保存为 `/etc/systemd/system/caddy-gateway.service`。只保留模板需要的 `EnvironmentFile` 行。纯代理和共享网关无需 `NET_ADMIN`。

```ini
[Unit]
Description=Caddy gateway
Wants=network-online.target
After=network-online.target

[Service]
User=caddy
Group=caddy
WorkingDirectory=/etc/caddy
StateDirectory=caddy
Environment=HOME=/var/lib/caddy
Environment=GODEBUG=http2xconnect=1
EnvironmentFile=/etc/caddy/vpn.env
EnvironmentFile=/etc/caddy/proxy.env
AmbientCapabilities=CAP_NET_BIND_SERVICE
ExecStartPre=/usr/local/bin/caddy validate --adapter caddyfile --config /etc/caddy/Caddyfile
ExecStart=/usr/local/bin/caddy run --adapter caddyfile --config /etc/caddy/Caddyfile
ExecReload=/usr/local/bin/caddy reload --adapter caddyfile --config /etc/caddy/Caddyfile
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now caddy-gateway
sudo systemctl status caddy-gateway
sudo journalctl -u caddy-gateway -n 50 --no-pager
```

用于 TUN 时，在 `AmbientCapabilities` 中追加 `CAP_NET_ADMIN` 和必要的 `CAP_NET_RAW`，并允许访问 TUN 设备。用于工作站时，将客户端入口保存为对应服务的 Caddyfile，增加 `Environment=VPN_CLIENT_CONFIG=/etc/caddy/vpn-client.json`，移除不用的凭据和低端口能力。多出口配置增加备用令牌对应的 `EnvironmentFile`。

<a id="troubleshooting"></a>
## 更新、停止与排查

- 前台运行可用 Ctrl+C 正常退出，后台进程可用 `../caddy stop`。systemd 使用 `sudo systemctl stop caddy-gateway`，容器使用 `docker stop caddy-gateway`。正常停止后检查自建的路由和设备已释放。
- 调整网页内容或普通路由后，先按原命令校验，再执行 `../caddy reload --adapter caddyfile --config Caddyfile.gateway` 或 `sudo systemctl reload caddy-gateway`。客户端 JSON 更新也要重新读取，执行 reload 时保持相同的 `VPN_CLIENT_CONFIG`。凭据或 ACL 变更会使受影响的会话重新鉴权。
- 修改环境、二进制、VPN 监听器、SNI 归属、UDP 包装器绑定、IP 身份集合、TUN 参数或现有客户端资源配置时，安排重启。systemd 单元变更后先 `sudo systemctl daemon-reload` 再 `sudo systemctl restart caddy-gateway`。不要在两代配置中同时占用同一设备或默认路由。

| 现象 | 优先检查 |
| --- | --- |
| `unknown directive` 或 `unknown forward proxy option` | 校验 SHA256 和模块来源，确认已使用本次构建。删去旧插件选项，按新模板重建授权 |
| 代理 400 / 505 | 普通 HTTP 的目标协议头是否齐全，是否误用了 H1 直连只开 H3/H2 的服务端。先试本地 3128 |
| 代理 407 / 403 | 分别核对账号密码、目标是否为允许的公网地址和端口。内网访问改用 VPN 授权 |
| 代理 502 | 检查中继到代理的 TLS、代理端 DNS 和到目标的 TCP 连通性。若已提交请求，先确认目标是否处理过 |
| TLS 证书错误或 VPN 421 | 检查 DNS、证书链、`server_name`、SNI、站点 Host 和站点引用的服务名。检查是否启用了全局 SNI 强校验 |
| VPN 400 / 403 | 400 先核对认证模式、SNI、节点 DNS SAN、客户端 CA 及授权是否停用。403 再查模式、目标网段、端口和并发流上限 |
| VPN TCP 正常，但 H2 的 UDP/IP 不通 | 确认进程启动前已有 `GODEBUG=http2xconnect=1`，重启后单独用 `["h2"]` 测试。再检查 `modes`、网段和端口 |
| 只能用 H2 | 确认 UDP 443、防火墙、前置转发、`packet_conn_wrappers` 和路径 MTU。H3 和原生 QUIC 都需要 UDP |
| DNS 超时 | 检查 1053 的 UDP/TCP、上游地址及 53 端口的双协议授权。确认 `dns_outbound` 是否覆盖了来源规则 |
| 能 ping 网关却无法访问内网 | 检查网关转发、内网回程或 NAT、授权目标、客户端 `ip route get` 和宿主机防火墙 |
| `lease_unavailable` 或没有发现服务 | 检查 DHCP 作用域、UDP 67、回程和地址冲突。mDNS 另查双端接口名、服务交集、UDP 5353 和组播权限 |
| 找不到 JSON 或端口已占用 | 检查工作目录、容器内绝对路径、管理端口和本地监听。用 `ss -lntup` 查看占用 |

## 版本对应的参考资料

- [正向代理参数及 CONNECT 行为](https://github.com/gsmlg-dev/caddy-plugins/tree/54eea8849426050987ba87ef7b64c0af9a08ca1e/forwardproxy) · [中继、远端和 PAC](https://github.com/gsmlg-dev/caddy-plugins/tree/54eea8849426050987ba87ef7b64c0af9a08ca1e/proxy-server)
- [VPN 服务端与会话扩展](https://github.com/gsmlg-dev/caddy-plugins/blob/54eea8849426050987ba87ef7b64c0af9a08ca1e/vpn/README.md) · [客户端配置与独立 Go / Rust CLI](https://github.com/gsmlg-dev/caddy-plugins/blob/54eea8849426050987ba87ef7b64c0af9a08ca1e/vpn/CLIENTS.md) · [协议规范](https://github.com/gsmlg-dev/caddy-plugins/blob/54eea8849426050987ba87ef7b64c0af9a08ca1e/vpn/spec/PROTOCOL.md)
- 发行包内嵌 Go 客户端，独立 CLI 需另行构建。[本版插件清单](https://github.com/gsmlg-ci/caddy/blob/v2.11.9/xcaddy.args) · [Caddyfile 官方文档](https://caddyserver.com/docs/caddyfile)
