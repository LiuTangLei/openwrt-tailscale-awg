#
# Copyright (C) 2021 CZ.NIC, z. s. p. o. (https://www.nic.cz/)
# Copyright (C) 2025 GuNan <gunanovo@gmail.com>
# Copyright (C) 2025 LiuTangLei <liu.tang.lei@gmail.com>
#
# This is free software, licensed under the BSD 3-Clause License.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=tailscale
# The core tag is v1.106.4-r2. The package release stays r1 because no
# v1.106.4 router package has been published; 1.106.4-r1 still upgrades
# 1.104.7-r1. The core commit and tarball hash are resolved from the public
# tag by .github/scripts/resolve_core_source.py before this release is built.
PKG_VERSION:=1.106.4
PKG_RELEASE:=1
PKG_SOURCE_VERSION:=v1.106.4-r2
PKG_COMMIT:=6a92d912187db86174593fdd944a589fda4b1f3a
PKG_WIREGUARD_VERSION:=v0.0.38
PKG_QUIC_VERSION:=v0.66.0-quic.1
PKG_UTLS_VERSION:=v1.8.3-quic.1

PKG_SOURCE:=$(PKG_NAME)-$(patsubst v%,%,$(PKG_SOURCE_VERSION)).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/LiuTangLei/tailscale/tar.gz/$(PKG_SOURCE_VERSION)?
PKG_HASH:=c5173115427baaec6eb4613470a989e21677cf750147ce8db75da706845880c2

PKG_MAINTAINER:=LiuTangLei <liu.tang.lei@gmail.com>
PKG_LICENSE:=BSD-3-Clause
PKG_LICENSE_FILES:=LICENSE
PKG_CPE_ID:=cpe:/a:tailscale:tailscale

PKG_BUILD_DIR:=$(BUILD_DIR)/tailscale-$(patsubst v%,%,$(PKG_SOURCE_VERSION))
PKG_BUILD_PARALLEL:=1
PKG_BUILD_FLAGS:=no-mips16

GO_PKG:=tailscale.com/cmd/tailscaled
GO_PKG_LDFLAGS:=-s -w -X 'tailscale.com/version.longStamp=$(PKG_VERSION)-$(PKG_RELEASE) (OpenWrt-UPX)'
GO_PKG_LDFLAGS_X:=tailscale.com/version.shortStamp=$(PKG_VERSION) tailscale.com/version.gitCommitStamp=$(PKG_COMMIT)
# Keep Peer Relay and Taildrop available; updates are managed by OpenWrt.
GO_PKG_TAGS:=ts_include_cli,ts_omit_aws,ts_omit_bird,ts_omit_completion,ts_omit_kube,ts_omit_systray,ts_omit_tap,ts_omit_tpm,ts_omit_capture,ts_omit_syspolicy,ts_omit_debugeventbus,ts_omit_webclient,ts_omit_clientupdate,ts_omit_flashappliance

ifneq ($(filter mips64% riscv64% loongarch64%,$(ARCH)),)
  DISABLE_UPX:=1
endif

include $(INCLUDE_DIR)/package.mk
include $(TOPDIR)/feeds/packages/lang/golang/golang-package.mk

define Package/tailscale
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=VPN
	TITLE:=Zero config VPN with Amnezia WireGuard (UPX Compressed)
	URL:=Fork(https://github.com/LiuTangLei/openwrt-tailscale-awg);Original(https://github.com/GuNanOvO/openwrt-tailscale)
  DEPENDS:=$(GO_ARCH_DEPENDS) +ca-bundle +kmod-tun
  PROVIDES:=tailscale tailscaled
endef

define Package/tailscale/description
	Tailscale-AWG: Tailscale with Amnezia WireGuard support.
	Built for OpenWrt. It creates a secure network between your servers,
	computers, and cloud instances with enhanced censorship resistance.
	Based on https://github.com/GuNanOvO/openwrt-tailscale (thanks to GuNanOvO).
endef

define Package/tailscale/conffiles
/etc/config/tailscale
/etc/tailscale/
endef

define Package/tailscale/install
	$(INSTALL_DIR) $(1)/usr/sbin $(1)/etc/init.d $(1)/etc/config
	$(INSTALL_BIN) $(GO_PKG_BUILD_BIN_DIR)/tailscaled $(1)/usr/sbin

ifneq ($(DISABLE_UPX),1)
	if [ -f "$(TOPDIR)/upx/upx" ]; then \
		if ! $(TOPDIR)/upx/upx -t $(GO_PKG_BUILD_BIN_DIR)/tailscaled >/dev/null 2>&1; then \
			echo "==> UPX enabling on ARCH $(ARCH)"; \
			$(TOPDIR)/upx/upx --best --lzma $(GO_PKG_BUILD_BIN_DIR)/tailscaled; \
		else \
			echo "==> UPX already compressed on ARCH $(ARCH)"; \
		fi; \
	else \
		echo "==> UPX not found, skipping compression on ARCH $(ARCH)"; \
	fi
else
	echo "==> UPX disabled on ARCH $(ARCH)"
endif
	# [Maintainer Note] Save a copy of the binary for the repository. 
    # Feel free to remove the next two lines for local builds.
	# 可选：以下两行仅用于为本项目仓库保留一份二进制副本，自行使用时可删除
	mkdir -p $(TOPDIR)/bin/packages/$(ARCH_PACKAGES)/base
	$(CP) $(GO_PKG_BUILD_BIN_DIR)/tailscaled $(TOPDIR)/bin/packages/$(ARCH_PACKAGES)/base/tailscaled

	$(LN) tailscaled $(1)/usr/sbin/tailscale
	$(INSTALL_BIN) ./files/tailscale.init $(1)/etc/init.d/tailscale
	$(INSTALL_DATA) ./files/tailscale.conf $(1)/etc/config/tailscale
endef

$(eval $(call BuildPackage,tailscale))
