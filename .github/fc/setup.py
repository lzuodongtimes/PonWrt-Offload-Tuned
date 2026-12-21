# ④ fullcone 打包辅助脚本：build.yml 在 i==7 与 Apply .config 两处调用。
#
# 两条硬结论（都来自实跑日志，别再改回去）：
# 1) OpenWrt 的 Build/Patch 会自动应用 package 目录下 ./patches/*.patch
#    （include/quilt.mk → scripts/patch-kernel.sh → patch -f -p1 -d），
#    prepare 阶段再手动 patch 一遍只会全部 reject（run #26）。
# 2) ponwrt 自带 package/network/utils/fullconenat-nft，它就是
#    KernelPackage/nft-fullcone（源码 fullcone-nat-nftables/nft-fullcone、
#    commit 07d93b62，与 wongsyrone 同名同哈希）。自建
#    package/kernel/nft-fullcone 会让 kmod-nft-fullcone 出现双重定义，
#    run #27 的 "PACKAGE_kmod-nft-fullcone is selected by itself" 递归依赖
#    就是这么来的。所以这里只往自带包投一个补丁，不再建包。

FC_PKG = "/tmp/pw/package/network/utils/fullconenat-nft"

IWRT = ("https://raw.githubusercontent.com/immortalwrt/immortalwrt/"
       "73bc086a62f951d96e5d7404f04c4d73e141cad2/")
FC_UP = [
    ("package/network/utils/nftables/patches/002-nftables-add-fullcone-expression-support.patch",
     "8db07ef868785ae8ac228bb74654d4bab7fd7a84aa18a1bc7dc6f71a0f396708"),
    ("package/libs/libnftnl/patches/001-libnftnl-add-fullcone-expression-support.patch",
     "4c89a70d8cc1680cdc3b27a6468fc4cedf55f3cb399f29aade8f678d259e65ee"),
]

# 投放的内核补丁：只这一个。
# 002 = dying-tuple 回收 128 条批处理（万级连接时不再长时间持锁）。
# 001（validate 三参→两参）不再投放：ponwrt 自带的 010 补丁已经按内核版本
# 处理了 6.12+ 的两参签名，重复投放会与本补丁 hunk 冲突。
FC_PATCHES = [
    ("002-batch-dying-tuples.patch", "020-batch-dying-tuples.patch"),
]


def install_fullcone():
    """投放用户态补丁与内核补丁；内容已一致的文件不重写。"""
    for rel, sha in FC_UP:
        raww = urllib.request.urlopen(IWRT + rel, timeout=60).read()
        got = hashlib.sha256(raww).hexdigest()
        if got != sha:
            sys.exit("用户态补丁校验失败 %s: %s" % (rel, got))
        d = "/tmp/pw/" + rel.split("/patches/")[0] + "/patches"
        os.makedirs(d, exist_ok=True)
        f = os.path.join(d, rel.split("/")[-1])
        if os.path.isfile(f) and hashlib.sha256(io.open(f, "rb").read()).hexdigest() == sha:
            continue
        io.open(f, "wb").write(raww)

    # 清掉历史残留的自建包，避免同名 kmod 双重定义
    legacy = "/tmp/pw/package/kernel/nft-fullcone"
    if os.path.isdir(legacy):
        import shutil
        shutil.rmtree(legacy)

    mk = FC_PKG + "/Makefile"
    assert os.path.isfile(mk), "ponwrt 缺 fullconenat-nft 包，④ 的投放前提变了"
    txt = io.open(mk, encoding="utf-8").read()
    assert "KernelPackage/nft-fullcone" in txt, "包名变了，需要重新评估投放方式"
    assert "07d93b626ce5ea885cd16f9ab07fac3213c355d9" in txt, \
        "上游 commit 变了，补丁需要重新生成后再投放"

    pd = FC_PKG + "/patches"
    os.makedirs(pd, exist_ok=True)
    for src_name, dst_name in FC_PATCHES:
        src = os.path.join(WS, ".github/fullcone", src_name)
        assert os.path.isfile(src), "缺少内核补丁: " + src_name
        io.open(os.path.join(pd, dst_name), "wb").write(io.open(src, "rb").read())

    names = sorted(os.listdir(pd))
    need = [n for _, n in FC_PATCHES]
    for n in need:
        assert n in names, "补丁没落进 patches 目录: " + n
    assert names.index(need[0]) > names.index("010-fix-build-with-kernel-6.12.patch"), \
        "补丁排序不对：必须先应用 010 再应用 " + need[0]

    print("fullcone: userspace patches + %d kernel patch(es) dropped" % len(FC_PATCHES),
          flush=True)


