# PonWrt Offload Tuned

Nokia XG-040G-MD（Airoha AN7581）自建固件：**开箱可用的 PPE 硬件卸载** + **万级连接下的稳定转发**，产出 an7581 / an7583 两套镜像。

**同一份固件服务两种角色**：新家纯桥接（光猫只做二层，主路由拨号做 NAT）、老家路由模式（同款光猫本机 PPPoE + NAT + FullCone）。差别只由 LuCI 配置决定，不做两套构建。

基线是 v24 配置。其配方原本在 `lzuodongtimes/Actions-PonWrt-AI-Offload-Fix`，**该仓库已删除**（raw 与仓库页均 404），现内置在本仓。

## 构建方式

`.github/workflows/build.yml` 是自包含 meta-runner：解包 `.github/fc/vendor.tar.xz.b64`（v24 配方 + 13 个桥接补丁 676、942–951、952–954）→ 按配方逐步执行 → 第 7 步后叠本仓补丁、改 dts/内核配置、装 rootfs overlay → 产物级校验（注入在 step 13 清理行之前）→ 发布 `offload-tuned-v<run>`。

三个必须记住的坑：

- 配方第 1 步 `sudo rm -rf /tmp/*` 会删掉刚解出的 `/tmp/fcvend`（run #183 死于 `cp: cannot stat`）。解包做成可重入的 `ensure_vend()`，**每步前重铺**，补丁字节启动时读进内存。
- `952/953/954` 是**明文补丁**，文件 sha 就是 manifest 期望值，不能再 base64 解一次（run #184 死于补丁校验）。
- fullcone 投放逻辑集中在 `.github/fc/setup.py`。

推送 `.github/workflows/build.yml`、`.github/patches/**`、`.github/fullcone/**`、`.github/fc/**` 触发构建；并发组 `offload-tuned`，**新提交会取消正在跑的构建**。补丁按本次提交 SHA 拉取并按 manifest 的 `sha256` 逐个校验。

## 固件内容

- **内核补丁 32 条**，清单以 `.github/patches/manifest.json` 为唯一口径，按组：表容量 `963`（64K DRAM 表，`force_16k` 可退回）；绑定阈值 `960`/`982`；表基线 `983`；时序 `985`；attach 诊断 `981`/`987`；桥接归类 `988`/`989`；L2 自学习 `995`/`997`/`999`；出口编码 `994`/`996`/`998`/`999b`；并发 `980`（conntrack 桶 32768）。
- **运行期注入 `984`**：在 `an7581.dtsi` 与 `an7583.dtsi` 都插 `ppe-foe@84a00000` 保留区（6.4MB，no-map、64KB 对齐），补丁与 `.sha256` 按 SHA 拉取并校验；映射用 `devm_ioremap_wc`，设备解绑时自动释放。
- **fullcone 合并补丁**：`.github/fullcone/002-batch-dying-tuples.patch` = 020+030，投放时改名 `020-` 排在 ponwrt 自带 `010-` 之后。020 每轮最多搬 128 条即放开 dying 锁；030 保持上界、积压时连跑最多 `gc_burst`(8) 轮再让出 20 ms。实测 45540 条一次性 dying：7.85 s → 1.11 s（≈40k/s），0 丢包；`gc_burst=0` 可退回原节奏。
- **只入库未投放**：`1000`、`961`、`962`、`964`、`965`、`966`、`969`、`971`–`977`、`990`–`993`。

## 运行期 overlay

- `/etc/sysctl.d/99-offload.conf`：conntrack 65536、UDP 180s、backlog 8192、TCP established 7440
- `/etc/modprobe.d/nf_conntrack.conf`：`hashsize=32768`
- `/etc/init.d/offload-tune`（`START=95`，带 `rc.d/S95` 链接）：挂 debugfs、AN7581 守卫写 GDM1 长帧门限 `devmem 0x1fb50514 32 0x3F00003C`、`sysctl -p`（`bind_rate` 由 `982` 按表容量在开机推导，debugfs 写入已改为 no-op，不再写死 `2 2`）

