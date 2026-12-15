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

## 当前状态（2026-12-15）

- **最新 release：`offload-tuned-v317`**（2026-12-15 构建，39 个资产，`sha256sums` 38 条与资产一一对应，an7581 / an7583 两套 `sysupgrade` 齐全；`source_mode=upstream`，未走镜像回退）。
- v317 与 v307/v306/v304 的**编译输入相同**（上游 `pbs05/ponwrt` `f6977f29…` + Aurora `1e0488f3…` 指纹未变，内核补丁/manifest/gate 均未改）；两次构建之间只改了 CI 源码镜像/删库兜底与文档。OpenWrt 非可复现构建会让镜像哈希逐次不同（38 个资产中 6 个引导文件哈希相同、32 个镜像不同），但**已在同代码基线上验证过的设备无需重刷**。
- **实测基线（v307，与 v317 同代码）**：内核 6.18.60，路由模式下 64K PPE 表（`shift=6`）、FullCone NAT、三层卸载均确认在位；12 并发压测 `store_ok` 128→162、`store_err=0`，零丢包、零内核异常、温度峰值 42.8°C。此前 v304 连续稳定运行 18 小时以上，无 panic / oops / OOM、无内存泄漏、无热降频；6 轮真实测速 **1.26–1.28 Gbps**。
- 仓库 HEAD 的改动只涉及 CI 编排层（6 小时源码镜像 + 删库兜底、并发分组、cron 非整点、注入闸门加固）；**内核补丁、manifest、gate、fullcone 均未再改动**。

## 构建方式

`.github/workflows/build.yml` 是自包含的 meta-runner：解包内置的 `.github/fc/vendor.tar.xz.b64`（配方 + 桥接补丁 676、942–954）→ 按配方逐步执行 → 叠加本仓补丁、改 dts / 内核配置、装 rootfs overlay → 产物级校验 → 发布 `offload-tuned-v<run>`。

- **跟随上游、不钉版**：`schedule` 每 6 小时（`23 */6 * * *`，避开整点）检查 `pbs05/ponwrt` 与 Aurora 的 HEAD；有更新先把源码（含 `.git`）镜像到独立 release `upstream-source-mirror`，再合成 `build_fingerprint` 与上次固件 release 比对，**源码没变就跳过编译**；手动触发和 push 总是编译。
- **上游删库保护**：若 `pbs05/ponwrt` 或 Aurora 不可达，自动改用 `upstream-source-mirror` 里最后一份源码快照，不会丢最后版本；若该快照对应的固件已经发布，则只保留现状、不重复编译。镜像 release 不是固件 release，不参与指纹比对，每种源码只留最近 2 份快照。
- **并发隔离**：定时检查与 push 构建分属两条队列，避免延迟投递的 schedule run 腰斩正在跑的长时全量构建（#317 约 2h33m）。
- **供应链校验**：32 条 b64 补丁按 manifest 的 sha256 逐个校验；明文 `984` 补丁独立校验（LF 归一口径）；指纹闸门要求每条补丁都有唯一且确实落地的代码行指纹。
- **产物级闸门**：内核配置（`CONFIG_BRIDGE=y`、CMA 片段齐全）、fullcone 模块与包、`nft` bridge 注入、dts 的 `ppe-foe@84a00000`、两套 sysupgrade 齐全，以及删除开机脚本的**反向闸门**。

三个 workflow 各司其职：`build.yml`（构建发布）、`verify.yml`（补丁不变量校验）、`path-guard.yml`（禁止写死模块参数路径）。推送 README 不触发任何构建。

## 补丁构成（32 条，manifest 为唯一口径）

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

按硬约束，**不投放任何 AI 开机脚本**；`/etc/init.d/offload-tune` 与 `/etc/rc.d/S95offload-tune` 早已删除，产物里出现即构建失败。相关功能由系统自带机制承接：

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
