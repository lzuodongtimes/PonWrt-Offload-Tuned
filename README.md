# PonWrt Offload Tuned

在 [Actions-PonWrt-AI-Offload-Fix](https://github.com/lzuodongtimes/Actions-PonWrt-AI-Offload-Fix) 的 v24 固件（已含 947-951 桥接/nft 卸载、952-954 桥接 VLAN、WireGuard ct zone 修复）之上，继续补齐 airoha PPE 硬件卸载链路与高并发稳定性，产出 an7581 / an7583 可刷固件。

## 构建方式

`.github/workflows/build.yml` 是自包含 meta-runner：运行时按固定 commit 拉 v24 配方的 `run` 步骤逐条执行（跳过 checkout 与 upload），再在本仓叠补钉与配置；新增改动全是可审计的小补丁。

推送 `build.yml`、`.github/patches/**`、`.github/fullcone/**`、`.github/fc/**` 会触发构建，产物发布为 `offload-tuned-v<run_number>`。补钉一律按**本次提交的 SHA** 拉取（避开 raw `main` 的 CDN 旧内容），并按 `.github/patches/manifest.json` 里的 `sha256` 逐个校验，不过直接中止。

## 六项对照

| # | 目标 | 做法 | 状态 |
|---|---|---|---|
| 1 | PPE FOE 表扩容 + CMA | `961`：DRAM 16K→32K；`963`：AN7583 再拉到 64K（7583 = 16K SRAM + 64K DRAM = 80K；7581 = 8K + 32K = 40K）；`CONFIG_DMA_CMA=y` + `CMA_SIZE_MBYTES=16` | 已实现（v24 固件已发布） |
| 2 | 下行桥接卸载 WAN→LAN | `962`：在 `airoha_ppe_flow_offload_replace()` 调用点识别桥主设备，用目的 MAC + VID 调 `br_fdb_find_port_rcu()` 换取真实出端口再交给 `prepare()`，查不到就返回 `-EOPNOTSUPP` 走软件转发；`964`：bridge 层新增 `br_fdb_find_port_rcu()`（纯 RCU + `dev_hold()`） | 已实现（v24 起编译通过，待实机验证） |
| 3 | `bind_rate=2` + UDP 老化 180s | `960` 改默认值；开机 `/etc/init.d/offload-tune` 再写 debugfs；老化写 sysctl | 已实现（v24 固件已发布） |
| 4 | fullconenat-nft 万级连接卡死 | 复用 ponwrt **自带** 的 `package/network/utils/fullconenat-nft`（它就是 `KernelPackage/nft-fullcone`，同一上游 commit `07d93b62`），只往里投一个 `020-batch-dying-tuples.patch`：`nf_nat_fullcone_handle_dying_tuples()` 每轮最多持锁搬 128 条，剩余交给 20ms 后的 delayed work；配置里显式选 `CONFIG_PACKAGE_kmod-nft-fullcone=y` | 已实现（v28 起内置 `kmod-nft-fullcone`；默认不接管 WAN NAT，见下） |
| 5 | `conntrack_max` / `backlog` / hashsize | `/etc/sysctl.d/99-offload.conf` + `/etc/modprobe.d/nf_conntrack.conf` | 已实现（v24 固件已发布） |
| 6 | 持久化 | 上述文件进 rootfs overlay | 已实现（v24 固件已发布） |

### 表容量说明

表项数按 2 的幂编码在 `PPE_DRAM_TB_NUM_ENTRY_MASK`（log2）。7583 的 DRAM 段设 64K（原厂口径），合计 80K 条，约 6.4MB 连续 DMA；7581 保持 32K，合计 40K 条，约 3.2MB。两档都靠 CMA 16MB 兜底，CMA 被占满时 `ppe_init` 会失败（以太网不可用），所以 CMA 是硬依赖。7583 的 64K 只有原厂验证过，本轮为第一次实机跑；7581 不变。

### ② 为什么是「调用点解析」而不是「驱动内部解析」

`airoha_ppe_foe_entry_prepare()` 里只要传入 `netdev`，就会 `netdev_priv(netdev)` 再 `airoha_is_valid_gdm_dev()`，而 `br-lan` 是桥主设备，必然返回 `-EINVAL`，下行 WAN→LAN 流根本进不了 PPE。桥主设备必须换成 FDB 查到的真实出端口；而 `br_fdb_find_port()` 内部带 `ASSERT_RTNL()`，这条路径跑在软中断上下文，拿 RTNL 是 sleeping-in-atomic。

因此 `964` 在 bridge 层加一个**不要求 RTNL** 的纯 RCU 查表（返回带 `dev_hold()` 引用），`962` 在 `flow_offload_replace()` 里（此处仍在进程上下文、`odev` 已解析）判桥、查 FDB、把 `br_out` 作为 `odev` 参数传下去，调用返回后立刻 `dev_put()`。这样驱动 `prepare()` 完全不用改签名，也不在数据面碰 RTNL。

查不到 FDB 时返回 `-EOPNOTSUPP`（不是硬错误），流量退回软件转发，不会断网。

## 新增补丁

- `960-ppe-bind-rate-2.patch`：bind_rate 30→2
- `961-foe-dram-32k.patch`：DRAM FOE 表 16K→32K
- `962-bridge-egress-fdb.patch`：调用点按 FDB 解析桥出端口（依赖 964）
- `963-foe-dram-64k-7583.patch`：AN7583 走 64K，其余走 32K
- `964-bridge-rcu-fdb.patch`：`br_fdb_find_port_rcu()` + `EXPORT_SYMBOL_GPL` + `CONFIG_BRIDGE=n` 空桩

五份均基于 6.18.60；`962`/`963`/`964` 已在「vanilla 6.18.60 + ponwrt 173 个 airoha 补丁 + 960/961」之后的源码上做过 dry-run 与逐行核对（`dev_hold()` 在 6.18.60 返回 `void`，不可赋值，这一点已修正）。

fullcone 侧只有一个包补丁 `.github/fullcone/002-batch-dying-tuples.patch`，投放时改名为 `020-`，保证排在 ponwrt 自带的 `010-fix-build-with-kernel-6.12.patch` 之后（`010` 已按内核版本处理了 `nft_expr_ops.validate` 的 6.12+ 两参签名，所以不再单独投 validate 补丁）。

## fullcone 的默认策略

只把 `fullcone` 表达式编译进固件、把规则留给用户显式加：**默认不接管 WAN NAT**。理由是把 `masq` 换成 fullcone 会改变 NAT 语义（没有 masquerade 的端口范围/回落行为），默认改掉风险过高。启用方法与持久化写法见 [docs/fullcone-enable.md](docs/fullcone-enable.md)。

## 构建期硬断言

- 五份补丁按 `manifest.json` 的 sha256 校验，不匹配即 `exit`
- 补丁必须出现在 `target/linux/airoha/patches-6.18`
- `config-6.18` 必须含 `CONFIG_CMA=y` / `CONFIG_DMA_CMA=y` / `CONFIG_CMA_SIZE_MBYTES=16`
- fullcone：`.github/fc/setup.py` 断言 ponwrt 自带包存在且仍是 `KernelPackage/nft-fullcone`、上游 commit 仍为 `07d93b62`、补丁落到 `patches/020-` 且排序在 `010` 之后；配置阶段再断言 `CONFIG_PACKAGE_kmod-nft-fullcone=y`
- 每个目标至少 1 个 `*sysupgrade*`，否则不发 release

## 实机自查

```sh
cat /proc/sys/net/netfilter/nf_conntrack_max        # 65536
cat /proc/sys/net/core/netdev_max_backlog           # 8192
cat /sys/module/nf_conntrack/parameters/hashsize    # 16384
cat /proc/sys/net/netfilter/nf_conntrack_udp_timeout # 180
ls /sys/kernel/debug/ppe/                           # bind_rate 应为 2 2
lsmod | grep nft_fullcone                           # ④：模块应已加载（用 fullcone 规则后）
```

看下行卸载是否生效：`cat /sys/kernel/debug/ppe/bind`（或 `ppe/stat`）里的绑定条目应出现 LAN 侧出端口，且 `nft` 计数器不再增长（流量已进硬件）。