## 构建期校验

源码级：32 条清单补丁 sha 校验（另加 984 明文补丁独立 sha256 校验）、落盘目录、`config-6.18` 必须含 `CONFIG_CMA=y`/`CONFIG_DMA_CMA=y`/`CONFIG_CMA_SIZE_MBYTES=16`/`CONFIG_CMA_ALIGNMENT=8`/`CONFIG_BRIDGE=y`（出现 `=m` 直接失败）、fullcone 包名与 commit 断言。

产物级：内核 `.config`；`nft_fullcone.ko` 与 `kmod-nft-fullcone*`；每个 `target-dir-*` 四个 overlay 文件齐全；dts 有 `ppe-foe@84a00000`；每目标至少 1 个 `*sysupgrade*`。注意 `staging_dir/.../root-*` 永远不含 overlay。

## 运行期模块参数

```sh
ls /sys/module/airoha_ppe/parameters/   # bridge_selflearn bridge_fdb_vid bridge_egress_vlan ...
ls /sys/module/airoha_eth/parameters/   # nft_bridge_offload bridge_pppoe_sid force_16k
```

`force_16k`（默认 0）置 1 退回 16K 表，**运行期只读（0444）**：只能开机通过 `/etc/modules.d` 或 cmdline 设定后重启，运行期不可写，以免 hash mask 与已分配的表容量不一致导致越界。其余：`bridge_selflearn`（默认 1，见 999t）、`bridge_fdb_vid`、`bridge_egress_vlan`、`bridge_pse_port`/`bridge_port_ag`/`bridge_nbq`、`bridge_pppoe_sid`、`airoha_ppe_prebind`（985）、`l2_dbg_left`（986，只读）。

## fullcone 开关在哪

防火墙 → 区域设置/常规设置 → **启用 FullCone NAT**（`firewall.@defaults[0].fullcone` + `fw4 reload`）。首次启动默认开；sysupgrade 保留旧配置时为 0。`fullcone6` 保持 0。本仓不装 LuCI 应用、无开关脚本。

## 实机自查

```sh
cat /sys/kernel/debug/ppe/config      # 64K 生效 shift=6；回落 16K 为 4
cat /sys/kernel/debug/ppe/bind_rate   # 2 2 正常 / 30 30 说明回落
wc -l /sys/kernel/debug/ppe/entries   # L2B 条目数
cat /proc/sys/net/netfilter/nf_conntrack_max        # 65536
cat /proc/sys/net/netfilter/nf_conntrack_buckets    # 32768
cat /proc/sys/net/core/netdev_max_backlog           # 8192
devmem 0x1fb50514 32                  # 0x3F00003C
dmesg | grep -i airoha                # reserved region / npu_attached / 无 alloc failed
```

下行是否真卸载看 `ppe/entries`：下行条目出端口应是真实 LAN 口，且 `nft` 计数器不再增长。

## 已知边界

1. **64K 是扩容选择，不是原厂默认**：原厂容量由 `TB_CFG` bit[2:0] 决定（`1024 << n`），复位对应 16K，且原厂内核不写该寄存器。对外不要写“对齐原厂规格”。
2. 表内存优先走 dts 预留区（no-map、64KB 对齐、使用前清零），拿不到才回退 `dmam_alloc_coherent`（页对齐）；`983` 只 warn。
3. `bridge_selflearn` 出厂开（`999t` 固化初值为 1，不依赖 overlay 脚本）：运行期可 `echo 0` 关。
4. FullCone 排空上限由重排节奏决定，与 CPU 无关：`gc_burst=8` 约 40k/s，超了只积压，不丢包。
5. TTL 由硬件统一处理（每条表项都置 `BIND_TTL`）：路由模式必须减 1、桥接必须原样不动，两种模式各需实测。

## 仍需真机确认

64K 能否 attach（v95 曾 `npu_attached=0`）与 2–3 万连接下的表现；桥接下行是否真进 PPE；路由模式 + NAT + FullCone 端到端，含 TTL。
