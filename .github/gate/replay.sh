#!/bin/bash
# 本地闸门：按 OpenWrt 真实顺序重放内核补丁，不靠刷机验证。
#   用法： bash .github/gate/replay.sh <ponwrt源码目录> <linux源码目录> <本仓解出的补丁目录>
# 顺序（include/quilt.mk + target.mk）：generic/backport -> generic/pending
#   -> generic/hack -> target/linux/<board>/patches-<ver>
set -u
PW=${1:?ponwrt dir}
K=${2:?linux dir}
LOCAL=${3:?local patches dir}
STAGE=${STAGE:-/tmp/gate}
mkdir -p "$STAGE/target"
rm -f "$STAGE"/target/*.patch
cp "$PW"/target/linux/airoha/patches-6.18/*.patch "$STAGE/target/" 2>/dev/null
cp "$LOCAL"/*.patch "$STAGE/target/" 2>/dev/null
ok=0; bad=0; fz=0
run_dir() {
  local tag=$1 dir=$2
  for f in $(ls "$dir" 2>/dev/null | sort); do
    case "$f" in *.patch) ;; *) continue;; esac
    out=$(patch -f -p1 -d "$K" -i "$dir/$f" 2>&1); rc=$?
    if [ $rc -ne 0 ]; then
      bad=$((bad+1)); echo "FAIL [$tag] $f"; echo "$out" | tail -5
    else
      ok=$((ok+1))
      if echo "$out" | grep -qi 'with fuzz'; then fz=$((fz+1)); echo "FUZZ [$tag] $f"; echo "$out" | grep -i 'with fuzz';
      elif echo "$out" | grep -qi 'offset'; then echo "OFFSET [$tag] $f"; echo "$out" | grep -i 'offset'; fi
    fi
  done
}
run_dir BACKPORT "$PW/target/linux/generic/backport-$(ls "$PW/target/linux/generic" | sed -n 's/^backport-\(.*\)$/\1/p' | head -1)"
run_dir PENDING  "$PW/target/linux/generic/pending-$(ls "$PW/target/linux/generic" | sed -n 's/^pending-\(.*\)$/\1/p' | head -1)"
run_dir HACK     "$PW/target/linux/generic/hack-$(ls "$PW/target/linux/generic" | sed -n 's/^hack-\(.*\)$/\1/p' | head -1)"
run_dir TARGET   "$STAGE/target"
echo "OK=$ok FAIL=$bad FUZZ=$fz"
[ $bad -eq 0 ] || exit 1
