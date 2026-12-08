#!/usr/bin/env python3
"""把补丁指纹闸门注入 build.yml。

只做三处插入，每处都先 assert 锚点唯一，锚点变了就失败，不偷偷改。
用法：python3 .github/gate/apply_gate.py [build.yml 路径]
"""
import io
import sys

import yaml

P = sys.argv[1] if len(sys.argv) > 1 else '.github/workflows/build.yml'
s = io.open(P, encoding='utf-8').read()

A1 = '          KP = [(m["name"], m["name"] + ".b64", m["sha256"]) for m in man]\n'
B1 = A1 + (
    '          # #41 之后的硬闸门：每条清单补丁必须有一个"只可能由它引入"的整行指纹，\n'
    '          # 且这个指纹必须真的出现在编译用的内核源码里。清单加了补丁却忘了指纹\n'
    '          # 就直接失败，杜绝"投了但没落地 / 落地到错误位置"这类静默半成品。\n'
    '          FPFILE = os.path.join(WS, ".gate-fp.txt")\n'
    '          FPMAP = json.loads(urllib.request.urlopen(KPB + "gate/fingerprints.json", timeout=40).read())\n'
)

A2 = '              for n, _ in kp:\n                  assert n in files, "补丁没落下: " + n\n'
B2 = A2 + (
    '              # 指纹清单必须与本轮清单一一对应：少一条就等于有一条补丁没有验收手段\n'
    '              missing_fp = [n for n, _, _ in KP if n not in FPMAP]\n'
    '              extra_fp = [n for n in FPMAP if n not in dict((x[0], 1) for x in KP)]\n'
    '              if missing_fp or extra_fp:\n'
    '                  sys.exit("指纹清单与 manifest 不一致: 缺 %s 多 %s" % (missing_fp, extra_fp))\n'
    '              io.open(FPFILE, "w", encoding="utf-8").write(\n'
    '                  "\\n".join(FPMAP[n] for n in sorted(FPMAP)) + "\\n")\n'
    '              print("patch fingerprints: %d" % len(FPMAP), flush=True)\n'
)

A3 = '              \'[ -f /tmp/pw/target/linux/airoha/patches-6.18/984-ppe-foe-reserved.patch ] || { echo "::error::no 984 patch"; exit 1; }\',\n'
B3 = A3 + (
    '              # 逐条指纹落实到编译树：这是"补丁投了但没真正进内核"的硬证据\n'
    '              \'[ -s "\' + FPFILE + \'" ] || { echo "::error::no fingerprint file"; exit 1; }\',\n'
    '              \'M=""; while IFS= read -r l; do [ -n "$l" ] || continue; \'\n'
    '              \'grep -rqF -- "$l" "$K/drivers/net/ethernet/airoha" "$K/net/bridge" "$K/net/netfilter" \'\n'
    '              \'|| M="$M|$l"; done < "\' + FPFILE + \'"\',\n'
    '              \'[ -z "$M" ] || { echo "::error::patch fingerprint missing in kernel source:$M"; exit 1; }\',\n'
)

for a, b, tag in ((A1, B1, 'FPFILE'), (A2, B2, 'manifest-check'), (A3, B3, 'CHK')):
    if b in s:
        print('skip %s: already applied' % tag)
        continue
    if s.count(a) != 1:
        sys.exit('锚点不唯一/缺失: %s (count=%d)' % (tag, s.count(a)))
    s = s.replace(a, b, 1)
    print('inserted %s' % tag)

io.open(P, 'w', encoding='utf-8').write(s)
yaml.safe_load(s)
print('yaml ok, %d bytes' % len(s))
