# PonWrt Offload Tuned

Nokia XG-040G-MD（Airoha AN7581 / `nokia,xg-040g-md-ubiairoha,an7581airoha,en7581`）的自建固件，目标是**开箱即用的 PPE 硬件卸载**与**万级连接下的稳定转发**，产出 an7581 / an7583 两套可刷镜像。

基线是 v24 固件（已含 947-951 桥接/nft 卸载、952-954 桥接 VLAN、WireGuard ct zone 修复）。那套配方原本放在 `lzuodongtimes/Actions-PonWrt-AI-Offload-Fix`，**该仓库已被删除**（raw 与仓库页均 404），所以配方与其依赖的 676/942-951 补丁现在内置在本仓，见「构建方式」。

当前固件对应 18 条内核补丁 + 2 份运行期注入补丁 + 1 条 fullcone 包补丁，清单以 `.github/patches/manifest.json` 为唯一口径。

## 构建方式

`.github/workflows/build.yml` 是自包含 meta-runner：

1. 解包 `.github/fc/vendor.tar.xz.b64`（25 KB，base64 的 xz）到 `/tmp/fcvend`，里面是 v24 配方的 `recipe.yml` 和 13 个桥接补丁（676、942-951、952-954）；
2. 按配方逐步执行（跳过首尾的 checkout / upload），步骤序号与原先一致；
3. 在第 7 步之后叠本仓补丁、改 dts、改内核配置、装 rootfs overlay；
4. 产物级校验注入到 step 13 的清理行**之前**，编译与校验同一次执行，不是事后比对。

两个细节值得记：

- 配方第 1 步就 `sudo rm -rf /tmp/* /var/tmp/*`，会把刚解出来的 `/tmp/fcvend` 一起删掉（run #183 死在 `step06` 的 `cp: cannot stat`）。所以解包做成可重入的 `ensure_vend()`，**每个步骤开跑前重新铺一遍**，并把补丁字节在启动时读进内存。
- fullcone 的投放逻辑在 `.github/fc/setup.py`，改逻辑只改那一个文件。

推送 `.github/workflows/build.yml`、`.github/patches/**`、`.github/fullcone/**`、`.github/fc/**` 触发构建，产物发布为 `offload-tuned-v<run_number>`，并发组 `offload-tuned`（新提交打断旧构建）。

补丁一律按**本次提交的 SHA** 拉取（避开 raw `main` 的 CDN 旧内容），并按 `manifest.json` 的 `sha256` 逐个校验，不匹配直接中止。

## 内核补丁（manifest 18 条）