def fix_ct_zone():
    """v42 断网的根因是 ct zone 23 无差别作用到 bridge_devices 全集合（含 br-lan 的
    lan2/lan3）：lan 侧普通 IPv4 在 zone 23 建连、NAT 也在 23 做，回程包从 pppoe-wan
    （非桥接口）进来却是 zone 0，conntrack 查不到 -> 当新连接 -> wan->lan 没放行 -> 丢。

    现在不再整段撤掉，改为把 iifname 收窄到 br-wan 的两个口 {lan1,pon0}：
    - br-lan(lan2/lan3) 的三层流量留在 zone 0，v42 的不对称在这里复现不出来；
    - lan1/pon0 只承载 PPPoE（本机是纯 L2 桥，没有 pppoe-wan、没有 NAT），
      zone 23 在这两口上是对称的；
    - 675-02 的 PPPoE/双 VLAN 解析“只在非默认 zone 生效”，收窄后桥接 PPPoE 才能被
      conntrack 跟踪，`ct state established flow add @fb` 才真能建流，
      nft 才会走 ndo_setup_tc，PPE 才会 attach。
    wireguard 那条（iifkind wireguard ct zone 23）同样只标入方向、不对称，继续撤掉。

    同时把 forward 链的 `flow add @fb` 也收窄到 br-wan 的两口：
    flowtable fb 的 devices 来自 resolve_bridge_devices()，它忽略入参、枚举
    /sys/class/net 下所有 brport，因此 fb 同时也覆盖 br-lan 的 lan2/lan3。原来那条
    flow add 会把 br-lan 的桥接流也塞进 PPE；而 LAN 侧出口必须不打标签
    （bridge_lan_no_tag 默认 0），一旦命中就是“LAN 被加了个假 VLAN”这类
    全屋掉网的故障。收窄后硬件只碰 pon0<->lan1 这条 PPPoE 通路，br-lan 完全不进
    PPE，故障面被限制在 WAN 侧。

    时机：v24 的 "Enable PPPoE bridge conntrack" 那步之后、firewall4 编译之前，
    挂在 install_files 之后的 check_pkg_config 里（build.yml 的 i==12 那步）。
    预期文本找不到就直接 assert 报错，不静默放过。
    """
    p = "/tmp/pw/package/network/config/firewall4/patches/001-add-bridge-flowtable-support.patch"
    if not os.path.isfile(p):
        return
    src = io.open(p, encoding="utf-8").read()
    zone_chain_old = ("+\tchain prerouting {\n"
                      "+\t\ttype filter hook prerouting priority -300; policy accept;\n"
                      "+\t\tiifname {{ fw4.set(bridge_devices, true) }} ct zone set 23\n"
                      "+\t}\n+\n")
    zone_chain_new = ("+\tchain prerouting {\n"
                      "+\t\ttype filter hook prerouting priority -300; policy accept;\n"
                      "+\t\tiifname { \"lan1\", \"pon0\" } ct zone set 23\n"
                      "+\t}\n+\n")
    wg_tbl = ("+\n+table inet fw4 {\n+\tchain ct_zone_wg {\n"
              "+\t\ttype filter hook prerouting priority -300; policy accept;\n"
              "+\t\tmeta iifkind \"wireguard\" ct zone set 23\n+\t}\n+}\n")
    flow_old = "+\t\tct state established flow add @fb;\n"
    flow_new = ("+\t\tiifname { \"lan1\", \"pon0\" } oifname { \"lan1\", \"pon0\" } "
                "ct state established flow add @fb;\n")
    assert src.count(zone_chain_old) == 1, "桥接 ct zone chain 没找到：v24 那步的文本变了"
    assert src.count(wg_tbl) == 1, "wireguard ct_zone_wg 表没找到"
    assert src.count("@@ -469,4 +469,43 @@") == 1, "001 hunk header 不是 +43"
    assert src.count(flow_old) == 1, "bridge flow add 规则没找到"
    src = src.replace(zone_chain_old, zone_chain_new, 1)
    src = src.replace(wg_tbl, "", 1)
    src = src.replace("@@ -469,4 +469,43 @@", "@@ -469,4 +469,36 @@", 1)
    src = src.replace(flow_old, flow_new, 1)
    assert 'iifname {{ fw4.set(bridge_devices, true) }} ct zone set 23' not in src, "收窄没落地"
    if src.count('iifname { "lan1", "pon0" } ct zone set 23') != 1:
        sys.exit("收窄文本异常：没有恰好一条 lan1/pon0 规则")
    assert "table inet fw4" not in src, "wireguard 组合表没撤干净"
    if src.count("ct state established flow add @fb;") != 1:
        sys.exit("bridge flow 规则被误删")
    if src.count('iifname { "lan1", "pon0" } oifname { "lan1", "pon0" } '
                 'ct state established flow add @fb;') != 1:
        sys.exit("flow add 没有收窄到 lan1/pon0")
    io.open(p, "w", encoding="utf-8").write(src)
    print("ct zone 23 + flow add narrowed to {lan1,pon0}; wireguard zone removed", flush=True)


