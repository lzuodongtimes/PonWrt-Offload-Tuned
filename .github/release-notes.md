基线策略：跟随 `pbs05/ponwrt` 与内核主线，不钉版；只在编译树里撤掉 #322 之后上游新增的 AN7581 数据面改动，使桥接上行数据面回到 v322 稳定基线。

## 本版核心：修复 AN7581 桥接透传上行震荡（#384 起，已实测确认）

- 现象：AN7581、光桥接透传给主路由拨号、光猫 5.3，刷 #376/#379 后上传速率明显震荡，刷回 #322 则基本是一条稳定直线。
- 根因：#322 → #379 上游前进 1303 个提交、内核 6.18.60 → 6.18.67、airoha 补丁 173 → 218（新增 74 / 删 29 / 改 5）。其中一整批新增补丁直接改动 AN7581 上行数据面：QDMA0/1 SRAM 动态拥塞阈值（250µs 重算 + WRED/DEI 丢弃）、WED、intra-BSS 直通、991 CPU 直写 PPE、TX busy 重试与 IRQ marker、PON 分类器延迟回收，并新增两个开机脚本覆盖中断亲和与 socket 缓冲。桥接透传上行正好走 LAN → PPE L2B → QDMA1 WAN TX → PON，是这批改动的影响面。
- 处理：按用户选定的「继续跟随上游、关掉可疑补丁」方案，`build.yml` 的 `UPSTREAM_DISABLE` 撤掉这 28 条数据面补丁与两个 init.d 脚本（`airoha-irq-affinity`、`ponwrt-net-tune`），移除 `CONFIG_NET_AIROHA_SOC_WED` / `CONFIG_NET_MEDIATEK_WED_COMMON`，并撤掉 `airoha-en7581-mt7916-npu-firmware` 与 pbs05/mt76 的 NPU fork（回到通用 openwrt/mt76）；`999z2` / `999zz2` 已适配撤掉 intra/fin_relearn 后的基线，全部 856 条落地补丁 0 FAIL。
- 实测结果：刷 #384 后上传恢复 v322 式稳定直线，问题闭环。

**NPU 状态（重要）**：AN7581 主 SoC 的 NPU/PPE 硬件加速**照常启用**，`CONFIG_NET_AIROHA_NPU=y` 与 `airoha-en7581-npu-firmware` 均保留，991 整条撤掉后回到 `airoha_ppe_npu_get()` 固件初始化路径。被关闭的仅是 v379 新增的 MT7916 Wi-Fi 侧 NPU 固件包 + WED 无线卸载链路（v322 本来就没有）。AN7583 共用数据面代码与两个开机脚本同样回到 v322 行为，其 `airoha-an7583-clanker-npu-firmware` 未动。

**保留的上游更新**：新机型（HG5385F CT/USB-SFP、HG5380A/HG5580A UBI、Gemtek XR1710G 等）、AN7583 NPU 固件、内核 6.18.67、驱动 backport 重排及各类通用修复。

## 沿用的既有特性

- 64K FOE 表（`963` + `984` 预留 `0x84a00000` 起 `0x640000`，支持 `force_16k=1` 开机回退）；`960`/`982` bind_rate 按表容量推导，`985` prebind，`981`/`987`  attach 诊断与 PSE 队列预留。
- 桥接数据面：`964` `br_fdb_find_port_rcu()`、`995`/`997` L2 自学习、`994` PPPoE 会话帧 IB1、`998`/`999b` 出口 VLAN 只朝 PON 补标签、`999c` 桥接表项 TTL 默认不减。
- 并发与 FullCone：`980` conntrack 桶下限 32768；sysctl `nf_conntrack_max=65536`、UDP 超时 180s、TCP established 7440、`netdev_max_backlog=8192`；FullCone 排空批处理（`gc_burst=0` 可退回逐条排空）。
- 不恢复 `980-revert-fraglist-gro-by-default.patch`，不禁用 fraglist GRO（实测与 GDM1 门限丢包无关，保住吞吐）。
- 删除全部历史 AI 开机脚本（`/etc/init.d/offload-tune` 与 `/etc/rc.d/S95offload-tune`），反向硬闸门拦截；由系统 `/etc/init.d/sysctl` 加载 `99-offload.conf` 与 `nf_conntrack.conf`。
- 构建期修复 LuCI `WireGuard_NET` 接口名重复显示；Aurora 主题分行 CSS。
- 供应链闸门：补丁 SHA 按 LF 归一校验、产物级双向代码行校验、`sha256sums` 覆盖两颗 SoC 全部资产且逐条 `sha256sum -c` 通过。

## 刷机后验证

1. `dmesg | grep -i "ppe foe reserved"` —— 应有 `phys=0x84a00000`
2. `cat /sys/kernel/debug/ppe/config` —— 64K 生效时 shift=6，回退为 4
3. `cat /sys/kernel/debug/ppe/entries` —— 桥接流有 `BND L2B` 表项，出口为真实 LAN 口
4. `sysctl net.netfilter.nf_conntrack_max net.core.netdev_max_backlog` —— 65536 / 8192
5. `ls -l /etc/init.d/offload-tune /etc/rc.d/S95offload-tune` —— 两者必须都不存在
6. 桥接透传 + 主路由拨号环境下跑上传测速，应稳定无明显震荡

## 已知事项与后续风险

- CI 每 6 小时检查上游 HEAD；`UPSTREAM_DISABLE` 按文件名硬编码，若上游后续重命名这批补丁或新增数据面改动，需重新核对。建议保留 #384 固件备份。
- LuCI 没有 PPE 卸载状态面板，真实命中需看 debugfs；`packets=0` 是本机 NPU 统计不可用所致，不能当作「零命中」。
