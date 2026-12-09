基线：v24（947-951 桥接诊断 + 952-954 桥接 VLAN）。本版 32 条自建补丁，主题是"桥接/路由一套固件、稳定前提下把卸载拉满"。

## 系统性复核修复（2026-12-10）

**构建：跟随作者源码，不钉版**
- 新增 `schedule: 0 */6 * * *`：每 6 小时检查 `pbs05/ponwrt` 与 `luci-theme-aurora` 的 HEAD。
- 新增 `check-upstream` job：两个 SHA 合成 `build_fingerprint`，与上一次 release 正文里的指纹比对；仅定时触发且上游未变才跳过编译，手动触发 / push 总是编译。
- release 正文写入 `build_fingerprint` / `upstream_sha` / `aurora_sha` / `source_commit` / `built_at`，每次构建用的上游版本可追溯。
- 触发路径补 `.github/gate/**` 与 `.github/release-notes.md`。
- `check-upstream` 取 SHA 增加 40 位十六进制校验与 3 次重试，取不到直接失败，避免网络抖动写出空指纹污染后续跳过判断。

**WireGuard 接口名显示**
- 根因：LuCI `interfaces.js:13` 的 `iface_description()` 在接口没设 `description` 时，回退把 `${proto}_${ifname}` 段（WireGuard 即 peer）的 description 拼起来当接口描述；`interfaces.js:125` 把接口名与描述无分隔并排；Aurora `main.css` 缺 bootstrap 的 `.ifacebox-descr{display:block}`。三者叠加显示成 `WireGuard_NETWireGuard_NET`。
- 修复：构建期禁用 peer 描述回退（只认接口自身 description），并给 Aurora 注入分行 CSS。配置、内核接口、防火墙 zone 均不改动。
- 全面复核又抓到一处"以为修了其实没修"：旧版替换正则只匹配压缩成一行的 JS，而 LuCI feeds 源码是格式化多行，官方源码实测匹配数为 0，会静默降级成"只靠 CSS 分行"，peer 描述仍显示。已改为按函数头定位 + 花括号配平整段替换（源码/压缩两种排版都兼容），并在产物级硬闸门里校验 `labels.join` 必须从编译树消失；任一步失败直接构建失败，不再静默放行。

**删除全部历史 AI 开机脚本（硬约束）**
- 移除 `/etc/init.d/offload-tune` 与 `/etc/rc.d/S95offload-tune` 的生成、chmod、symlink 与"必须存在"校验；改为**反向硬闸门**：产物里出现这两个名字（含悬空链接）直接 `::error::` 构建失败。
- 功能由系统自带机制承接：`/etc/init.d/sysctl`(START=11) 自动遍历 `/etc/sysctl.d/*.conf` 与 `/etc/sysctl.conf`；`nf_conntrack` 由 `nft_fullcone` 等 10 个模块依赖自动加载；debugfs 系统已挂载。只保留 `99-offload.conf` 与 `nf_conntrack.conf` 两个配置文件。
- 构建期不再写 `0x1fb50514`、不再 `ethtool -K ... rx-gro-list off`，运行期不再依赖 `devmem` / `ethtool` 是否安装。
- 已在当前设备删除 `/etc/init.d/offload-tune` 与 `/etc/rc.d/S95offload-tune`；系统自带 `/etc/rc.d/S11sysctl` 仍在，实测 `nf_conntrack_max=65536` / `buckets=32768` / UDP 超时 180 依旧生效。

**内核层：L2 GC 忙循环（系统修改，不碰脚本）**
- `999zz7` 表满路径原来对每个新流都 `mod_delayed_work(..., 0)` 叫醒 GC；表项全活跃时 GC 清不掉任何东西，workqueue 连续空转，每次都 `spin_lock_bh(&ppe_lock)` 全表遍历 4096 项，软中断数据面被长期阻塞，正是"跑久了掉速"的形态。
- 改为仅在 GC 未排队时叫醒一次，周期性 60s GC 兜底，失败安全仍走 CPU 转发。补丁明文 / `.b64` / `manifest.json` SHA 与全部 hunk 行号重算，指纹不变。