| 分组 | 补丁 | 作用 |
|---|---|---|
| 表容量 | `963-foe-dram-64k-7583` | DRAM FOE 表 64K（7581/7583 同一口径），`dmam_alloc_coherent` 失败回落 16K，dmesg 打 `alloc failed`，保证 `npu_attached` 不会变 0 |
| 绑定阈值 | `960-ppe-bind-rate-2` | 表真到 64K 才把 L2B/L3 bind 阈值 30→2，否则保持 30；同 hunk 把 `bridge_tag_ingress` 归 0（开源默认 1 与 release 口径相反，是「开关看着关了」的元凶之一） |
| 绑定阈值 | `982-bind-rate-derived` | 撤掉 `928` 引入的 debugfs `bind_rate` 写入口，改为只记日志，值由表容量推导 |
| 表基线 | `983-ppe-hw-baseline` | 打印表 DMA 是否 64KB 对齐，并读回上电默认 `TB_CFG / TB_BASE / TB_HASH_CFG / GLO_CFG` |
| 时序 | `985-ppe-prebind` | 运行期重写 `PPE_TB_CFG` 的入口，用于不刷机验证 attach 前写寄存器的时序差异 |
| attach | `981-ppe-attach-diag` | attach 各阶段日志（`ppe offload setup begin, dram=<N> total=<M>`） |
| attach | `987-ppe-pse-rsv-probe` | PPE 端口的 PSE 输出队列在 probe 阶段就预留：本驱动是惰性 attach，等建流时读 `GLO_CFG.EN` 永远是 0，PPE1/PPE2 队列从来没预留页 |
| 桥接归类 | `988-ppe-nft-bridge-offload-default` | `nft_bridge_offload` 默认 1。保持 0 时桥接流会被当三层 HNAPT 处理，硬件表里写一条错误 NAT 项 |
| 桥接归类 | `989-ppe-nft-bridge-only-eth-mangle` | 用「MANGLE 动作的 header 类型」区分桥接流与三层流：出现非 ETH 的 MANGLE 就是三层流，不能归成桥接（否则写 0x8864 死表项，NAT 流又被整条丢） |
| L2 自学习 | `995-ppe-l2-selflearn` | 软件 `l2_flows` 查不到记录时，用报文本身 + 网桥 FDB 反推出口，自行组装 BRIDGE 记录让硬件走完 bind |
| L2 自学习 | `997-bridge-selflearn-fdb-vlan` | 自学习时 FDB 查表所用的 VLAN（`bridge_fdb_vid`，0=自动） |
| L2 自学习 | `999-bridge-selflearn-default-off` | `bridge_selflearn` 出厂默认 0。刷机后先保证网络正常，再由人工运行期打开逐项观察 |
| 出口编码 | `994-ppe-l2-pppoe-session` | PPPoE 会话帧的 L2B 表项必须带 `IB1_PPPOE` 与会话号，否则硬件命中却因会话元数据缺失把包丢掉 |
| 出口编码 | `996-bridge-egress-encode` | 覆盖 BRIDGE 表项的出口编码（`bridge_pse_port` / `bridge_port_ag` / `bridge_nbq`，负数=沿用驱动默认） |
| 出口编码 | `998-bridge-egress-vlan` | 入口剥掉外层标签后出口不带标签，对端丢弃；设 `bridge_egress_vlan=3130` 即补回 |
| 出口编码 | `999b-bridge-vlan-direction` | 只有出口是 PON（trunk）才补标签，朝 lan 这类 access 口必须不带；同时补的 `VLAN_LAYER` 置 1 |
| 并发 | `980-netfilter-conntrack-buckets-32768` | 6.18.60 按内存只算出 ~3.4K 桶，65536 上限下平均每桶 19 条；下限抬到 32768（每桶 2 条） |

`999b` 的文件内容就是 `1001-bridge-vlan-direction`（两者逐字节相同，改名只为排序）。

**只入库、未投放**（不在 `manifest.json`，固件里不含）：`1000-bridge-egress-tag-kind`（0x2E 半字 bit9:8 标签类型，默认 0 即保持现状，供在线试探）、`961`/`962`/`964`（自建 bridge 核心与 FDB 解析，实机证明「开关对了就能卸载」后全撤）、`965`、`966`（已被 988 取代）、`969`、`971`-`977`（L2 键打包实验）、`990`-`993`。

### 运行期注入的两份

- `984-ppe-foe-reserved`：在 `an7581.dtsi` 插 `ppe-foe@84a00000` 保留区（`0x640000` = 6.4MB），补丁本体与 `.sha256` 从本仓按 SHA 拉取，落盘前校验；
- `951`：桥接硬件诊断，由配方第 7 步重写并带 sha 断言。

### fullcone 包补丁

`020-batch-dying-tuples.patch`：`nf_nat_fullcone_handle_dying_tuples()` 每轮最多持锁搬 128 条，剩余交给 20ms 后的 delayed work。投放时由 `setup.py` 改名为 `020-`，保证排在 ponwrt 自带的 `010-fix-build-with-kernel-6.12.patch` 之后。

`.github/fullcone/003-adaptive-dying-drain.patch`（连续最多 8 轮零延迟再让出 20ms）**只入库不投放**：QEMU 实测量化后，45.5k 条一次性 dying 从 7.85 s 排空提升到 1.11 s，但正常转发场景基本碰不到这个水位。

## 运行期 overlay

