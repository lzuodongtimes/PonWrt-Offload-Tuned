# fullconenat-nft 万级连接卡死：问题定位与改造计划

> 结论先说：这一项**没有进本固件**。本固件的 NAT/卸载链路是 fw4 + `nf_flow_table` + PPE，默认不启用 fullcone；而现成的 fullcone 实现（`nft-fullcone`）代码停在 2023 年（针对 4.18/5.x），未适配 6.18，且其实现本身就有本项要修的那个 O(n) 行为。下面是我从源码上核实到的具体位置和改造方案。

## 源码核实（wongsyrone/nft-fullcone，最后一次提交 2023-05）

- `src/nf_nat_fullcone.c`：内核侧映射表；`src/nft_ext_fullcone.c`：nft 表达式。
- 映射查找本身是**哈希**的（`get_mapping_by_int_src()` → `hash_for_each_possible(mapping_table_by_int_src, ...)`），不是全表扫。
- 真正会卡的地方在控制路径：`nf_nat_fullcone_handle_dying_tuples()`（约 300–520 行）。每个 conntrack 销毁都会把 tuple 放进 `dying_tuple_list`，而这个函数：
  1. 一次性拿 `fullconenat_lock` + `dying_tuple_list_lock`（`spin_lock_bh`）；
  2. `list_for_each_safe` 扫完整条 `dying_tuple_list`，**不设上限**；
  3. 对每条再调 `nf_conntrack_find_get()`（进 conntrack 哈希，可能触发 CT 锁）以及 `list_for_each_safe` 扫该 mapping 的 `original_tuple_list`。

数万连接时（PCDN 短连接风暴）这个循环一次跑几千上万条，全在 `spin_lock_bh` 里，软中断被长时间占死 → 观察到 “soft lockup / RCU stall” 与 PPPoE 断流（PPPoE 收包就在软中断里）。这不是“数据结构选错”，是**单次处理量无上界 + 全程持锁**。

## 改造方案（三步，按风险从低到高）

1. **批量化 + 脱离自旋锁（核心）**
   - `handle_dying_tuples()` 每次最多取 `FULLCONE_DYING_BATCH`（建议 128）条：在锁内 `list_splice_init()` 到本地链表，释放锁，处理完再回来取下一批。
   - 上限触发时，把剩余部分交给 `schedule_work()` 的延迟工作队列，而不是在同一次软中断里跑完。
   - 效果：单次临界区从 O(N) 降到 O(128)，软中断占用可控。
2. **映射侧删除改成 O(1)**
   - 给 `nat_mapping_original_tuple` 在创建时回存所属 mapping 指针；销毁事件直接定位，不再扫 `mapping->original_tuple_list`。
   - 这一步只影响 `refer_count` 维护，语义不变。
3. **限流与观测**
   - `dying_tuple_list` 长度超过阈值（如 4096）时只保留“最新”的部分（旧 tuple 反正会被 conntrack 回收），并统计丢弄数供 `dmesg` 查看。

## 为什么本轮不做进固件

- 该模块针对 6.18 需要整体移植：`nft_expr_ops` / `nf_nat_setup_info` / conntrack zone API 均已变更，编译不过就不是“修一个 bug”而是“重写一个包”。
- 更关键：**本固件本来就不跑 fullcone**。贸然把它编进去并默认启用，会直接改变 NAT 语义（对称 NAT → 全锥），这是行为变更，不是优化；而开启后不走 PPE 硬件卸载，还会把性能拉回软转发。

## 建议的推进方式

单独开一个 `nft-fullcone-6.18` 分支，先只做**编译通过**（port），再把上面第 1 步的批量化补丁打上，用 2–3 万连接的脚本压测（`conntrack -C` + `dmesg` 看 soft lockup 计数）验证后再谈进固件。需要时我可以按这个顺序接着做。
