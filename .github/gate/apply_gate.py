#!/usr/bin/env python3
"""校验 build.yml 里的补丁指纹闸门是否完整、无过时锚点。

历史：本脚本早期是"注入器"，会把一段硬编码文本插进 build.yml；
但注入模板里的指纹 URL 后来从 KPB+gate/... 改成了 GATEB（正确路径在
.github/gate/ 下），旧模板重跑会插入 404 URL 并重复定义 FPMAP/FPFILE，
把能用的 build.yml 改坏。因此改为只读校验器：确认闸门四要素都在且正确，
不做任何写入。用法：python3 .github/gate/apply_gate.py [build.yml 路径]
"""
import io
import sys

P = sys.argv[1] if len(sys.argv) > 1 else '.github/workflows/build.yml'
s = io.open(P, encoding='utf-8').read()

# 闸门要素：build.yml 必须同时满足，否则说明被改坏/回退了
CHECKS = [
    ('FPFILE 定义', 'FPFILE = os.path.join(WS, ".gate-fp.txt")'),
    ('GATEB 指纹基址', 'GATEB = ('),
    ('正确的 fingerprints URL', 'urllib.request.urlopen(GATEB + "fingerprints.json", timeout=40).read()'),
    ('manifest/指纹一一对应校验', 'missing_fp = [n for n, _, _ in KP if n not in FPMAP]'),
    ('指纹落盘', 'io.open(FPFILE, "w", encoding="utf-8").write('),
    ('逐条指纹落实到编译树的产物校验', 'grep -rqF -- "$l" "$K/drivers/net/ethernet/airoha"'),
]
E = []
for label, needle in CHECKS:
    if needle not in s:
        E.append('缺失: ' + label + '  (期望出现: ' + needle[:60] + ')')

# 过时锚点：这些字符串一旦出现就是旧注入残留，必须清掉
STALE = [
    ('旧 404 指纹 URL', 'KPB + "gate/fingerprints.json"'),
    ('重复的 FPMAP 定义', 'FPMAP = json.loads(urllib.request.urlopen(KPB'),
]
for label, needle in STALE:
    if needle in s:
        E.append('过时残留: ' + label + '  (发现: ' + needle + ')')

ok = sum(1 for label, needle in CHECKS if needle in s)
print('build.yml 指纹闸门校验：%d/%d 项通过，%d 项问题' % (ok, len(CHECKS), len(E)))
for e in E:
    print('  X', e)
if E:
    sys.exit('闸门不完整或含过时锚点，请手动修正 build.yml（本脚本不会自动改写）')
print('OK: 指纹闸门完整且无过时锚点')
