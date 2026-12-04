# PonWrt Offload Tuned

在 [Actions-PonWrt-AI-Offload-Fix](https://github.com/lzuodongtimes/Actions-PonWrt-AI-Offload-Fix) 的 v24 固件（已含 947-951 桥接/nft 卸载、952-954 桥接 VLAN、WireGuard ct zone 修复）之上，继续补齐 airoha PPE 硬件卸载链路与高并发稳定性，产出 an7581 / an7583 可刷固件。

## 构建方式

`.github/workflows/build.yml` 是自包含 meta-runner：运行时按固定 commit 拉 v24 配方的 `run` 步骤逐条执行（跳过 checkout 与 upload），再在本仓叠补钉与配置；新增改动全是可审计的小补丁。

推送 `build.yml`、`.github/patches/**`、`.github/fullcone/**`、`.github/fc/**` 会触发构建，产物发布为 `offload-tuned-v<run_number>`。补钉一律按**本次提交的 SHA** 拉取（避开 raw `main` 的 CDN 旧内容），并按 `.github/patches/manifest.json` 里的 `sha256` 逐个校验，不过直接中止。

## 六项对照

| # | 目标 | 做法 | 状态 |
|---|---|---|---|
| 1 | PPE FOE 表扩容 + CMA | `963`：DRAM FOE 表直接 64K（7581/7583 同一口径，对齐原厂 5MB=64K×80B、64KB 对齐）；`CONFIG_DMA_CMA=y` + `CMA_SIZE_MBYTES=16` | 已实现（待实机确认 attach） |
| 2 | 下行桥接卸载 WAN→LAN | `962`：在 `airoha_ppe_flow_offload_replace()` 调用点识别桥主设备，用目的 MAC + VID 调 `br_fdb_find_port_rcu()` 换取真实出端口再交给 `prepare()`，查不到就返回 `-EOPNOTSUPP` 走软件转发；`964`：bridge 层新增 `br_fdb_find_port_rcu()`（纯 RCU + `dev_hold()`） | **未接入**：两份补丁在仓里但不在 `manifest.json`，当前固件不含 |
| 3 | `bind_rate=2` + UDP 老化 180s | `960` 改默认值；开机 `/etc/init.d/offload-tune`（带 `rc.d/S95` 链接）再写 debugfs；老化写 sysctl | 已实现（v24 已发布） |
| 4 | fullconenat-nft 万级连接卡死 | 复用 ponwrt **自带** 的 `package/network/utils/fullconenat-nft`（它就是 `KernelPackage/nft-fullcone`，同一上游 commit `07d93b62`），只往里投 `020-batch-dying-tuples.patch`：`nf_nat_fullcone_handle_dying_tuples()` 每轮最多持锁搬 128 条，剩余交给 20ms 后的 delayed work | 已实现（模块随固件发布，开关见下） |
| 5 | `conntrack_max` / `backlog` / hashsize | `/etc/sysctl.d/99-offload.conf` + `/etc/modprobe.d/nf_conntrack.conf` | 已实现（v24 已发布） |
| 6 | 持久化 | 上述文件进 rootfs overlay（`/tmp/pw/files`），由 `prepare_rootfs` 合并 | 已实现（v24 已发布） |

### 表容量说明

表项数按 2 的幂编码在 `PPE_DRAM_TB_NUM_ENTRY_MASK`（3 bit，上限 64K）。7581 与 7583 的 DRAM 段都按原厂口径设 **64K**：两份原厂固件的初始化函数里都是 `memblock_alloc(0x500000)`，即 5MB = 64K × 80B，而且原厂内核只交基址、不写 `TB_CFG`。整块表约 6.4MB 连续 DMA，靠 CMA 16MB 兜底，CMA 被占满时 `ppe_init` 会失败（以太网不可用），所以 CMA 是硬依赖。

### ② 为什么是「调用点解析」而不是「驱动内部解析」

`airoha_ppe_foe_entry_prepare()` 里只要传入 `netdev`，就会 `netdev_priv(netdev)` 再 `airoha_is_valid_gdm_dev()`，而 `br-lan` 是桥主设备，必然返回 `-EINVAL`，下行 WAN→LAN 流根本进不了 PPE。桥主设备必须换成 FDB 查到的真实出端口；而 `br_fdb_find_port()` 内部带 `ASSERT_RTNL()`，这条路径跑在软中断上下文，拿 RTNL 是 sleeping-in-atomic。

因此 `964` 在 bridge 层加一个**不要求 RTNL** 的纯 RCU 查表（返回带 `dev_hold()` 引用），`962` 在 `flow_offload_replace()` 里（此处仍在进程上下文、`odev` 已解析）判桥、查 FDB、把 `br_out` 作为 `odev` 参数传下去，调用返回后立即 `dev_put()`。查不到 FDB 时返回 `-EOPNOTSUPP`（不是硬错误），流量退回软件转发，不会断网。

## fullcone：默认就是开着的，开关在防火墙页

关键一点：ponwrt 的 firewall4 自带 fullcone 支持（`package/network/config/firewall4/patches/001-...`），它的 `/etc/config/firewall` 里预置了 `option fullcone 1`，并在 `fullcone` 可用时**用 fullcone 取代该 zone 的 masq**（不是两套同时生效）；运行时若 `nft -c` 校验失败它会自动全局回退 masq。所以：

- **新刷（factory / 首次启动）：默认 fullcone 开启**，只要 `kmod-nft-fullcone` 在（本固件已内置）；
- **从旧固件 sysupgrade 保留了 `/etc/config/firewall`：** 那里面没有这一项时按 `0` 处理，即默认关闭，需要在网页上打开；
- `fullcone6` 保持 `0`，IPv6 仍走 masq。

开关位置：**防火墙 → 区域设置/常规设置**里的「启用 FullCone NAT」勾选框，与 pbs05 的页面一致（由 ponwrt 的 firewall4 LuCI 提供），后台就是 `firewall.@defaults[0].fullcone` + `fw4 reload`。本仓不额外装 LuCI 应用，也没有 `fullcone on/off` 脚本。

实现细节与 dying-tuple 批处理说明见 [docs/fullcone-enable.md](docs/fullcone-enable.md)。

## 新增补丁与文件

内核侧七份（基于 6.18.60，按 `manifest.json` 顺序应用）：

- `960-ppe-bind-rate-2.patch`：bind_rate 30→2
- `963-foe-dram-64k-7583.patch`：DRAM FOE 表 64K，7581/7583 通用（按原厂 5MB/64KB 对齐口径）
- `966-default-bridge-offload.patch`：默认打开桥接口卸载（把 `946` 引入的 `nft_bridge_offload` 默认值改为 1）
- `980-netfilter-conntrack-buckets-32768.patch`：conntrack hashsize 32768
- `981-ppe-attach-diag.patch`：attach 各阶段日志（`ppe offload setup begin, dram=<N> total=<M>`）
- `982-bind-rate-derived.patch`：撤掉 `928` 引入的 debugfs `bind_rate` 写入口（改为只记日志）
- `983-ppe-hw-baseline.patch`：打印分配到的表 DMA 是否 64KB 对齐，并读回上电默认 `TB_CFG/TB_BASE/TB_HASH_CFG/GLO_CFG`（对照原厂「只交基址」的基线）

fullcone 侧只有一个包补丁 `.github/fullcone/002-batch-dying-tuples.patch`，投放时改名为 `020-`，保证排在 ponwrt 自带的 `010-fix-build-with-kernel-6.12.patch` 之后（`010` 已按内核版本处理了 `nft_expr_ops.validate` 的 6.12+ 两参签名）。

## 构建期校验（每轮都跑，不通过就不发版）

源码级：

- 七份补丁按 `manifest.json` 的 sha256 校验，不匹配即 `exit`
- 补丁必须出现在 `target/linux/airoha/patches-6.18`
- `config-6.18` 必须含 `CONFIG_CMA=y` / `CONFIG_DMA_CMA=y` / `CONFIG_CMA_SIZE_MBYTES=16` / `CONFIG_BRIDGE=y`；出现 `CONFIG_BRIDGE=m` 直接失败
- fullcone：断言 ponwrt 自带包存在且仍是 `KernelPackage/nft-fullcone`、上游 commit 仍为 `07d93b62`、补丁落到 `patches/020-` 且排序在 `010` 之后

产物级（注入在 step 13 的脚本落盘前完成，与编译同一次执行，不是事后比对）：

- 内核最终 `.config` 必须含 `CONFIG_CMA_SIZE_MBYTES=16` / `CONFIG_BRIDGE=y`（fullcone 是模块，按 `nft_fullcone.ko` 判定，不看 `=y`）
- 必须存在 `nft_fullcone.ko`、`kmod-nft-fullcone_*`（本树用 apk 打包，断言同时接受 `.apk` 与 `.ipk`）
- rootfs 暂存目录必须含 `99-offload.conf`、`offload-tune`、`S95offload-tune`、`nf_conntrack.conf`
- 每个目标至少 1 个 `*sysupgrade*`

## 实机自查

```sh
cat /proc/sys/net/netfilter/nf_conntrack_max         # 65536
cat /proc/sys/net/core/netdev_max_backlog            # 8192
cat /sys/module/nf_conntrack/parameters/hashsize     # 32768
cat /proc/sys/net/netfilter/nf_conntrack_udp_timeout # 180
ls /sys/kernel/debug/ppe/                            # bind_rate 应为 2 2
lsmod | grep nft_fullcone                            # ④ 模块已加载
uci get firewall.@defaults[0].fullcone               # 1=开 0=关
nft list ruleset | grep fullcone                     # 开启后应有 fullcone 规则
cat /proc/sys/net/netfilter/nf_conntrack_count       # 连接数
```

看下行卸载是否生效：`cat /sys/kernel/debug/ppe/bind`（或 `ppe/stat`）里的绑定条目应出现 LAN 侧出端口，且 `nft` 计数器不再增长（流量已进硬件）。

## 仍需真机确认的两点

1. 7581（8K SRAM + 64K DRAM = 72K）与 7583（16K SRAM + 64K DRAM = 80K）在 2–3 万连接下的内存与丢包表现，DRAM 表 6.4MB 由 16MB CMA 兜底是否够；
2. 桥接下行在真实局域网设备组合下是否真的进 PPE（FDB 命中率、`vlan_filtering` 开启时不命中会回软件转发，属预期而非故障）。