- `/etc/sysctl.d/99-offload.conf`：`nf_conntrack_max=65536`、`nf_conntrack_udp_timeout=180`、`udp_timeout_stream=180`、`netdev_max_backlog=8192`、`tcp_timeout_established=7440`
- `/etc/modprobe.d/nf_conntrack.conf`：`hashsize=32768`
- `/etc/init.d/offload-tune`（`START=95`，带 `/etc/rc.d/S95offload-tune` 链接，否则 OpenWrt 不会自动跑）：
  - 挂 debugfs、`modprobe nf_conntrack`
  - AN7581 守卫的 GDM1 长帧门限兜底：`devmem 0x1fb50514 32 0x3F00003C`（只对 `compatible` 含 `an7581` 的机器执行）。GDM1 在启动早期被写成 1700，驱动 probe 只统一写 GDM2/3/4；实机读回 uptime 8 小时仍为 `0x3F00003C`，不是持续覆盖，开机补一次即可
  - `echo "2 2" > /sys/kernel/debug/ppe/bind_rate`
  - `sysctl -p`

这些文件进 `files/` rootfs overlay，由 `prepare_rootfs` 在打镜像时合并。

## 构建期校验

源码级：

- 18 条补丁按 `manifest.json` 的 sha256 校验，不匹配即 `exit`
- 补丁必须出现在 `target/linux/airoha/patches-6.18`
- `config-6.18` 必须含 `CONFIG_CMA=y` / `CONFIG_DMA_CMA=y` / `CONFIG_CMA_SIZE_MBYTES=16` / `CONFIG_CMA_ALIGNMENT=8` / `CONFIG_BRIDGE=y`；出现 `CONFIG_BRIDGE=m` 直接失败（962/964 时代依赖内置 bridge，模块化会链接不上）
- fullcone：断言 ponwrt 自带包仍是 `KernelPackage/nft-fullcone`、上游 commit 仍为 `07d93b62`、补丁落到 `patches/020-` 且排序在 `010` 之后

产物级（注入在 step 13 的清理行之前，与编译同一次执行）：

- 内核最终 `.config` 含 `CONFIG_CMA_SIZE_MBYTES=16` / `CONFIG_BRIDGE=y`
- 存在 `nft_fullcone.ko` 与 `kmod-nft-fullcone*` 包（本树用 apk 打包，断言同时接受 `.apk`）
- 每个 `target-dir-*` 里 `/etc/sysctl.d/99-offload.conf`、`/etc/init.d/offload-tune`、`/etc/modprobe.d/nf_conntrack.conf`、`/etc/rc.d/S95offload-tune` 四件齐全
- dts 里有 `ppe-foe@84a00000`、补丁目录里有 `984-ppe-foe-reserved.patch`
- 每个目标至少 1 个 `*sysupgrade*`

注意 rootfs 文件只能在 `build_dir/.../target-dir-<pkg>` 里查：顶层 `files/` 是 `prepare_rootfs()` 打镜像时才叠加的，`staging_dir/.../root-*` 永远不含 overlay。

## 不刷机试探用的模块参数

`airoha_eth` / `airoha_ppe` 上带了一批运行期开关，默认值都是「与现状一致」，改完即刻生效、重启即回：

```sh
ls /sys/module/airoha_ppe/parameters/    # bridge_selflearn bridge_fdb_vid bridge_egress_vlan
ls /sys/module/airoha_eth/parameters/    # nft_bridge_offload bridge_pppoe_sid
```

- `bridge_selflearn`（默认 0）：L2 桥接自学习总开关
- `bridge_fdb_vid`（0=自动）：自学习时 FDB 查表所用 VLAN
- `bridge_egress_vlan`（0=关）：出口补打 VLAN 号
- `bridge_vlan_dir_fix`：桥接 VLAN 方向修正（只有 PON 出口补标签）
- `bridge_pse_port` / `bridge_port_ag` / `bridge_nbq`（负数=沿用驱动默认）：BRIDGE 表项出口编码
- `bridge_pppoe_sid`：PPPoE 会话号注入
- `l2_dbg_left`（986，只读诊断）：对未命中软件表的 L2 查表打印报文本地键与硬件同 hash 项，不改转发
- `airoha_ppe_prebind`（985）：写参数即按当前值刷新 `PPE_TB_CFG`

