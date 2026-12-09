基线：v24（947-951 桥接诊断 + 952-954 桥接 VLAN）。本版 32 条自建补丁，主题是"桥接/路由一套固件、稳定前提下把卸载拉满"。

## 本版改动

**表与绑定**
- `963` FOE 表 64K（DRAM shift=6，80B 条目 → DRAM 5MB + SRAM 1.25MB）；64K 是主动扩容，不是原厂口径，原厂复位为 16K。
- `984` 在 7581/7583 两份 dts 都预留 `0x84a00000` 起 `0x640000`（正好等于 SRAM 16K×80 + DRAM 64K×80），用 `devm_ioremap_wc` 映射、解绑自动释放；预留区不够时回落 `dmam_alloc_coherent`，不会越界。
- `963` 同时提供 `force_16k=1`（0444 运行期只读）：64K attach 不了时开机参数退回，不用重刷。
- `960`/`982` bind_rate 按表容量推导（64K 时降到 2/2），`985` 开 prebind。
- `981`/`987` attach 诊断与 PSE 队列预留（PPE2 队列在 probe 阶段就预留，避免突发被共享池拖死）。

**桥接数据面**
- `964` 新增 `br_fdb_find_port_rcu()`（RCU 查找 + `dev_hold`）：数据面在软中断里查 FDB 不再要求 RTNL，也不再拿裸设备指针。
- `995`/`997` L2 自学习（默认开）：hit-unbind 帧按报文 + 网桥 FDB 反推出口，自建 BRIDGE 表项；FDB 查找按报文 vid → 端口 pvid → 桥 pvid → 覆盖值 → 0 依次尝试。
- `994` PPPoE 会话帧补 IB1_PPPOE + 会话号。
- `996` 出口编码可覆盖（默认沿用驱动值）。
- `998`/`999b` 出口 VLAN：只朝 PON 补标签并置 `VLAN_LAYER=1`，朝 lan 这类 access 口不带标签。
- `999c` 桥接表项 TTL 默认不减（`bridge_ttl_dec` 默认 0，贴原厂桥接透明语义；置 1 恢复递减）。

**并发与 fullcone**
- `980` conntrack 桶下限抬到 32768（本机内存按内核公式只算出 ~3.4K 桶，65536 条上限下平均每桶约 2 条才是合理值）。
- sysctl：`nf_conntrack_max=65536`、UDP/udp_stream 超时 180s、TCP established 7440、`netdev_max_backlog=8192`。
- fullcone 排空批处理（128 条/批、20ms 唤醒、gc_burst=8、空闲不空转）；开关仍在 网络 → 防火墙 → 区域设置 → 启用 FullCone NAT；`gc_burst=0` 可退回逐条排空做对照。

## 刷机后按顺序验证

1. `dmesg | grep -i "ppe foe reserved"` —— 应有 `phys=0x84a00000`
2. `cat /sys/kernel/debug/ppe/config` —— 64K 生效时 shift=6，回退为 4
3. `dmesg | grep -i npu_attached` —— 期望 1
4. `cat /sys/kernel/debug/ppe/bind_rate` —— `2 2`（64K）或 `30 30`（回退）
5. `sysctl net.netfilter.nf_conntrack_max net.core.netdev_max_backlog` / `cat /proc/sys/net/netfilter/nf_conntrack_buckets` —— 65536 / 8192 / 32768
6. 桥接：`ppe/entries` 下行条目出口是真实 LAN 口，`nft` 计数器不涨；TTL 见 `bridge_ttl_dec`
7. 路由：本机 PPPoE + NAT，TTL 减 1，万级 FullCone 不掉线

## 已知未做

- LuCI 没有 PPE 卸载状态面板，真实命中要看 debugfs。
- 64K 是否被硬件接受、桥接 TTL 是否被减，都只能真机验；两个方向都留了不用重刷的回退开关。
