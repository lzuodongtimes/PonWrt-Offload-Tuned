# ④ fullcone 打包辅助脚本：build.yml 在 i==7 与 Apply .config 两处调用。
# 依赖调用方已导入 os/io/sys/hashlib/urllib.request 并提供 WS。
# OpenWrt 的 Build/Prepare/Default 会自动应用 package 目录下 ./patches/*.patch，
# 这里绝不能再手动 patch 一遍（run #26 就是重复应用变 rejects 挂掉的）。

IWRT = ("https://raw.githubusercontent.com/immortalwrt/immortalwrt/"
       "73bc086a62f951d96e5d7404f04c4d73e141cad2/")
FC_UP = [
    ("package/network/utils/nftables/patches/002-nftables-add-fullcone-expression-support.patch",
     "8db07ef868785ae8ac228bb74654d4bab7fd7a84aa18a1bc7dc6f71a0f396708"),
    ("package/libs/libnftnl/patches/001-libnftnl-add-fullcone-expression-support.patch",
     "4c89a70d8cc1680cdc3b27a6468fc4cedf55f3cb399f29aade8f678d259e65ee"),
]

FCMK = "\n".join([
    '# nftables fullcone expression (kernel module)',
    'include $(TOPDIR)/rules.mk',
    'include $(INCLUDE_DIR)/kernel.mk',
    '',
    'PKG_NAME:=nft-fullcone',
    'PKG_RELEASE:=1',
    'PKG_SOURCE_PROTO:=git',
    'PKG_SOURCE_URL:=https://github.com/wongsyrone/nft-fullcone.git',
    'PKG_SOURCE_VERSION:=07d93b626ce5ea885cd16f9ab07fac3213c355d9',
    'PKG_MIRROR_HASH:=skip',
    'PKG_SOURCE_SUBDIR:=$(PKG_NAME)-$(PKG_SOURCE_VERSION)',
    'PKG_BUILD_DIR:=$(KERNEL_BUILD_DIR)/$(PKG_SOURCE_SUBDIR)',
    '',
    'include $(INCLUDE_DIR)/package.mk',
    '',
    'define KernelPackage/nft-fullcone',
    '  SUBMENU:=Netfilter Extensions',
    '  DEPENDS:=@IPV6 +kmod-nft-core +kmod-nf-conntrack',
    '  TITLE:=nftables fullcone expression support',
    '  FILES:=$(PKG_BUILD_DIR)/src/nft_fullcone.ko',
    '  KCONFIG:=CONFIG_NFT_FULLCONE=y CONFIG_NF_NAT=y CONFIG_NF_CONNTRACK_EVENTS=y',
    '  AUTOLOAD:=$(call AutoProbe,nft_fullcone)',
    'endef',
    '',
    'define KernelPackage/nft-fullcone/description',
    'nftables fullcone expression; NAT 全锥形（UDP），并把 dying-tuple 回收改成 128 条批处理。',
    'endef',
    '',
    'define Build/Prepare',
    '\t$(call Build/Prepare/Default,.)',
    "\t$(SED) 's/-Werror //' $(PKG_BUILD_DIR)/src/Makefile",
    'endef',
    '',
    'define Build/Compile',
    '\t+$(MAKE) $(PKG_JOBS) $(KERNEL_MAKEOPTS) M="$(PKG_BUILD_DIR)/src" \\',
    '\t\tEXTRA_CFLAGS="$(BUILDFLAGS)" modules',
    'endef',
    '',
    '$(eval $(call KernelPackage,nft-fullcone))',
    '',
])

def install_fullcone():
    """投放用户态补丁与内核模块包；已存在且内容一致的补丁不重写。"""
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

    pk = "/tmp/pw/package/kernel/nft-fullcone"
    os.makedirs(pk + "/patches", exist_ok=True)
    io.open(pk + "/Makefile", "w", encoding="utf-8").write(FCMK)
    for f in ("001-validate-signature.patch", "002-batch-dying-tuples.patch"):
        src = os.path.join(WS, ".github/fullcone", f)
        assert os.path.isfile(src), "缺少模块补丁: " + f
        io.open(os.path.join(pk, "patches", f), "wb").write(io.open(src, "rb").read())
    mktxt = io.open(pk + "/Makefile").read()
    assert "KernelPackage/nft-fullcone" in mktxt
    assert "patch -p1 -d" not in mktxt, "别再手动 patch：框架会自动应用 ./patches"
    assert "Build/Prepare/Default" in mktxt
    print("fullcone: userspace patches + kmod package dropped", flush=True)


def check_pkg_config():
    p = "/tmp/pw/.config"
    assert os.path.isfile(p), "找不到 .config"
    s2 = io.open(p, encoding="utf-8").read()
    if "CONFIG_PACKAGE_kmod-nft-fullcone=y" not in s2:
        sys.exit("kmod-nft-fullcone 被 kconfig 丢掉：检查依赖或 Kconfig 是否已生成")
    print("package config: kmod-nft-fullcone on", flush=True)