## fullcone：默认就是开着的

ponwrt 的 firewall4 自带 fullcone 支持（`package/network/config/firewall4/patches/001-...`），`/etc/config/firewall` 里预置了 `option fullcone 1`，并在可用时**用 fullcone 取代该 zone 的 masq**（不是两套同时生效）；运行时若 `nft -c` 校验失败会自动回退 masq。

- **新刷（factory / 首次启动）：默认 fullcone 开启**，只要 `kmod-nft-fullcone` 在（本固件内置）
- **sysupgrade 保留旧 `/etc/config/firewall`：** 没有该项时按 `0`，即默认关闭，需要在网页上打开
- `fullcone6` 保持 `0`，IPv6 仍走 masq

开关位置：**防火墙 → 区域设置/常规设置 → 启用 FullCone NAT**（后台是 `firewall.@defaults[0].fullcone` + `fw4 reload`）。本仓不额外装 LuCI 应用，也没有 `fullcone on/off` 脚本。实现细节见 [docs/fullcone-enable.md](docs/fullcone-enable.md)。

## 实机自查

```sh
cat /sys/kernel/debug/ppe/config                      # 64K 生效时 shift=6；回落 16K 时为 4
wc -l /sys/kernel/debug/ppe/entries                   # 有 L2B 条目
cat /sys/kernel/debug/ppe/bind_rate                   # 2 2（64K 成）/ 30 30（回落）
cat /sys/module/airoha_eth/parameters/nft_bridge_offload   # 1
cat /proc/sys/net/netfilter/nf_conntrack_max          # 65536
cat /proc/sys/net/netfilter/nf_conntrack_buckets      # 32768
cat /proc/sys/net/core/netdev_max_backlog             # 8192
cat /proc/sys/net/netfilter/nf_conntrack_udp_timeout  # 180
devmem 0x1fb50514 32                                  # 0x3F00003C（GDM1 长帧门限）
uci get firewall.@defaults[0].fullcone                # 1=开 0=关
nft list ruleset | grep -c "ct zone"                  # 0
dmesg | grep -i "airoha:"                             # 无 alloc failed / attach 失败
```

下行卸载是否生效看 `cat /sys/kernel/debug/ppe/bind`（或 `ppe/stat`）：绑定条目应出现 LAN 侧真实出端口，且 `nft` 计数器不再增长。

## 已知边界

1. **64K 是我们的扩容选择，不是原厂默认。** 原厂 FOE 表由 `TB_CFG` bit[2:0] 决定（条目 = `1024 << n`），复位值对应 16K；原厂内核只分配、清零、交基址，全内核没有一处写 `TB_CFG`。5MB / 64KB 对齐的缓冲池是 PPE 表池规格，不能反推成 64K 条。本驱动按 5MB 池规格把 DRAM 表配到 64K（4 倍），单条约 80B → DRAM 表 5MB 再加 SRAM 表，合计约 6.4MB，靠 CMA 16MB 兜底；CMA 占满时 `ppe_init` 失败（以太网不可用），所以 CMA 是硬依赖。
2. 表内存仍是 `dmam_alloc_coherent`（页对齐），不是原厂的 64KB 对齐非 CMA 分配，`983` 只 warn 不阻断。
3. `bridge_selflearn` 出厂关：桥接自学习是逐项在线观察的路径，默认开着有带错误表项开机的风险。
4. 020 的批处理上限由 20ms 定时决定，与 CPU 快慢无关：超 6.4k/s 的 dying 队列只增不减，代价是端口回收被推迟，但不丢包、不卡转发。

## 仍需真机确认

- 7581 / 7583 的 64K 条 DRAM 表在 2–3 万连接下的内存与丢包表现，6.4MB 表由 16MB CMA 兜底是否够；
- 桥接下行在真实局域网设备组合下是否真的进 PPE（FDB 命中率；`vlan_filtering` 开启时不命中回软件转发，属预期）；
- 路由模式 + NAT + FullCone 的端到端实机验证。
