# fullcone（nftables）在 fw4 里怎么开关

## 1. 先搞清楚这层不是我们新写的

ponwrt 的 `package/network/config/firewall4` 自带补丁 `001-firewall4-add-support-for-fullcone-nat.patch`：

- `/etc/config/firewall` 的 `config defaults` 里预置了 `option fullcone 1`、`option fullcone6 0`；
- 生成 ruleset 时，若 `zone.masq` 且 `defaults.fullcone` 为真，就用 `fullcone` 模板取代原来的 masquerade 规则（两套不共存）；
- 招商前会做 `nft -c` 运行时校验，失败则全局删掉 `defs.fullcone` 并回退 masq。

所以**能影响开关的只有一个 UCI 项**：`firewall.@defaults[0].fullcone`（以及 `fullcone6`）。我们不再往 `srcnat_wan` 手写规则，也不需要 `option masq 0`。

## 2. 三种控制方式（等价）

网页：**网络 → 全锥 NAT**（`luci-app-fullcone`），一个按钮，旁边显示当前值。

命令行：

```sh
fullcone status
fullcone on
fullcone off
```

手工（不装 LuCI 应用也行）：

```sh
uci set firewall.@defaults[0].fullcone='1'
uci set firewall.@defaults[0].fullcone6='0'
uci commit firewall
/etc/init.d/firewall reload
```

三者背后完全一样：改 UCI → commit → fw4 reload；`fullcone on` 还会回头 `nft list ruleset | grep fullcone` 确认规则真的进了 ruleset，没进就在 stderr 报 warning。

## 3. 默认值到底是什么

- 新刷（factory/首次启动）：`/etc/config/firewall` 就是这个带 `fullcone 1` 的默认配置 → **默认开**；
- 从旧固件 sysupgrade 且保留了原 `/etc/config/firewall`：里面没有该项时按 `0` 处理 → **默认关**，需点一下打开；
- `fullcone6` 恒为 `0`，IPv6 继续走 masq（大多数 IPv6 场景不需要全锥，也不希望对外开端口）。

## 4. LuCI 开关的实现与权限

- 页面：`/www/luci-static/resources/view/fullcone.js`（JS view，`load` 调 `fullcone status`，按钮调 `fullcone on|off`）；
- 菜单：`/usr/share/luci/menu.d/luci-app-fullcone.json`（`admin/network/fullcone`）；
- 权限：`/usr/share/rpcd/acl.d/luci-app-fullcone.json`，给 rpcd 的 `file.exec` 授权三条**完整命令行**：`/usr/sbin/fullcone status`、`/usr/sbin/fullcone on`、`/usr/sbin/fullcone off`。rpcd 是按命令行字符串精确（支持通配）匹配的，少一条就会 Permission denied；所以以后给脚本加子命令必须同步改 ACL。

## 5. dying-tuple 批处理（020 补丁）不改变连接语义

它只改回收节奏：`nf_nat_fullcone_handle_dying_tuples()` 每轮最多持锁 `list_move_tail` 128 条，锁外逐条清理，剩余交给 20ms 后的 delayed work。万级连接时的好处是锁内工作量变成常数；功能上与原来的 fullcone 表达式完全等价。

## 6. 实机上怎么确认

```sh
lsmod | grep nft_fullcone
uci get firewall.@defaults[0].fullcone
nft list ruleset | grep fullcone        # 开启后应有带 "fullcone NAT" 注释的行
nft list ruleset | grep -c masq         # 开启后 WAN 的那些 masq 行应消失（被 fullcone 取代）
cat /proc/sys/net/netfilter/nf_conntrack_count
dmesg | grep -i fullcone
```

若 `uci get` 已是 1 但 `nft list ruleset` 里没有 fullcone 行，看 `dmesg`/`fw4 reload` 输出——大概率是 `kmod-nft-fullcone` 没加载（`modprobe nft_fullcone`），fw4 的运行时校验会因此整体回退 masq。
