# PonWrt Offload Tuned

在 [Actions-PonWrt-AI-Offload-Fix](https://github.com/lzuodongtimes/Actions-PonWrt-AI-Offload-Fix) 的 v24 固件（已含 947-951 桥接/nft 卸载、952-954 桥接 VLAN、WireGuard ct zone 修复）之上，继续补齐 airoha PPE 硬件卸载链路与高并发稳定性，产出 an7581 / an7583 可刷固件。

## 构建方式

`.github/workflows/build.yml` 是自包含 meta-runner：运行时按固定 commit 拉 v24 配方的 `run` 步骤逐条执行（跳过 checkout 与 upload），再在本仓叠补钉与配置；新增改动全是可审计的小补丁。

推送 `build.yml` 或 `.github/patches/**` 会触发构建，产物发布为 `offload-tuned-v<run_number>`。补钉一律按**本次提交的 SHA** 拉取（避开 raw `main` 的 CDN 旧内容），并按 `.github/patches/manifest.json` 里的 `sha256` 逐个校验，不过直接中止。

## 六项对照

| # | 目标 | 做法 | 状态 |
|---|---|---|---|
| 1 | PPE FOE 表扩容 + CMA | `961`：DRAM 16K→32K；`963`：AN7583 再拉到 64K（7583 = 16K SRAM + 64K DRAM = 80K；7581 = 8K + 32K = 40K）；`CONFIG_DMA_CMA=y` + `CMA_SIZE_MBYTES=16` | 已实现（v11 固件已验证） |
| 2 | 下行桥接卸载 WAN→LAN | `962` v2：桥主设备按目的 MAC 查桥 FDB 还原真实出端口（数据面不拿 RTNL）；`964`：bridge 层新增 `br_fdb_find_port_rcu()`，纯 RCU 查询 + `dev_hold()/dev_put()` 引用；TTL/Hop 递减源码本就置位 | 已实现（待本轮固件实机验证） |
| 3 | `bind_rate=2` + UDP 老化 180s | `960` 改默认值；开机 `/etc/init.d/offload-tune` 再写 debugfs；老化写 sysctl | 已实现（v11 固件已验证） |
| 4 | fullconenat-nft 万级连接卡死 | 根因已定位到 `nf_nat_fullcone_handle_dying_tuples()` 无上界持锁扫 `dying_tuple_list`；批量化改造方案见 [docs/fullconenat-plan.md](docs/fullconenat-plan.md)。上游 2023 代码已在 6.18.60 上编译通过（仅需 `nft_expr_ops.validate` 三参→两参） | **未做**：ponwrt 仓库没有现成 kmod 包，且 `NF_CONNTRACK_EVENTS` 依赖 `NETFILTER_ADVANCED`（ponwrt 默认关），要真打进固件必须同时新增包并翻开关 |
| 5 | `conntrack_max` / `backlog` / hashsize | `/etc/sysctl.d/99-offload.conf` + `/etc/modprobe.d/nf_conntrack.conf` | 已实现（v11 固件已验证） |
| 6 | 持久化 | 上述文件进 rootfs overlay | 已实现（v11 固件已验证） |

### 表容量说明

表项数按 2 的幂编码在 `PPE_DRAM_TB_NUM_ENTRY_MASK`（log2）。7583 的 DRAM 段设 64K（原厂口径），合计 80K 条，约 6.4MB 连续 DMA；7581 保持 32K，合计 40K 条，约 3.2MB。两档都靠 CMA 16MB 兜底，CMA 被占满时 `ppe_init` 会失败（以太网不可用），所以 CMA 是硬依赖。7583 的 64K 只有原厂验证过，本轮为第一次实机跑；7581 不变。

### ② 的为什么必须分两个补丁

`airoha_ppe_foe_entry_prepare()` 里只要传入 `netdev`，就会 `netdev_priv(netdev)` 再 `airoha_is_valid_gdm_dev()`，而 `br-lan` 是桥主设备，必然返回 `-EINVAL`，下行 WAN→LAN 流根本进不了 PPE。修法只能在驱动内把桥主设备换成 FDB 查到的真实出端口；但 `br_fdb_find_port()` 内部带 `ASSERT_RTNL()`，而这条路径跑在软中断上下文，拿 RTNL 是 sleeping-in-atomic。因此拆成：`964` 在 bridge 层加一个 **不要求 RTNL** 的纯 RCU 查表（返回带 `dev_hold()` 引用），`962` v2 在驱动里调用它，并在三个出口（`-EINVAL`、`pon_select_flow` 失败、正常返回）都 `dev_put()`，同时把 DSA 用户口重新过一遍 `airoha_get_dsa_port()` 换回 conduit。

## 新增补丁

- `960-ppe-bind-rate-2.patch`：bind_rate 30→2
- `961-foe-dram-32k.patch`：DRAM FOE 表 16K→32K
- `962-bridge-egress-fdb-v2.patch`：桥主设备按 FDB 解析真实出端口（依赖 964，`if_bridge.h` 声明）
- `963-foe-dram-64k-7583.patch`：AN7583 走 64K，其余走 32K
- `964-bridge-rcu-fdb.patch`：`br_fdb_find_port_rcu()` + `EXPORT_SYMBOL_GPL` + `CONFIG_BRIDGE=n` 空桩

五份均基于 6.18.60；`962`/`963`/`964` 已在「vanilla 6.18.60 + ponwrt 173 个 airoha 补丁 + 960/961」之后的源码上做过 dry-run 与逐行核对（`dev_hold()` 在 6.18.60 返回 `void`，不可赋值，这一点已修正）。

## 构建期硬断言

- 五份补丁按 `manifest.json` 的 sha256 校验，不匹配即 `exit`
- 补丁必须出现在 `target/linux/airoha/patches-6.18`
- `config-6.18` 必须含 `CONFIG_CMA=y` / `CONFIG_DMA_CMA=y` / `CONFIG_CMA_SIZE_MBYTES=16`
- 每个目标至少 1 个 `*sysupgrade*`，否则不发 release

## 实机自查

```sh
cat /proc/sys/net/netfilter/nf_conntrack_max        # 65536
cat /proc/sys/net/core/netdev_max_backlog           # 8192
cat /sys/module/nf_conntrack/parameters/hashsize    # 16384
cat /proc/sys/net/netfilter/nf_conntrack_udp_timeout # 180
ls /sys/kernel/debug/ppe/                           # bind_rate 应为 2 2
```

看下行卸载是否生效：`cat /sys/kernel/debug/ppe/bind`（或 `ppe/stat`）里的绑定条目应出现 LAN 侧出端口，且 `nft` 计数器不再增长（流量已进硬件）。
