基线：项目 1 的 v24 固件（含 947-951 桥接 / nft 卸载补丁、952-954 桥接 VLAN）。本仓在其之上做六项调整，v43 再撤掉 v24 的桥接 ct zone（v42 lan 侧断网的根因）。

## v43 关键修复：lan 侧完全不通

v24 配方在 firewall4 的 bridge 表里插了一条无条件规则：`iifname {lan1,lan2,lan3,pon0} ct zone set 23`。v42 实测症状是路由器本机能拨号能上网、lan 侧设备全部超时。

原因：lan 侧普通 IPv4 包在 bridge prerouting（priority -300）就被标成 conntrack zone 23 建连、NAT 也在 zone 23 做；回程包从 `pppoe-wan` 进来（不是桥接口）落在 zone 0，conntrack 查不到，当成新连接，wan⇒lan 又没有放行新连接，于是直接丢。v42 另加的 `table inet fw4 { chain ct_zone_wg … }` 同样只标入方向、本身也不对称。

v43 的处理：`.github/fc/setup.py` 新增 `fix_ct_zone()`，在 firewall4 编译前把这两段从 001 补丁模板里删干净，conntrack 回到全局 zone 0（OpenWrt 默认），并断言 srс 里不再有 `ct zone`。代价只是透明桥里的 PPPoE / 双 VLAN 帧不再被 bridge conntrack 解析；本机是 PPPoE 路由模式，走 inet flowtable，不受影响。

## 内核卸载

- **960 bind_rate**：驱动默认值由 0x1e 改为 0x2，开机由 `/etc/init.d/offload-tune` 再写一次 `/sys/kernel/debug/ppe/bind_rate`。
- **961 / 963 FOE 表扩容**：7581 = SRAM 16K（8K × 2 个 PPE）+ DRAM 32K = **48K 条 / 3.84MB**；7583 = SRAM 8K + DRAM 64K = **72K 条 / 5.76MB**。表走 CMA，CMA 一并开到 16MB。
- **962 + 964 下行 WAN→LAN 桥接卸载**：964 在 net/bridge 新增纯 RCU 的 `br_fdb_find_port_rcu()`（返回带引用，调用方 `dev_put`）；962 在 `airoha_ppe_flow_offload_replace()` 入表前按目的 MAC/VLAN 查桥 FDB，把 `br-lan` 换成真实 GDM 出端口再交给 `prepare()`，查不到回 `-EOPNOTSUPP` 走软件转发，不会断网。

## nftables fullcone

复用 ponwrt 自带的 `fullconenat-nft` 包（上游 commit 07d93b62），只投一个 dying-tuple 128 条批处理的 020 补丁（排在自带 010 之后）。fw4 侧 ponwrt 本就支持 fullcone（`/etc/config/firewall` 的 `defaults.fullcone`），模块在时就取代 masq。

开关用固件自带的那一个：**网络 → 防火墙 → 区域设置 → 启用 FullCone NAT**（也有 NAT6 的独立勾选）。本仓不再另装 LuCI 应用，避免两个入口写同一个配置项。

## 参数持久化

`/etc/sysctl.d/99-offload.conf`：`nf_conntrack_max=65536`、`netdev_max_backlog=8192`、UDP 老化 180s、`hashsize=16384`（`/etc/modprobe.d/nf_conntrack.conf`）、TCP established 保持 7440s。`/etc/rc.d/S95offload-tune` 开机写 bind_rate 并 `sysctl -p`。

## 刷机与验收

只升 sysupgrade，别整包擦写；刷前把上一版 itb 留好回滚。刷完按顺序看这四项：

1. `nft list ruleset | grep -c "ct zone"` 必须为 **0**（这是 v43 的核心改动，非 0 说明装的是旧固件）；
2. lan 侧主机 `ping 223.5.5.5` 能通、能开网页；
3. `sysctl net.netfilter.nf_conntrack_max`（应为 65536）、`cat /sys/kernel/debug/ppe/bind_rate`（2 2）；
4. `nft list ruleset | grep -c fullcone`（开启 FullCone 后应大于 0）。
