# 实验版（exp）固件说明

> 本流水线与主 `build.yml` 完全隔离：独立 workflow、独立 `exp-v<run>` release、独立补丁目录。
> 主 build、`.github/patches`、`.github/fc`、`.github/gate` 一律未改动。

## 这一版放回了什么

主基线为恢复 #322 上行稳定，在编译树里撤掉了 28 条上游数据面补丁。实验版从中重新放回 8 条候选（见 `exp-manifest.json`）：

- **932** 桥接从设备解析（桥流主桥 → 真实 slave 口）
- **931** AN7581 WAN IPv6 PPPoE 卸载修复
- **941-01/02** NPU 固件信息与 IPv6 SMAC debugfs
- **947 lan/wan** SRAM 拥塞阈值（同族，回归风险重点）
- **948** TDMA PSE 共享缓冲
- **951-01** 桥接快速路径 TTL 保留

另外投放 OpenONU **124** firewall4 探针：桥流表下发前 `nft -c` 逐设备验证硬件可用，软件-only 不挂 bridge conntrack，剔除 tun/utun/tap/dae。

## 明确仍然撤掉的

WED 无线卸载、intra-BSS 直通、MT7916 NPU 固件、TX busy 重试、IRQ marker、PON 分类器延迟回收等 20 条，以及与本仓 KP 同名的 5 条补丁，保持主基线行为。

## 风险与回滚

- 932/947 同族补丁曾与桥接上行震荡相关，实验版重点盯：上行曲线是否还稳、下行爬坡是否还掉坑、CPU 占用。
- 实验固件不与主固件混用；测试异常直接刷回 #384/#322 稳定基线。
- 回退实验流水线：删除 `.github/workflows/build-exp.yml`、`.github/exp/`、`.github/exp-patches/` 即可，主链路不受影响。
