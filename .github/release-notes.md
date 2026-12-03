基线：v24（947-951 桥接诊断 + 952-954 桥接 VLAN）。本版只保留 5 条自建补丁，全部指向“开箱即用卸载”。

## 与 v89 的差别（v89 已废弃）

v89 挂了 11 条实验补丁（962/964 改 bridge 核心走自制 br_fdb_find_port_rcu、969-977 L2 键打包……），实机 npu_attached=0、ppe/entries 空。本版全撤：v24 实机已经证明“开关对了就能卸载”，不需要动 bridge 核心。

## 本版实际改动

1. **963 FOE 表 64K**：an7581 / an7583 统一 `PPE_DRAM_NUM_ENTRIES = 64 * 1024`（shift=6，寄存器 3 位字段范围内）。80B 条目 → DRAM 表 5MB + SRAM 表 1.25MB，约 6.25MB CMA。
2. **964 回落保护**：64K 表要 6.25MB 连续 CMA；分配不到自动退回 16K，dmesg 打一行 `airoha: 64K PPE table alloc failed`，保证 npu_attached 不会变 0。
3. **960 bind_rate 联动**：表真到 64K 才把 L2B/L3 bind 阈值降到 2，否则保持 30；同一 hunk 内把 `bridge_tag_ingress` 置 0（开源默认 1，与 release 口径相反，是“开关看着关了”的元凶之一）。
4. **966 `nft_bridge_offload` 默认 1**：刷机、清配置、重启都不再退回 0。
5. **980 conntrack 桶数 32768**：6.18.60 内核按 428MB 内存自动只算出 ~3.4K 桶，65536 条上限下平均每桶 19 条；补丁把下限抬到 32768（每桶 2 条）。

## 并发与 fullcone

sysctl：`nf_conntrack_max=65536`、`nf_conntrack_udp_timeout=180`、`netdev_max_backlog=8192`、TCP established 7440。
fullcone：ponwrt 自带 fullconenat-nft + dying-tuple 128 条批处理补丁；开关仍在 网络→防火墙→区域设置→启用 FullCone NAT。
桥接 conntrack：撤掉 v24 那条无条件 `ct zone 23`（v42 lan 全超时的根因），`nft list ruleset | grep -c "ct zone"` 应为 0。

## 刷机后按顺序验证

1. `cat /sys/kernel/debug/ppe/config` —— 64K 生效时 shift 字段为 6，回退时为 4
2. `wc -l /sys/kernel/debug/ppe/entries` —— 有 L2B 条目；`cat /sys/module/airoha_eth/parameters/nft_bridge_offload` 应为 1
3. `dmesg | grep -i "airoha:"` —— 无 attach 失败、无 `alloc failed`
4. `sysctl net.netfilter.nf_conntrack_buckets` —— 32768；`nf_conntrack_max` —— 65536
5. `cat /sys/kernel/debug/ppe/bind_rate` —— `2 2`（64K 成）或 `30 30`（回退）
6. `nft list ruleset | grep -c "ct zone"` —— 0；开启 FullCone 后 `nft list ruleset | grep -c fullcone` > 0

## 已知未做

- LuCI 没有加 PPE 卸载状态面板，看真实命中仍需 root shell 读 debugfs。
