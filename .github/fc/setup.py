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
#    run #27 的 “PACKAGE_kmod-nft-fullcone is selected by itself” 递归依赖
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


def check_pkg_config():
    p = "/tmp/pw/.config"
    assert os.path.isfile(p), "找不到 .config"
    s2 = io.open(p, encoding="utf-8").read()
    if "CONFIG_PACKAGE_kmod-nft-fullcone=y" not in s2:
        sys.exit("kmod-nft-fullcone 被 kconfig 丢掉：检查依赖或 Kconfig 是否已生成")
    print("package config: kmod-nft-fullcone on", flush=True)
