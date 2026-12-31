#!/usr/bin/env python3
# 实验版（exp）构建引导器。
#
# 不复制主 build.yml 里的 600 行内联构建器，而是在 CI 运行时从同一提交的
# .github/workflows/build.yml 抽取那段已验证源码，只做两处最小改写后 exec：
#   1. UPSTREAM_DISABLE 覆盖为 EXP_DISABLE（主基线撤 28 条；实验版放回其中
#      8 条候选，仅继续撤 WED/intra-BSS/NPU 固件等 20 条）；
#   2. 在 i==7 补丁投放阶段追加 OpenONU 124 firewall4 探针（.b64 编码，
#      解码后按固定 sha256 校验，fail-closed）。
# 主 build.yml、.github/patches、.github/fc、.github/gate 一律不修改。
#
# 若主 build.yml 的内联构建器发生变化（抽取 sha 不符 / 锚点丢失），本脚本
# 直接失败，不会静默套用旧改写；需要人工核对后更新 EXPECTED_INLINE_SHA。
import base64, gzip, hashlib, io, os, re, sys, urllib.request

WS = os.environ["GITHUB_WORKSPACE"]
SHA = os.environ.get("GITHUB_SHA", "")

MAIN_WORKFLOW = os.path.join(WS, ".github", "workflows", "build.yml")
# 与当前 main 的 build.yml 内联 Python 正文逐字节对应（YAML 去缩进后）。
EXPECTED_INLINE_SHA = "02a8f93e3d6c5714cd5c86e42dc220c5a95b3e672fc74229de933b35b1b23851"

# 实验版继续从编译树撤掉的 20 条。主清单 28 条中的另外 8 条
# （931/932/941-01/941-02/947-lan/947-wan/948/951-01）本版放回，
# 详见 .github/exp/exp-manifest.json。
EXP_DISABLE = [
    "951-02-net-airoha-preserve-bridge-ttl.patch",
    "990-01-net-ethernet-share-mtk-wed-ops-and-private-header.patch",
    "990-02-net-airoha-add-AN7581-WED-support.patch",
    "991-net-airoha-ppe-direct-cpu-programming-for-AN7581.patch",
    "992-net-airoha-wed-fix-6.18.60-adaptations.patch",
    "993-net-airoha-npu-wlan-offload-compat.patch",
    "994-net-airoha-npu-mt7916-98k-rx-compat.patch",
    "995-net-airoha-npu-fix-mailbox-doorbell-ordering.patch",
    "996-net-airoha-fix-an7581-wlan-rx-ppe-fastpath-and-qdma-cngst.patch",
    "998-03-net-airoha-reset-cached-state-before-rebinding-flow.patch",
    "998-04-net-airoha-revalidate-live-tcp-data-in-fin-state.patch",
    "998-10-net-airoha-add-direct-intra-bss-ppe-offload.patch",
    "998-11-net-airoha-extend-direct-intra-bss-offload-to-ipv6.patch",
    "998-12-net-airoha-extend-direct-intra-bss-offload-to-udp.patch",
    "998-13-net-airoha-tune-an7581-qdma0-sram-thresholds-and-wred.patch",
    "999-01-net-airoha-preserve-busy-tx-frames.patch",
    "999-02-net-airoha-pse-read-selector.patch",
    "999-03-net-airoha-learn-dsfield-per-direction.patch",
    "999-04-net-airoha-use-full-width-tx-irq-marker.patch",
    "999-net-airoha-defer-retiring-PON-classifier-tables.patch",
]

PROBE_SHA = "e6315e91a6f06d3c3b9dba86c057f291ccd09b5d50c838760d18cf02af893f23"

