# PonWrt Offload Tuned

Nokia XG-040G-MD/MF 光猫（Airoha **AN7581** / **AN7583**）的自建固件。它在上游 [`pbs05/ponwrt`](https://github.com/pbs05/ponwrt) 之上叠加一层**构建编排 + 内核补丁**，产出两套可刷的 `sysupgrade` 镜像。

这套固件的目标只有一个：**在不牺牲稳定性的前提下，把 Airoha PPE 的硬件卸载能力用满**。

## 三条必须保留的优化

无论怎么改版，以下三条是本项目存在的理由，不会移除：

1. **桥接硬件卸载** —— LAN 侧二层转发交由 PPE L2B 表硬件命中，报文不上 CPU。
2. **64K PPE FOE 表** —— DRAM 表从原厂复位默认的 16K 扩到 64K（`963`）；`force_16k=1` 可退回 16K。
3. **FullCone NAT** —— 路由模式需要；基于上游 firewall4 自带的 fullcone 支持，`002` 补丁只优化 dying-tuple 的回收节奏。

**组播不自建硬件卸载，一律按原厂**：原厂走软件 `igmpproxy` + 内核 snooping（`kigmp.ko` / `mtk_xpon_multicast.ko`）。本仓已把历史上尝试过的组播卸载补丁和运行期 `30-pon-mcast` 脚本全部删除，并逐文件复核过原厂 rootfs（7581 1963 / 7583 1935 个文件，四个组播卸载关键字 0 命中）。

## 一套固件，两种部署模式

差别只在 LuCI 配置，不做两套构建：

- **桥接模式**：光猫 `lan1` 桥接上级路由 WAN，PPPoE 在上级路由拨号；`lan2` 回程用于访问光猫 LuCI。此时桥接硬件卸载生效，FullCone 闲置。
- **路由模式**：光猫本机 PPPoE + NAT + FullCone（`firewall.@defaults[0].fullcone=1`）。

## 当前状态（2026-12-23）

- **最新稳定 release：`offload-tuned-v384`**（`PonWrt Offload Tuned #384 · Linux 6.18.67 · 2026-12-23`，49 个资产，an7581 / an7583 两套 `sysupgrade` 与 `recovery` 齐全，`sha256sums` 逐条校验通过）；release 标题与正文自动展示精确内核版本与构建日期。
- **AN7581 桥接透传上行震荡已修复并实测闭环**：#322（内核 6.18.60）上传稳定；#376/#379 之后上游前进 1303 提交、内核升至 6.18.67、airoha 补丁 173 → 218（新增 74 / 删 29 / 改 5），其中一整批新增数据面补丁改动了 QDMA0/1 SRAM 动态拥塞阈值（250µs 重算 + WRED/DEI 丢弃）、WED、intra-BSS 直通、991 CPU 直写 PPE、TX busy 重试 / IRQ marker、PON 分类器延迟回收，并新增两个开机脚本覆盖中断亲和与 socket 缓冲，导致桥接透传上行（LAN → PPE L2B → QDMA1 WAN TX → PON）速率震荡。按「跟随上游 + 关掉可疑补丁」策略，`UPSTREAM_DISABLE` 撤掉 28 条数据面补丁与 2 个 init.d 脚本，移除 WED 配置，撤掉 `airoha-en7581-mt7916-npu-firmware` 与 pbs05/mt76 的 NPU fork（回到通用 `openwrt/mt76`）；刷 #384 后上传恢复 #322 式稳定直线。
- **NPU 状态**：AN7581 主 SoC 的 NPU/PPE 硬件加速**照常启用**（`CONFIG_NET_AIROHA_NPU=y` + `airoha-en7581-npu-firmware`），991 整条撤掉后回到 `airoha_ppe_npu_get()` 固件初始化路径；关闭的仅是 v379 新增的 MT7916 Wi-Fi 侧 NPU 固件包与 WED 无线卸载链路（v322 本来就没有）。AN7583 共用数据面同样回到 v322 行为，其 `airoha-an7583-clanker-npu-firmware` 未动。
- **保留的上游更新**：新机型支持（HG5385F CT/USB-SFP、HG5380A/HG5580A UBI、Gemtek XR1710G 等）、AN7583 NPU 固件、内核 6.18.67、驱动 backport 重排及通用修复。历史稳定基线（v307/v317，内核 6.18.60，路由模式 64K 表 + FullCone、12 并发 `store_err=0`、6 轮测速 1.26–1.28 Gbps）仍可作为路由模式参考。

## #322 稳定基线做了哪些优化（#384 的数据面参照）

#322 是上传稳定的参照版本（内核 6.18.60，上游 `f6977f29…`）。以下优化在 #384 中**全部保留**，#384 只是把 #322 之后上游新增的 28 条数据面补丁等改动撤掉，使数据面回到这份基线上。

### 表容量与绑定

- `963` FOE DRAM 表 16K → 64K（`shift=6`，80B 条目 → DRAM 5MB + SRAM 1.25MB）；64K 是主动扩容而非原厂默认，原厂复位为 16K。`force_16k=1`（0444 运行期只读）可在 64K attach 不了时开机回退，不必重刷。
- `984` 在 7581/7583 两份 dts 都预留 `0x84a00000` 起 `0x640000`（正好等于 SRAM 16K×80 + DRAM 64K×80），用 `devm_ioremap_wc` 映射、解绑自动释放；预留区不足时回落 CMA，不会越界。
- `960`/`982` bind_rate 按表容量在开机推导（64K 时降到 2/2），不写死；`985` 开 prebind；`981`/`987` attach 诊断与 PSE 队列预留（PPE2 队列在 probe 阶段预留，避免突发被共享池拖死）。

### 桥接数据面

- `964` 新增 `br_fdb_find_port_rcu()`（RCU 查找 + `dev_hold`）：软中断里查 FDB 不再要求 RTNL，也不再拿裸设备指针。
- `995`/`997` L2 自学习（默认开）：hit-unbind 帧按报文 + 网桥 FDB 反推出口，自建 BRIDGE 表项；FDB 查找按报文 vid → 端口 pvid → 桥 pvid → 覆盖值 → 0 依次尝试。
- `994` PPPoE 会话帧补 `IB1_PPPOE` + 会话号；`996` 出口编码可覆盖（默认沿用驱动值）。
- `998`/`999b` 出口 VLAN：只朝 PON 补标签并置 `VLAN_LAYER=1`，朝 lan 这类 access 口不带标签。
- `999c` 桥接表项 TTL 默认不减（`bridge_ttl_dec` 默认 0，贴原厂桥接透明语义；置 1 恢复递减）。

### 并发、FullCone 与内核稳定性

- `980` conntrack 桶下限抬到 32768（本机内存按内核公式只算出约 3.4K 桶，65536 条上限下平均每桶约 2 条才合理）；sysctl `nf_conntrack_max=65536`、UDP/udp_stream 超时 180s、TCP established 7440、`netdev_max_backlog=8192`。
- FullCone 排空批处理（128 条/批、20ms 唤醒、`gc_burst=8`、空闲不空转），不改变连接语义；`gc_burst=0` 可退回逐条排空做对照。
- `999zz7` 修复表满路径的 L2 GC 忙循环：原来对每个新流都 `mod_delayed_work(..., 0)` 叫醒 GC，表项全活跃时 GC 清不掉任何东西，workqueue 连续空转并每次持 `ppe_lock` 全表遍历 4096 项阻塞软中断，正是「跑久了掉速」的形态；改为仅在 GC 未排队时叫醒一次，周期性 60s GC 兜底，失败安全仍走 CPU 转发。
- **不恢复 `980-revert-fraglist-gro-by-default.patch`、不禁用 fraglist GRO**：同机 A/B 170 秒，门限 1700 / 16128 下 `br-lan rx_dropped` 速率一致（约 0.63–0.70/s），`pon0` / `lan1` / `eth0` 全程为 0；「GRO 大帧被 GDM1 1700 门限丢弃」在本机不成立，历史归因属过度归因，撤回相关修复以保住吞吐。

### 系统性复核修复

- **跟随作者源码、不钉版**：6 小时检查 + `build_fingerprint` 指纹比对，仅定时触发且上游未变才跳过编译；release 正文写入 `build_fingerprint` / `upstream_sha` / `aurora_sha` / `pon_userspace_sha` / `pon_drivers_sha` / `source_commit` / `built_at`，可追溯。
- **WireGuard 接口名显示**：禁用 LuCI peer 描述回退（只认接口自身 description）+ Aurora 注入分行 CSS，产物级闸门校验 `labels.join` 必须从编译树消失，避免静默降级。
- **删除全部历史 AI 开机脚本**：`/etc/init.d/offload-tune` 与 `/etc/rc.d/S95offload-tune` 改为反向硬闸门（出现即构建失败）；由系统 `/etc/init.d/sysctl` 与模块依赖承接，构建期不再写 `0x1fb50514`、不再 `ethtool -K ... rx-gro-list off`。
- **供应链闸门**：`984` 明文补丁按 LF 归一校验（消除 `core.autocrlf=true` 的 CRLF/LF 口径差）、hunk 计数校验；`sha256sums` 由 release job 按实际上传资产重算，覆盖两颗 SoC 全部资产并逐条 `sha256sum -c` 通过；`999zz7` 补按代码行的双向指纹。

### 判读更正与实测基线

- `bind=0` 是正常值：`bind` 只在 CPU 侧遇到已处于 `AIROHA_FOE_STATE_BIND` 的表项时递增，表项绑定后由硬件直接转发不再上送 CPU，不能当作「桥接卸载未生效」。直接证据是 `/sys/kernel/debug/ppe/entries` 中存在 `BND L2B` 表项，出口为真实 LAN 口、`etype=8864`（PPPoE）、`vlan=3130`。
- `packets=0` 不能当作「零命中」：本机没有可用 NPU 统计回写，所有表项均显示 0。
- 16 点 / 15 分钟趋势采样：MemFree、Slab、SUnreclaim、conntrack、FOE 表项平稳波动，无单调泄漏型掉速；组播表项为 UNB 且不增长，维持原厂软件 snooping。
- 路由模式实测：12 并发压测 `store_ok` 128→162、`store_err=0`，零丢包、零内核异常、温度峰值 42.8°C；v304 连续稳定运行 18 小时以上无 panic / oops / OOM / 热降频，6 轮真实测速 **1.26–1.28 Gbps**。

## 构建方式

`.github/workflows/build.yml` 是自包含的 meta-runner：解包内置的 `.github/fc/vendor.tar.xz.b64`（配方 + 桥接补丁 676、942–954）→ 按配方逐步执行 → 叠加本仓补丁、改 dts / 内核配置、装 rootfs overlay → 产物级校验 → 发布 `offload-tuned-v<run>`。

- **跟随作者、不钉版**：`schedule` 每 6 小时（`23 */6 * * *`，避开整点）检查 `pbs05/ponwrt`、`pbs05/openwrt-pon-userspace`、`pbs05/openwrt-pon-drivers` 三个作者仓库与 Aurora 主题的 HEAD；任一变化即合成新的 `build_fingerprint`，与上次固件 release 比对，**四个 HEAD 都没变才跳过编译**；同时把 `ponwrt` 源码（含 `.git`）镜像到独立 release `upstream-source-mirror`。手动触发和 push 总是编译。
- **上游删库保护**：若 `pbs05/ponwrt` 或 Aurora 不可达，自动改用 `upstream-source-mirror` 里最后一份源码快照，不会丢最后版本；若该快照对应的固件已经发布，则只保留现状、不重复编译。镜像 release 不是固件 release，不参与指纹比对，每种源码只留最近 2 份快照。
- **packages feed 自动钉/解钉**：第三方 `immortalwrt/packages` 于 12-23 合并官方源后删除整条 Rust 工具链，但作者的 `airoha-pon-daemons` / `airoha-ponctl` 仍 include `feeds/packages/lang/rust/rust-package.mk`。`prepare-source` 每次检查作者 `openwrt-pon-userspace` 仓：仍有该引用就把 `packages` 钉到 #384 当批 master HEAD `1b1c520da8b5…`（12-15，含 `rust-package.mk` 且 ImmortalWrt 特色包完整，fail-closed，异常时也保持钉版）；一旦作者适配新版 Rust 去掉引用，**自动解钉、跟随 `packages` 最新**，并在 release 正文记录 `packages_feed` 状态。作者适配提交本身由四段指纹自动触发编译，全程无需人工改配置。
- **并发隔离**：定时检查与 push 构建分属两条队列，避免延迟投递的 schedule run 腰斩正在跑的长时全量构建（#317 约 2h33m）。
- **上游数据面禁用闸门**：`UPSTREAM_DISABLE` 按文件名列出 #322 之后新增的 28 条可疑 AN7581 数据面补丁；必须在 BR/KP 全部投放之后执行 `disable_upstream_dataplane()`，避免本仓同名补丁被回灌。同时撤掉两个上游 init.d 脚本、WED 配置、`airoha-en7581-mt7916-npu-firmware` 与 mt76 fork。若上游后续重命名补丁或新增数据面改动，需重新核对这份清单。
- **供应链校验**：manifest 的 37 条 b64 补丁按 sha256 逐个校验（其中 5 条与上游同名、已随数据面回退禁用，实际生效 32 条）；明文 `984` 补丁独立校验（LF 归一口径）；指纹闸门要求每条生效补丁都有唯一且确实落地的代码行指纹。
- **产物级闸门**：内核配置（`CONFIG_BRIDGE=y`、CMA 片段齐全）、fullcone 模块与包、`nft` bridge 注入、dts 的 `ppe-foe@84a00000`、两套 sysupgrade 齐全，以及删除开机脚本的**反向闸门**。
- **release 展示**：`prepare-source` 从源码快照解析精确内核版本（如 `6.18.67`），发布时自动写入标题 `PonWrt Offload Tuned #<run> · Linux <kernel> · <UTC 日期>` 与正文首部 `kernel_version` / `release_date`；正文介绍取自 `.github/release-notes.md`。

三个 workflow 各司其职：`build.yml`（构建发布）、`verify.yml`（补丁不变量校验）、`path-guard.yml`（禁止写死模块参数路径）。`push` 仅监听 build/patch/fc/gate/release-notes 相关路径，**推送 README 不触发任何构建**。

## 补丁构成（manifest 37 条 / 实际生效 32 条）

`manifest.json` 是唯一口径。其中 5 条与上游同名的数据面补丁（`951-02`、`991`、`998-04`、`998-10`、`999-03`）已在 `UPSTREAM_DISABLE` 中禁用，实际落地并做指纹校验的是 32 条；`999z2` / `999zz2` 已适配撤掉 intra-BSS / fin_relearn 后的基线。

| 分组 | 补丁 | 作用 |
|---|---|---|
| 表容量 | `963` | FOE DRAM 表 16K→64K；`force_16k` 运行期只读（0444） |
| 保留区 | `984`（明文） | 7581/7583 的 dts 都插 `ppe-foe@84a00000`（6.4MB，no-map）；`devm_ioremap_wc` 解绑自动释放 |
| 绑定阈值 | `960`/`982` | PPE bind rate 由表容量在开机推导，不写死 |
| 桥接卸载 | `964`/`988`/`989`/`994` | nft bridge flow offload 默认开、仅以太网口归类、FDB RCU、PPPoE session |
| L2 自学习 | `995`–`999zz7`（19 条） | 桥接 L2B 自学习、出口编码、VLAN、TTL 不减、引用计数配平、老化保活与 GC 保护 |
| conntrack | `980` | conntrack 哈希桶 32768 |
| 时序 / 诊断 | `985`/`981`/`983`/`986`/`987` | prebind、attach 诊断、硬件基线、key / PSE 探测 |

fullcone：`.github/fullcone/002-batch-dying-tuples.patch` 只改回收节奏（每轮最多搬 128 条即放开锁；`gc_burst=8` 时积压连跑最多 8 轮再让出 20ms），不改变连接语义。

## 运行期配置（无自写开机脚本）

按硬约束，**不投放任何 AI 开机脚本**；`/etc/init.d/offload-tune` 与 `/etc/rc.d/S95offload-tune` 早已删除，产物里出现即构建失败。上游 #322 之后新增的 `airoha-irq-affinity`（QDMA 中断亲和）与 `ponwrt-net-tune`（socket 缓冲）两个脚本也已一并撤掉，避免改动 #322 稳定基线。相关功能由系统自带机制承接：

- `/etc/sysctl.d/99-offload.conf`：`netdev_max_backlog=8192`、`nf_conntrack_max=65536`、UDP 超时 180s、TCP established 7440s（`START=11` 的 `sysctl` 自动加载）。
- `/etc/modprobe.d/nf_conntrack.conf`：`options nf_conntrack hashsize=32768`。
- debugfs 由系统挂载；`nf_conntrack` 由 nft_fullcone 等模块依赖自动加载。

## FullCone 开关

防火墙 → 区域设置 / 常规设置 → **启用 FullCone NAT**，等价于 `uci set firewall.@defaults[0].fullcone=1 && uci commit firewall && /etc/init.d/firewall reload`。首次刷入默认开；sysupgrade 保留旧配置时需手动打开。`fullcone6` 保持 0。详见 [`docs/fullcone-enable.md`](docs/fullcone-enable.md)。

## 实机自查

```sh
cat /sys/kernel/debug/ppe/config       # 64K 生效 shift=6；回落 16K 为 4
cat /sys/kernel/debug/ppe/bind_rate    # 2 2 正常 / 30 30 说明回落
wc -l /sys/kernel/debug/ppe/entries    # L2B 条目数
cat /proc/sys/net/netfilter/nf_conntrack_max      # 65536
cat /proc/sys/net/netfilter/nf_conntrack_buckets  # 32768
dmesg | grep -i airoha                # reserved region / npu_attached，无 alloc failed
lsmod | grep nft_fullcone             # 路由模式 FullCone 模块
```

下行是否真卸载看 `ppe/entries`：下行条目出端口应是真实 LAN 口，且 `nft` 计数器不再增长。

## 已知边界与未修项

以下不是“没查出来”，而是代码层确认、按收益/风险比主动选择不动（改动需重刷并清零稳定基线）：

- **D1（P1，条件触发）**：上游 `925` 的 `airoha_ppe_remove_egress_flows()` 只清 `flow_table`，漏清 `l2_flows`。PON bearer 变更（O5 recovery / OMCI 重配置 / 重拨号）后 L2 BND 表项可能保留旧 tag 直到老化。18 小时基线内无 PON 重注册，真机未复现；真遇到断流重启光猫即可恢复。
- **D5/D6/D9（P3）**：prebind 指针 TOCTOU（需卸载驱动同时写参数）、`rhashtable_walk` 遇 `-EAGAIN` 只 continue（60s GC 兜底）、`rx_errors` 减法依赖未证实的寄存器包含关系（仅影响统计）。
- **64K 是扩容选择，不是原厂默认**：原厂复位对应 16K，本仓不声称“对齐原厂规格”。表内存优先走 dts 预留区，拿不到才回退 CMA。
- **证据边界**：本地无法 100% 重建云端完整内核树（需 Linux 6.18 + 200+ 上游 backport + 配方链）；关键不变量由云端 CHK 闸门在真实树上验证，产物级另有 18/18 验收。

## 上游与致谢

源码来自 [`pbs05/ponwrt`](https://github.com/pbs05/ponwrt)（ImmortalWrt 派生），主题为 [`eamonxg/luci-theme-aurora`](https://github.com/eamonxg/luci-theme-aurora)。本仓维护补丁、构建编排，并把上游源码快照镜像到 `upstream-source-mirror` release（只作防删库兜底，不替代上游仓库）。原厂固件仅用于只读对照。

---

## 原厂登录、Telnet 与分区备份 / 刷机参考

### 默认超级管理员密码

- 移动版常用：`CMCCAdmin` / `aDm8H%MdA`
- 电信版常用：`telecomadmin` / `nE7jA%5m`

登录 Web 后台（http://192.168.1.1 ），然后访问 http://192.168.1.1/system.cgi?telnet 来开启 Telnet 功能。

### 获取 root 明文密码

在浏览器中打开配置文件页面：http://192.168.1.1/dumpdatamodel.cgi

在页面中搜索 `SuPassword`，找到类似 `v="22u6zmz4ygRP+o1jYHyVow=="` 的字段，引号中的 `22u6zmz4ygRP+o1jYHyVow==` 就是加密后的 root 密码。

**最快：打开在线解密页，粘进去就行**

> https://lzuodongtimes.github.io/PonWrt-Offload-Tuned/

纯浏览器本地计算，不联网上传，手机上也能用。不想联网就把 [`tools/bell-supass/decode.html`](tools/bell-supass/decode.html) 下载下来双击打开，功能完全一样。

本仓已内置整套工具（纯标准库、离线，不需要任何 exe）：

```sh
python3 tools/bell-supass/supass.py -d "22u6zmz4ygRP+o1jYHyVow=="   # 解单条
python3 tools/bell-supass/supass.py -f dumpdatamodel.html           # 整页扫描
python3 tools/bell-supass/paste.py                                  # 只粘密文，回车出明文
```

Codespaces 里直接敲 `supass`（devcontainer 已配别名）。仓库转私有后也可以用 Actions 表单「【工具】解密 SuPassword」。用法与验证记录见 [`tools/bell-supass/`](tools/bell-supass/README.md)。

### U 盘备份原厂分区方法

接入 U 盘（FAT32 / exFAT），确认挂载点 `ls /mnt/`，然后备份核心分区：

```sh
# 备份 Bootloader（mtd0）
dd if=/dev/mtd0 of=/mnt/USB_disc1/bootloader.bin

# 备份 bosa（光模块校准，mtd6）
dd if=/dev/mtd6 of=/mnt/USB_disc1/bosa.bin

# 备份 ri（设备身份，mtd7）
dd if=/dev/mtd7 of=/mnt/USB_disc1/ri.bin

# 备份全量固件（mtd16，包含所有分区）
dd if=/dev/mtd16 of=/mnt/USB_disc1/all.bin
```

退出 U 盘：

```sh
sync
umount /mnt/USB_disc1
```

### TFTP 备份原厂分区方法

```sh
# 备份 bosa（光模块校准，mtd6）
dd if=/dev/mtd6 of=/tmp/bosa.bin
tftp -p -l /tmp/bosa.bin -r bosa.bin 192.168.1.254

# 备份 ri（设备身份，mtd7）
dd if=/dev/mtd7 of=/tmp/ri.bin
tftp -p -l /tmp/ri.bin -r ri.bin 192.168.1.254

# 备份 Bootloader（mtd0）
dd if=/dev/mtd0 of=/tmp/bootloader.bin
tftp -p -l /tmp/bootloader.bin -r bootloader.bin 192.168.1.254

# 备份全量固件（mtd16，包含所有分区）
tftp -p -l /dev/mtd16 -r all.bin -b 1024 192.168.1.254
```

### 免拆机刷机方法

把电脑 TFTP 根目录下的 `an758x-stock2ubi` 上传到光猫的 `/tmp` 目录：

```sh
tftp -g -r an758x-stock2ubi -l /tmp/an758x-stock2ubi 192.168.1.254
```

赋予执行权限并运行：

```sh
chmod +x /tmp/an758x-stock2ubi
/tmp/an758x-stock2ubi
```

网页访问 http://192.168.1.1:3333/

上传 `an7583-nokia-xg-040g-mf-preloader.bin` 跟 `an7583-nokia-xg-040g-mf-bl31-u-boot.fip` 刷入引导。

重启系统，网线不要插 lan1 的 2.5G 网口，访问 http://192.168.0.1 ，点击“重建UBI”，上传并写入各个文件。
