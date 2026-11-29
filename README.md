# PonWrt Offload Tuned

本仓在 [Actions-PonWrt-AI-Offload-Fix](https://github.com/lzuodongtimes/Actions-PonWrt-AI-Offload-Fix) 的 v24 固件（已含 947-951 桥接/nft 卸载补丁、952-954 桥接 VLAN、WireGuard ct zone 修复）之上，继续补齐 airoha PPE 硬件卸载链路与高并发稳定性短板，产出 an7581 / an7583 可刷固件。

## 构建方式

`.github/workflows/build.yml` 是一个**自包含 meta-runner**：运行时按固定 commit 拉取 v24 配方的 `run` 步骤逐步执行（跳过 checkout 与 upload），再在本仓额外叠补丁与配置。因此 v24 的全部改动都在，新增改动全部是可审计的小补丁。

推送 `.github/workflows/build.yml` 或 `.github/patches/**` 会自动触发构建；并发组 `offload-tuned` 带 `cancel-in-progress`，新推送会直接中止旧一轮。产物发布为 `offload-tuned-v<run_number>`。

## 六项优化对照

| # | 目标 | 本仓做法 | 状态 |
|---|---|---|---|
| 1 | PPE FOE 表扩容 + 大页 CMA | `961`：`PPE_DRAM_NUM_ENTRIES` 16K→32K（7581 共 40K、7583 共 48K）；`CONFIG_DMA_CMA=y` + `CONFIG_CMA_SIZE_MBYTES=16` | 已实现（未到 64K，见下） |
| 2 | 下行桥接硬件卸载（WAN→LAN） | `962`：`br-lan` 类接口按目的 MAC 查桥 FDB（`br_fdb_find_port`）还原真实 GDM 出端口；TTL/Hop 递减本就由 `AIROHA_FOE_IB1_BIND_TTL` 无条件置位，无需额外改动 | 已实现 |
| 3 | `ppe_bind_rate` 默认 2、UDP 老化 180s | `960`：两处 `FIELD_PREP(PPE_BIND_RATE_*_BIND_MASK, 0x1e)` → `0x2`；开机再由 `/etc/init.d/offload-tune` 写 debugfs；UDP 老化写 sysctl | 已实现 |
| 4 | fullconenat-nft 数万连接下卡死 | 未实现（本固件也未启用 fullconenat；此项需重写端口分配数据结构，无法在无设备的情况下完成） | **未做** |
| 5 | `nf_conntrack_max=65536`、`netdev_max_backlog=8192`、hashsize | `/etc/sysctl.d/99-offload.conf` + `/etc/modprobe.d/nf_conntrack.conf`（hashsize=16384） | 已实现 |
| 6 | 参数持久化 | 上述 sysctl / init.d / modprobe 文件进 rootfs overlay，升级与重启后仍生效 | 已实现 |

### 关于「64K」的说明

PPE 硬件表的表项数按 2 的幂编码在 `PPE_DRAM_TB_NUM_ENTRY_MASK`（log2）。本仓取 DRAM 32K：7581 = 8K SRAM + 32K DRAM = 40K 条，7583 = 16K SRAM + 32K DRAM = 48K 条，占用约 2.56MB 连续 DMA 内存（CMA 16MB 余量充足）。

原厂宣称的 64K 需要把 DRAM 段本身设到 64K，该值在编码上合法（shift=6 可编码），但只有原厂在 7583 上验证过；在 7581 上强设可能超出硬件表容量。为避免给手上设备引入不可验证的新问题，本轮先按 32K 保守值出货，64K 留作可选实验档（后续可加 963 补丁并按 SoC 分流）。

## 新增补丁

均在 `.github/patches/` 下以 gzip+base64 存放，构建时拉取并做 `sha256` 校验，校验不过直接中止：

- `960-ppe-bind-rate-2.patch`：bind_rate 默认 30→2
- `961-foe-dram-32k.patch`：DRAM FOE 表 16K→32K
- `962-bridge-egress-fdb.patch`：桥接出口端口按 FDB 解析（含 `#include <linux/if_bridge.h>`，RTNL 用 `rtnl_trylock` 保护，拿不到或查不到 FDB 时返回错误、由软转发兜底）

`962` 已在本机对「vanilla 6.18.60 + ponwrt 173 个 airoha 补丁」之后的源码做过 dry-run，可干净应用（有行号偏移）。三份补丁均基于 6.18.60 源码生成。

## 构建期硬断言

- 三份内核补丁 sha256 校验（不匹配即 `exit`）
- 补丁文件必须出现在 `target/linux/airoha/patches-6.18` 目录
- `config-6.18` 必须包含 `CONFIG_CMA=y` / `CONFIG_DMA_CMA=y` / `CONFIG_CMA_SIZE_MBYTES=16`
- 每个目标至少产出 1 个 `*sysupgrade*` 镜像，否则不发 release

## 安装与回滚

刷 `*sysupgrade*.bin` 保留配置即可；回滚直接刷 v24 同型固件。重启后可用以下命令自查：

```sh
cat /proc/sys/net/netfilter/nf_conntrack_max      # 65536
cat /proc/sys/net/core/netdev_max_backlog         # 8192
dmesg | grep -i ppe                               # 看表大小与 bind_rate
```

## 已知风险

- 桥接路径在 RTNL 争用严重时会回退软转发（宁可不用硬件，不会断网）
- 32K DRAM 表依赖 CMA 预留，CMA 被其他驱动占满时 `ppe_init` 会失败（以太网不可用），已用 16MB 预留压低风险
- 本轮无真机实测，性能结论以实机 A/B 为准
