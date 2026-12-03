# SPDX-License-Identifier: MIT
#
# LuCI 开关：控制 ponwrt firewall4 自带的 fullcone NAT（firewall.@defaults[0].fullcone）
# 不引入任何新内核代码，只写 UCI + 触发 fw4 reload。
# 附带一个 PPE/NPU 卸载状态页，直接读 /sys/kernel/debug/ppe。

include $(TOPDIR)/rules.mk

PKG_NAME:=luci-app-fullcone
PKG_VERSION:=1.0.1
PKG_RELEASE:=1
PKG_LICENSE:=MIT

include $(INCLUDE_DIR)/package.mk

define Package/luci-app-fullcone
  SECTION:=luci
  CATEGORY:=LuCI
  SUBMENU:=3. Applications
  TITLE:=Fullcone NAT switch for firewall4
  # 不写 +luci-base：若构建里没启用 luci feed，写死依赖会让本包在 config 阶段被丢弃；
  # 固件本身带 LuCI 时（ponwrt 默认镜像）该页面即可用，不带时这几个文件只是闲置。
  DEPENDS:=+firewall4 +nftables
  PKGARCH:=all
endef

define Package/luci-app-fullcone/description
  Adds a LuCI page under Network to toggle the fullcone NAT option
  that the ponwrt firewall4 package provides, plus a status page that
  shows the real PPE/NPU hardware-offload counters from debugfs.
endef

# 纯文件包：没有源码，默认的 Build/Compile 会去 PKG_BUILD_DIR 里跑 make（那里没有 Makefile），
# 必须显式清空，否则编译直接失败（run #33：No targets specified and no makefile found）。
define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
endef

define Build/Compile
endef

define Package/luci-app-fullcone/install
	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) ./files/fullcone $(1)/usr/sbin/fullcone
	$(INSTALL_BIN) ./files/ppe-status $(1)/usr/sbin/ppe-status
	$(INSTALL_DIR) $(1)/www/luci-static/resources/view
	$(INSTALL_DATA) ./files/fullcone.js $(1)/www/luci-static/resources/view/fullcone.js
	$(INSTALL_DATA) ./files/ppe-status.js $(1)/www/luci-static/resources/view/ppe-status.js
	$(INSTALL_DIR) $(1)/usr/share/luci/menu.d
	$(INSTALL_DATA) ./files/luci-app-fullcone.menu.json $(1)/usr/share/luci/menu.d/luci-app-fullcone.json
	$(INSTALL_DIR) $(1)/usr/share/rpcd/acl.d
	$(INSTALL_DATA) ./files/luci-app-fullcone.acl.json $(1)/usr/share/rpcd/acl.d/luci-app-fullcone.json
endef

$(eval $(call BuildPackage,luci-app-fullcone))