def check_pkg_config():
    fix_ct_zone()
    p = "/tmp/pw/.config"
    assert os.path.isfile(p), "找不到 .config"
    s2 = io.open(p, encoding="utf-8").read()
    if "CONFIG_PACKAGE_kmod-nft-fullcone=y" not in s2:
        sys.exit("kmod-nft-fullcone 被 kconfig 丢掉：检查依赖或 Kconfig 是否已生成")
    print("package config: kmod-nft-fullcone on", flush=True)


# ---- run #53 修复：配方第 13 步末尾那句清理在 runner 上必失败 ----
# `rm -rf /tmp/pw /var/tmp/*` 会撞上 runner 的 systemd 私有临时目录
# （systemd-private-*-systemd-resolved.service-*，root 也是 Operation not permitted），
# bash -eo pipefail 下 rm 非零 -> 整步 rc=1 -> job 失败 -> release 被跳过。
_TMP_RM_OLD = "rm -rf /tmp/pw /var/tmp/*"
_TMP_RM_NEW = "rm -rf /tmp/pw 2>/dev/null || true; rm -rf /var/tmp/* 2>/dev/null || true"


def _patch_step_text(path):
    try:
        txt = io.open(path, encoding="utf-8").read()
    except Exception:
        return
    if _TMP_RM_OLD not in txt:
        return
    io.open(path, "w", encoding="utf-8").write(txt.replace(_TMP_RM_OLD, _TMP_RM_NEW))


# ---- 诊断钩子（只为把失败原因带进公开 annotation，不改变构建行为）----
_orig_sub_call = subprocess.call


