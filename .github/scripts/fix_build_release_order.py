#!/usr/bin/env python3
"""把 build.yml 的 release job 改成「先 checkout 再 download-artifact」。

原因：actions/checkout 的 clean 会删掉工作区里未跟踪的 rel/ 目录，
若先 download-artifact 再 checkout，release 步骤就会 "nothing downloaded"（v41/v42 空 release）。
本脚本幂等：已改过则直接退出 0。
"""
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else ".github/workflows/build.yml"
MARK = "# checkout 必须在 download-artifact 之前"

OLD_A = """  release:
    needs: build
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/download-artifact@v4
        with:
          path: rel
          merge-multiple: true
      - name: Check every target produced firmware
"""

NEW_A = """  release:
    needs: build
    runs-on: ubuntu-24.04
    permissions:
      contents: write
    steps:
      # checkout 必须在 download-artifact 之前：checkout 的 clean 会清掉工作区里
      # 未跟踪的文件，若先下载到 rel/ 再 checkout，rel/ 会被删掉（v41/v42 空 release 的根因）
      - uses: actions/checkout@v4
        with:
          sparse-checkout: .github
      - uses: actions/download-artifact@v4
        with:
          path: rel
          merge-multiple: true
      - name: Check every target produced firmware
"""

OLD_B = """      - uses: actions/checkout@v4
        with:
          sparse-checkout: .github
      - name: Publish release
"""

NEW_B = """      - name: Publish release
"""

OLD_C = """            --notes-file .github/release-notes.md"""

NEW_C = """            --notes-file .github/release-notes.md \\
            --clobber"""


def main():
    s = open(PATH, encoding="utf-8").read()
    if MARK in s:
        print("already patched, skip")
        return 0
    for old, new in ((OLD_A, NEW_A), (OLD_B, NEW_B), (OLD_C, NEW_C)):
        if s.count(old) != 1:
            raise SystemExit("anchor not found or ambiguous: %r" % old[:40])
        s = s.replace(old, new)
    open(PATH, "w", encoding="utf-8").write(s)
    print("patched", PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