# 注入到主构建器执行循环之前：覆盖撤补丁清单 + 124 探针投放函数。
INJECT_BEFORE_LOOP = r'''
# ===== exp 引导注入开始（由 .github/exp/exp_build.py 追加）=====
UPSTREAM_DISABLE = __EXP_DISABLE__

EXPB = ("https://raw.githubusercontent.com/lzuodongtimes/PonWrt-Offload-Tuned/"
        + SHA + "/.github/exp-patches/")

def add_exp_firewall4_probe():
    # OpenONU 124：bridge flowtable 下发前用 nft -c 探针逐设备验证硬件可用；
    # 软件-only 不挂 nf_conntrack_bridge，剔除 tun/utun/tap/dae。
    # .b64 = gzip(base64(补丁正文))，解码归一 LF 后按固定 sha 校验写入。
    d = "/tmp/pw/package/network/config/firewall4/patches"
    n = "124-firewall4-bridge-hw-offload-only-and-probe.patch"
    os.makedirs(d, exist_ok=True)
    raww = urllib.request.urlopen(EXPB + n + ".b64", timeout=40).read()
    norm = gzip.decompress(base64.b64decode(re.sub(rb"\s+", b"", raww)))
    norm = norm.replace(b"\r\n", b"\n")
    got = hashlib.sha256(norm).hexdigest()
    if got != "__PROBE_SHA__":
        sys.exit("124 补丁校验失败: " + got + " != " + "__PROBE_SHA__")
    if not norm.endswith(b"\n"):
        sys.exit("124 补丁尾部缺换行")
    io.open(os.path.join(d, n), "wb").write(norm)
    print("124 firewall4 probe dropped: %d bytes (LF normalized)" % len(norm), flush=True)
# ===== exp 引导注入结束 =====
'''

CALL_OLD = "        add_ppe_patch()\n        install_fullcone()"
CALL_NEW = ("        add_ppe_patch()\n"
            "        add_exp_firewall4_probe()\n"
            "        install_fullcone()")


def extract_main_builder():
    import yaml
    with io.open(MAIN_WORKFLOW, encoding="utf-8") as f:
        wf = yaml.safe_load(f)
    run = None
    for s in wf["jobs"]["build"]["steps"]:
        if str(s.get("name", "")).startswith("Build "):
            run = s.get("run")
            break
    if not run:
        sys.exit("exp: 主 build.yml 找不到 Build 步骤")
    m = re.search(r"python3 - <<'PY'\n(.*?)\nPY\n", run, re.S)
    if not m:
        sys.exit("exp: 主 build.yml 内联 PY heredoc 结构变化，停止自动改写")
    return m.group(1)


def transform(src):
    got = hashlib.sha256(src.encode("utf-8")).hexdigest()
    if got != EXPECTED_INLINE_SHA:
        sys.exit("exp: 主内联构建器 sha 已变化 (%s)，需人工核对 exp 改写后更新 "
                 "EXPECTED_INLINE_SHA" % got)
    if src.count("for i, s in enumerate(steps):") != 1:
        sys.exit("exp: 执行循环锚点不唯一/丢失，停止改写")
    if src.count(CALL_OLD) != 1:
        sys.exit("exp: add_ppe_patch/install_fullcone 调用锚点不唯一/丢失，停止改写")

    inject = (INJECT_BEFORE_LOOP
              .replace("__EXP_DISABLE__", repr(EXP_DISABLE))
              .replace("__PROBE_SHA__", PROBE_SHA))
    src = src.replace("for i, s in enumerate(steps):",
                      inject + "\nfor i, s in enumerate(steps):", 1)
    src = src.replace(CALL_OLD, CALL_NEW, 1)

    compile(src, "<exp-generated-builder>", "exec")
    if "add_exp_firewall4_probe()" not in src:
        sys.exit("exp: 探针调用注入校验失败")
    print("exp builder transform ok: disable=%d, probe=124" % len(EXP_DISABLE), flush=True)
    return src


def main():
    src = transform(extract_main_builder())
    g = {"__name__": "__main__", "__file__": "<exp-generated-builder>"}
    exec(compile(src, "<exp-generated-builder>", "exec"), g)


if __name__ == "__main__":
    main()
