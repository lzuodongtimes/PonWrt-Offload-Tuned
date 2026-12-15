#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""粘贴即解：直接运行，粘一条密文回车就出一行明文。

    python3 tools/bell-supass/paste.py

粘整行 <SuPassword ... v="..."> 也行，会自动取引号里的内容。空行退出。
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from supass import decrypt  # noqa: E402


def main():
    print("粘贴密文后回车即可；空行退出。整行 XML 也能直接粘。\n")
    for line in sys.stdin:
        s = line.strip()
        if not s:
            break
        m = re.search(r'v="([^"]+)"', s)
        if m:
            s = m.group(1)
        try:
            print(decrypt(s))
        except Exception as exc:
            print("解不出来：%s" % exc)


if __name__ == "__main__":
    main()