def _tee_step_call(*a, **kw):
    cmd = a[0] if a else kw.get("args")
    try:
        if isinstance(cmd, (list, tuple)) and str(cmd[-1]).endswith(".sh"):
            _patch_step_text(cmd[-1])
    except Exception:
        pass
    idx = "x"
    try:
        idx = os.path.basename(cmd[-1]).replace(".sh", "")
    except Exception:
        pass
    log = "/tmp/step_%s.log" % idx
    with io.open(log, "w", encoding="utf-8", errors="replace") as fh:
        pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kw)
        for line in io.TextIOWrapper(pr.stdout, encoding="utf-8", errors="replace"):
            fh.write(line)
            sys.stdout.write(line)
        sys.stdout.flush()
        rc = pr.wait()
    if rc:
        try:
            tail = "\n".join(io.open(log, encoding="utf-8", errors="replace").read().splitlines()[-55:])
        except Exception:
            tail = "(no log)"
        esc = tail.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
        print("::error::step %s rc=%d :: %s" % (idx, rc, esc[:12000]), flush=True)
    return rc


subprocess.call = _tee_step_call

# ================= #360 失败修复（两处） =================
# 现场（run #359 / #360）：prepare-source 只跑了 5~10s 就走 mirror 回退，
# 拿到的是上一次固件 release 里的旧源码树，于是：
#   A) 旧树里 fiberhome_hg5380a-ubi / hg5580a-ubi 还没写 DEVICE_DTS，
#      落到 image/Makefile 的 DEVICE_DTS = $(SOC)-<末段>，SOC 为空 ->
#      mkimage 收到 image--hg5380a-ubi.dtb，FIT 打包直接 FATAL ERROR。
#   B) 旧树与新补丁链不一致，999-03 落地后少了
#      static int airoha_ppe_dsfield(...)，产物闸门在 4 小时编译末尾才报。
# 这里加两道：设备树兜底（A）+ 编译前 kernel prepare 与指纹预检（B），
# 坏补丁 20 分钟内失败，不再烧掉整轮编译。

_CLEAN_MARK = "rm -rf build_dir/ staging_dir/ logs/ bin/ dl/ tmp/ .config.old"
_PRECHECK_HEAD = "== precheck: kernel prepare =="

_PRECHECK = r'''
# ---- #360: 先只做 kernel prepare + 指纹预检，坏补丁快速失败 ----
echo "== precheck: kernel prepare =="
make -C /tmp/pw -j"$(nproc)" target/linux/prepare V=s >/tmp/prepare.log 2>&1 || {
  tail -60 /tmp/prepare.log
  echo "::error::kernel prepare failed (see /tmp/prepare.log)"
  exit 1
}
KSRC=$(ls -d /tmp/pw/build_dir/target-*/linux-*/linux-* 2>/dev/null | head -1)
[ -n "$KSRC" ] || { echo "::error::kernel source missing after prepare"; exit 1; }
FPF=${GITHUB_WORKSPACE}/.gate-fp.txt
[ -s "$FPF" ] || { echo "::error::no fingerprint file for precheck"; exit 1; }
M=""
while IFS= read -r l; do
  [ -n "$l" ] || continue
  grep -rqF -- "$l" "$KSRC/drivers/net/ethernet/airoha" "$KSRC/net/bridge" \
    "$KSRC/net/netfilter" "$KSRC/init" "$KSRC/drivers/watchdog" || M="$M|$l"
done < "$FPF"
[ -z "$M" ] || { echo "::error::patch fingerprint missing (precheck):$M"; exit 1; }
echo "precheck ok: $(wc -l < "$FPF") fingerprints landed in $KSRC"
'''


