# 在 fw4 里启用 nftables fullcone（可选）

固件默认**不**把 WAN 出去方向的 NAT 切成 fullcone：全锥形会改变 NAT 语义（UDP 端口对外可直连），
升级后行为变化太突兀，所以做成显式开关。模块 kmod-nft-fullcone 与 nftables 的 `fullcone`
表达式都已编进固件，确认：
```
opkg list-installed | grep nft-fullcone
nft --version            # 1.1.7
nft add rule inet fw4 srcnat_wan ip saddr 192.168.1.0/24 fullcone
nft list ruleset | grep fullcone
```
第二条只是即时生效，重启即丢。持久化用 fw4 的 chain 注入目录：
```
mkdir -p /usr/share/nftables.d/chain-pre/srcnat_wan
cat >/usr/share/nftables.d/chain-pre/srcnat_wan/10-fullcone.nft <<'EOT'
meta nfproto ipv4 fullcone
EOT
/etc/init.d/firewall restart
```
注意两点：
1. WAN zone 的 `option masq 1` 会在同一 `srcnat_wan` 链里先写 masquerade，两者同时存在时以先命中者为准；
   要确定 fullcone 生效，建议 `uci set firewall.@zone[1].masq='0' && uci commit firewall`（或按实际 zone 序号调整）。
2. dying-tuple 批处理只影响回收节奏（一次最多搬 128 条，20ms 再来一轮），不改变连接语义；
   万级连接压测时观察 `/proc/net/nf_conntrack` 行数与 `dmesg | grep fullcone`。