**构建供应链闸门补齐**
- 984 的 "sha 对不上" 真因是 `core.autocrlf=true`：工作区把明文补丁还原成 CRLF（2464 B，`d2b4e108…`），而 git blob / CI checkout / 云端 raw 都是 LF（2395 B，`7e186a42…`）。仓库原值 `7e186a42…` 本来就是对的，曾一度被按工作区字节误改，导致 `Patch Verify` 与 `add_ppe_patch()` 双双失败；已恢复。
- `verify.yml` 过去只校验 manifest 里 32 条 `.b64`，**明文投放的 984 补丁及其 sha 无人校验**；新增同源 sha（按 LF 归一，消除 Windows/云端口径差）+ 尾部换行 + hunk 计数校验，把这类错误提前到 push 阶段拦下。
- release 的 `sha256sums` 曾只覆盖单颗 SoC：两个 matrix job 都产出同名文件，`download-artifact(merge-multiple)` 互相覆盖，v302 实测只剩 an7581 的 35 行，8 个 an7583 资产没有校验和，且清单还列着未发布的 `*.buildinfo` 幽灵条目。现改为各 SoC 原始清单留作 artifact 溯源（`.origin`，不发布），release job 按实际上传资产重新生成唯一权威清单，并加硬闸门：两颗 SoC 的 sysupgrade 都有条目、逐条 `sha256sum -c` 通过、条目数与资产数严格一致。
- `999zz7` 的指纹只是一句中文注释，不足以证明"表满只叫醒一次 GC"的保护还在；产物级 `CHK` 增补按代码行的双向校验（guard 必须在、无条件 `mod_delayed_work(...,0)` 必须不在）。

**980 / fraglist GRO 取舍（独立复核，不采信历史注释）**
- 用户实测：当初因软桥接测速掉速才删 `980-revert-fraglist-gro-by-default.patch`，删除后网速正常；配方注释里的 `1150 -> 900 Mbps` 是关闭 GRO 后的跌幅。结论：**不恢复 980、不禁用 fraglist GRO**，保住吞吐。
- 同机 A/B 170 秒，累计 `br-lan rx_dropped`：门限 1700 时 1988→2030（≈0.70/s）；门限 16128 时 2039→2090（≈0.68/s）；恢复 1700 后 2103→2122（≈0.63/s）。三段速率一致，且 `pon0` / `lan1` / `eth0` 的 `rx_dropped` 全程为 0。
- 故"GRO 大帧被 GDM1 1700 门限丢弃"在本机不成立，历史 AI 把它当长时掉速根因属过度归因，相关修复全部撤回。`br-lan` 那 0.7/s 是软件桥计数，不是 GDM 硬件门限丢包。

**已确证非故障 / 待验证**
- WireGuard_NET 可正常收包并完成握手（主动注入 + conntrack ASSURED 双向证实），此前"零入站包"是采样窗口问题。
- 16 点/15 分钟趋势采样：MemFree、Slab、SUnreclaim、conntrack、FOE 表项全部平稳波动，无单调泄漏，排除资源泄漏型掉速；组播 239.x 的表项为 UNB 且不增长，维持原厂组播行为，不自建硬件卸载。注意 `packets=0` 是 NPU 统计不可用所致（见下），不能据此判"零命中"。
- 两颗 SoC 的 `ppe-foe@84a00000` 保留区与 `npu_binary` / `qdma0_buf` 无重叠。
- `bind=0` 的独立判读（按 `949/951` 代码与主线驱动源码，不按补丁注释）：`bind` 只在 CPU 侧 `airoha_ppe_foe_insert_entry()` 遇到"表项已处于 `AIROHA_FOE_STATE_BIND`"时递增；表项绑定后由硬件直接转发、不再上送 CPU，所以 0 是**正常值**，不是"桥接硬件卸载未生效"的证据（此前把它判成未生效属过度归因，已更正）。
- 直接证据来自 `/sys/kernel/debug/ppe/entries`：存在 4 条 `BND L2B` 表项，源/目的 MAC 为主路由 WAN 与局端、`etype=8864`(PPPoE)、`vlan=3130`，即 nft bridge flowtable 已把 PPPoE 桥接流写入 PPE 并完成绑定。
- `packets=0` 不能当作"零命中"：主线 `airoha_ppe_foe_entry_get_stats()` 只在 `npu` 指针存在时回写统计，本机没有可用 NPU 统计，所有表项都显示 0。
- 仍待刷机后验证：L2B 自学习链（`l2tab` / `selflearn_ok`）低频、实际吞吐收益，以及 64K 表与 FullCone 在长时运行下的表现；不宣称已全部闭环。

## 刷机后新增验证

8. `ls -l /etc/init.d/offload-tune /etc/rc.d/S95offload-tune` —— 两者必须都不存在
9. `sysctl net.netfilter.nf_conntrack_max net.core.netdev_max_backlog` —— 删掉开机脚本后仍为 65536 / 8192（证明由系统 sysctl 服务加载，不是脚本设的）
10. LuCI 网络→接口：`WireGuardVPN` / `WireGuard_NET` 名称不再重复
11. release 正文含 `build_fingerprint`；上游未更新时，下一个 6 小时检查应跳过编译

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