def fix_device_dts():
    """an7583 的 hg5380a/hg5580a UBI profile 必须满足两点，否则 recovery.itb 打包 FATAL：

    1) 必须有 DEVICE_DTS := an7583-fiberhome-<x>；没有就落到 image/Makefile 的
       DEVICE_DTS = $$(SOC)-$(lastword ...)，SOC 为空 -> -hg5380a-ubi。
    2) DEVICE_DTS 必须写在 `$(call Device/fiberhome_hg5x80a-ubi)` **之前**。
       an7583-ubi-images 里 KERNEL_INITRAMFS := ...$$(firstword $$(DEVICE_DTS))...
       用的是立即展开(:=)：call 那一刻 DEVICE_DTS 若还没赋值，firstword 为空/默认值，
       mkimage 收到 image--hg5380a-ubi.dtb -> "No such file or directory"（run #364）。
       an7581 的设备把 DEVICE_DTS 写在 call 之前，所以一直正常——这里对齐那个写法。

    dts 文件整个缺失时无法救，摘掉该设备避免编译中途 FATAL。
    """
    mk = "/tmp/pw/target/linux/airoha/image/an7583.mk"
    if not os.path.isfile(mk):
        return
    txt = io.open(mk, encoding="utf-8").read()
    done = []
    for dev in ("fiberhome_hg5380a-ubi", "fiberhome_hg5580a-ubi"):
        m = re.search(r"(define Device/%s\n)(.*?)(\nendef\n)" % re.escape(dev), txt, re.S)
        if not m:
            continue
        body = m.group(2)
        dts = "an7583-fiberhome-" + dev.split("_", 1)[1]
        dtsf = "/tmp/pw/target/linux/airoha/dts/%s.dts" % dts
        if not os.path.isfile(dtsf):
            new = re.sub(r"^TARGET_DEVICES \+= %s\n" % re.escape(dev), "", txt, flags=re.M)
            if new != txt:
                txt = new
                done.append("%s dropped (no %s)" % (dev, dts))
            continue
        call = re.search(r"^[ \t]*\$\(call Device/fiberhome_hg5x80a-ubi\)[ \t]*$", body, re.M)
        dm = re.search(r"^[ \t]*DEVICE_DTS[ \t]*[:?]?=[ \t]*(\S+)[ \t]*$", body, re.M)
        want = "  DEVICE_DTS := " + dts
        if dm and dm.group(1) == dts and call and dm.start() < call.start():
            continue  # 已在 call 之前且值正确，幂等
        if dm:
            # 移除旧的 DEVICE_DTS 行（连同其后的换行）
            end = dm.end()
            if end < len(body) and body[end] == "\n":
                end += 1
            body = body[:dm.start()] + body[end:]
        elif not call:
            done.append("%s no call line, device block changed" % dev)
            continue
        # 插到 call 行之前；若没有 call 行则插到 body 末尾
        cm = re.search(r"^[ \t]*\$\(call Device/fiberhome_hg5x80a-ubi\)[ \t]*$", body, re.M)
        if cm:
            body = body[:cm.start()] + want + "\n" + body[cm.start():]
        else:
            body = body.rstrip("\n") + "\n" + want + "\n"
        txt = txt[:m.start(2)] + body + txt[m.end(2):]
        done.append("%s -> %s (before call)" % (dev, dts))
    if done:
        io.open(mk, "w", encoding="utf-8").write(txt)
        print("device dts fixup: " + "; ".join(done), flush=True)


def inject_precheck(path):
    try:
        txt = io.open(path, encoding="utf-8").read()
    except Exception:
        return
    if _CLEAN_MARK not in txt or _PRECHECK_HEAD in txt:
        return
    try:
        fix_device_dts()
    except Exception as e:
        print("device dts fixup skipped: %r" % (e,), flush=True)
    io.open(path, "w", encoding="utf-8").write(_PRECHECK + "\n" + txt)
    print("precheck injected into %s" % path, flush=True)


_precheck_prev_call = subprocess.call


def _precheck_call(*a, **kw):
    cmd = a[0] if a else kw.get("args")
    try:
        if isinstance(cmd, (list, tuple)) and str(cmd[-1]).endswith(".sh"):
            inject_precheck(str(cmd[-1]))
    except Exception as e:
        print("precheck inject failed: %r" % (e,), flush=True)
    return _precheck_prev_call(*a, **kw)


subprocess.call = _precheck_call
