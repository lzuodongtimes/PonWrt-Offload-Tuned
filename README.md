# PonWrt Offload Tuned

在 [Actions-PonWrt-AI-Offload-Fix](https://github.com/lzuodongtimes/Actions-PonWrt-AI-Offload-Fix) 的 v24 固件（已含 947-951 桥接/nft 卸载、952-954 桥接 VLAN、WireGuard ct zone 修复）之上，继续补齐 airoha PPE 硬件卸载链路与高并发稳定性，产出 an7581 / an7583 可刷固件。

## 构建方式

`.github/workflows/build.yml` 是自包含 meta-runner：运行时按固定 commit 拉 v24 配方的 `run` 步骤逐条执行（跳过 checkout 与 upload），再在本仓叠补钉与配置；新增改动全是可审计的小补丁。

推送 `build.yml` 或 `.github/patches/**` 会触发构建，产物发布为 `offload-tuned-v<run_number>`。补钉一律按**本次提交的 SHA** 拉取（避开 raw `main` 的 CDN 旧内容），并做 `sha256` 校验，不过直接中止。

## 六项对照

| # | 目标 | 做法 | 状态 |
|---|---|---|---|
| 1 | PPE FOE 表扩容 + CMA | `961`：DRAM 16K→32K；`963`：AN7583 再拉到 64K（7583 = 16K SRAM + 64K DRAM = 80K；7581 = 8K + 32K = 40K）；`CONFIG_DMA_CMA=y` + `CMA_SIZE_MBYTES=16` | 已实现 |
| 2 | 下行桥接卸载 WAN→LAN | `962`：桥接口按目的 MAC 查 FDB 还原真实 GDM 出端口（RTNL 用 `rtnl_trylock`，失败回退软转发）；TTL/Hop 递减源码本就置位 | 已实现 |
| 3 | `bind_rate=2` + UDP 老化 180s | `960` 改默认值；开机 `/etc/init.d/offload-tune` 再写 debugfs；老化写 sysctl | 已实现 |
| 4 | fullconenat-nft 万级连接卡死 | 未启用；源码定位与批量化改造方案见 [docs/fullconenat-plan.md](docs/fullconenat-plan.md) | **未做** |
| 5 | `conntrack_max` / `backlog` / hashsize | `/etc/sysctl.d/99-offload.conf` + `/etc/modprobe.d/nf_conntrack.conf` | 已实现 |
| 6 | 持久化 | 上述文件进 rootfs overlay | 已实现 |

### 表容量说明

表项数按 2 的幂编码在 `PPE_DRAM_TB_NUM_ENTRY_MASK`（log2）。7583 的 DRAM 段设 64K（原厂口径），合计 80K 条，约 6.4MB 连续 DMA；7581 保持 32K，合计 40K 条，约 3.2MB。两档都靠 CMA 16MB 兜底，CMA 被占满时 `ppe_init` 会失败（以太网不可用），所以 CMA 是硬依赖。7583 的 64K 只有原厂验证过，本轮为第一次实机跑；7581 不变。

## 新增补丁

- `960-ppe-bind-rate-2.patch`：bind_rate 30→2
- `961-foe-dram-32k.patch`：DRAM FOE 表 16K→32K
- `962-bridge-egress-fdb.patch`：桥接出口端口按 FDB 解析（含 `if_bridge.h`）
- `963-foe-dram-64k-7583.patch`：AN7583 走 64K，其余走 32K

四份均基于 6.18.60；`962`/`963` 已在本机对「vanilla 6.18.60 + ponwrt 173 个 airoha 补丁 + 960/961」之后的源码 dry-run 过。

## 构建期硬断言

- 四份补丁 sha256 校验，不匹配即 `exit`
- 补丁必须出现在 `target/linux/airoha/patches-6.18`
- `config-6.18` 必须含 `CONFIG_CMA=y` / `CONFIG_DMA_CMA=y` / `CONFIG_CMA_SIZE_MBYTES=16`
- 每个目标至少 1 个 `*sysupgrade*`，否则不发 release

## 安装与自查

刷 `*sysupgrade*.bin` 保留配置；回滚直接刷 v24 同型固件。重启后：

```sh
cat /proc/sys/net/netfilter/nf_conntrack_max      # 65536
cat /proc/sys/net/core/netdev_max_backlog         # 8192
ls /sys/kernel/debug/ppe/                         # bind_rate 应为 2 2
dmesg | grep -i ppe
```

## 已知风险

- 桥接路径 RTNL 争用重时回退软转发（宁可不用硬件，不会断网）
- 7583 的 64K DRAM 表是首次实机验证；若出现卸载失效，先回退到 961 的 32K（去掉 963 即可）
- 本轮无真机 A/B，性能结论以实测为准
