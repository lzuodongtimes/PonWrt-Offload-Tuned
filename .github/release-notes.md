基线：项目 1 的 v24 固件（含 947-951 桥接 / nft 卸载补丁、952-954 桥接 VLAN、WireGuard ct zone 修复）。本仓在其之上做六项调整。

## 内核卸载

- **960 bind_rate**：驱动默认值由 0x1e 改为 0x2，开机由 `/etc/init.d/offload-tune` 再写一次 `/sys/kernel/debug/ppe/bind_rate`。
- **961 / 963 FOE 表扩容**：7581 = SRAM 16K（8K × 2 个 PPE）+ DRAM 32K = **48K 条 / 3.84MB**；7583 = SRAM 8K + DRAM 64K = **72K 条 / 5.76MB**。表走 CMA，CMA 一并开到 16MB。
- **962 + 964 下行 WAN→LAN 桥接卸载**：964 在 net/bridge 新增纯 RCU 的 `br_fdb_find_port_rcu()`（返回带引用，调用方 `dev_put`）；962 在 `airoha_ppe_flow_offload_replace()` 入表前按目的 MAC/VLAN 查桥 FDB，把 `br-lan` 换成真实 GDM 出端口再交给 `prepare()`，查不到回 `-EOPNOTSUPP` 走软件转发，不会断网。

## nftables fullcone

复用 ponwrt 自带的 `fullconenat-nft` 包（上游 commit 07d93b62），只投一个 dying-tuple 128 条批处理的 020 补丁（排在自带 010 之后）。fw4 侧 ponwrt 本就支持 fullcone（`/etc/config/firewall` 的 `defaults.fullcone`），模块在时就取代 masq。

开关用固件自带的那一个：**网络 → 防火墙 → 区域设置 → 启用 FullCone NAT**（也有 NAT6 的独立勾选）。本仓不再另装 LuCI 应用，避免两个入口写同一个配置项。

## 参数持久化

`/etc/sysctl.d/99-offload.conf`：`nf_conntrack_max=65536`、`netdev_max_backlog=8192`、UDP 老化 180s、`hashsize=16384`（`/etc/modprobe.d/nf_conntrack.conf`）、TCP established 保持 7440s。`/etc/rc.d/S95offload-tune` 开机写 bind_rate 并 `sysctl -p`。

## 刷机

只升 sysupgrade，别整包擦写；刷前把上一版 itb 留好回滚。刷完先看 `sysctl net.netfilter.nf_conntrack_max`、`cat /sys/kernel/debug/ppe/bind_rate`、`nft list ruleset | grep -c fullcone` 三项。
