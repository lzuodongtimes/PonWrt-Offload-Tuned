#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Nokia/Alcatel-Lucent（贝尔）光猫配置项解密工具 —— 纯标准库实现，零依赖。

原理：dumpdatamodel.cgi 里 ealgo="ab" 的字段（如 SuPassword）是
AES-256-CBC 加密后再 base64 的结果，密钥与 IV 为固件内的固定常量。

用法：
    python3 supass.py -d "22u6zmz4ygRP+o1jYHyVow=="   # 解密单条密文
    python3 supass.py -e "aDm8H%MdA"                  # 反向加密（回写用）
    python3 supass.py -f dumpdatamodel.html           # 从配置文件里揪出 SuPassword
"""

import base64
import re
import sys

KEY = bytes.fromhex("3DA373D7DC822E2A470DEC37896E80D72C49B31629DDC997354B840391779EA4")
IV = bytes.fromhex("D0E6DCCDA74A00DF760FC08511CB05EA")
RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40]


def _xtime(a):
    a <<= 1
    return (a ^ 0x1B) & 0xFF if a & 0x100 else a & 0xFF


def _gmul(a, b):
    p = 0
    while b:
        if b & 1:
            p ^= a
        a = _xtime(a)
        b >>= 1
    return p


def _gpow(a, n):
    r = 1
    while n:
        if n & 1:
            r = _gmul(r, a)
        a = _gmul(a, a)
        n >>= 1
    return r


def _rotl8(x, s):
    return ((x << s) | (x >> (8 - s))) & 0xFF


def _build_sbox():
    inv = [0] * 256
    for x in range(1, 256):
        inv[x] = _gpow(x, 254)
    out = []
    for x in range(256):
        b = inv[x]
        out.append(b ^ _rotl8(b, 1) ^ _rotl8(b, 2) ^ _rotl8(b, 3) ^ _rotl8(b, 4) ^ 0x63)
    return out


SBOX = _build_sbox()
INV_SBOX = [0] * 256
for _i, _v in enumerate(SBOX):
    INV_SBOX[_v] = _i


def _expand_key(key):
    """标准 AES 密钥扩展（Nk=8, Nr=14）。返回 (轮密钥字表, 轮数)。"""
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [SBOX[b] for b in t]
            t[0] ^= RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr


_W, _NR = _expand_key(KEY)


def _add_round_key(s, rnd):
    for c in range(4):
        k = _W[rnd * 4 + c]
        for r in range(4):
            s[r + 4 * c] ^= k[r]


def _inv_shift_rows(s):
    out = s[:]
    for r in range(1, 4):
        for c in range(4):
            out[r + 4 * c] = s[r + 4 * ((c - r) % 4)]
    return out


def _inv_mix_columns(s):
    out = s[:]
    for c in range(4):
        a = s[4 * c:4 * c + 4]
        out[4 * c + 0] = _gmul(a[0], 14) ^ _gmul(a[1], 11) ^ _gmul(a[2], 13) ^ _gmul(a[3], 9)
        out[4 * c + 1] = _gmul(a[0], 9) ^ _gmul(a[1], 14) ^ _gmul(a[2], 11) ^ _gmul(a[3], 13)
        out[4 * c + 2] = _gmul(a[0], 13) ^ _gmul(a[1], 9) ^ _gmul(a[2], 14) ^ _gmul(a[3], 11)
        out[4 * c + 3] = _gmul(a[0], 11) ^ _gmul(a[1], 13) ^ _gmul(a[2], 9) ^ _gmul(a[3], 14)
    return out


def _decrypt_block(block):
    s = list(block)
    _add_round_key(s, _NR)
    for rnd in range(_NR - 1, 0, -1):
        s = _inv_shift_rows(s)
        s = [INV_SBOX[b] for b in s]
        _add_round_key(s, rnd)
        s = _inv_mix_columns(s)
    s = _inv_shift_rows(s)
    s = [INV_SBOX[b] for b in s]
    _add_round_key(s, 0)
    return bytes(s)


def _encrypt_block(block):
    s = list(block)
    _add_round_key(s, 0)
    for rnd in range(1, _NR):
        s = [SBOX[b] for b in s]
        out = s[:]
        for r in range(1, 4):
            for c in range(4):
                out[r + 4 * c] = s[r + 4 * ((c + r) % 4)]
        s = out
        out = s[:]
        for c in range(4):
            a = s[4 * c:4 * c + 4]
            out[4 * c + 0] = _gmul(a[0], 2) ^ _gmul(a[1], 3) ^ a[2] ^ a[3]
            out[4 * c + 1] = a[0] ^ _gmul(a[1], 2) ^ _gmul(a[2], 3) ^ a[3]
            out[4 * c + 2] = a[0] ^ a[1] ^ _gmul(a[2], 2) ^ _gmul(a[3], 3)
            out[4 * c + 3] = _gmul(a[0], 3) ^ a[1] ^ a[2] ^ _gmul(a[3], 2)
        s = out
        _add_round_key(s, rnd)
    s = [SBOX[b] for b in s]
    out = s[:]
    for r in range(1, 4):
        for c in range(4):
            out[r + 4 * c] = s[r + 4 * ((c + r) % 4)]
    s = out
    _add_round_key(s, _NR)
    return bytes(s)


def cbc_decrypt(data, iv=IV):
    if len(data) % 16:
        raise ValueError("密文长度必须是 16 的整数倍")
    prev, out = iv, bytearray()
    for i in range(0, len(data), 16):
        blk = data[i:i + 16]
        dec = _decrypt_block(blk)
        out += bytes(a ^ b for a, b in zip(dec, prev))
        prev = blk
    pad = out[-1]
    if 1 <= pad <= 16:
        out = out[:-pad]
    return bytes(out)


def cbc_encrypt(data, iv=IV):
    pad = 16 - (len(data) % 16)
    data = data + bytes([pad]) * pad
    prev, out = iv, bytearray()
    for i in range(0, len(data), 16):
        blk = bytes(a ^ b for a, b in zip(data[i:i + 16], prev))
        enc = _encrypt_block(blk)
        out += enc
        prev = enc
    return bytes(out)


def decrypt(s):
    raw = cbc_decrypt(base64.b64decode(s.strip()))
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def encrypt(s):
    return base64.b64encode(cbc_encrypt(s.encode())).decode()


def scan(path):
    """从 dumpdatamodel.cgi 保存的文本里找出 SuPassword 等加密字段。"""
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        text = f.read()
    keys = re.findall(r'<(SuPassword|Password|UserName)\b[^>]*v="([^"]*)"', text)
    if keys:
        for name, val in keys:
            try:
                plain = decrypt(val)
            except Exception:
                continue
            print("%-14s %s  ->  %s" % (name, val, plain))
        return
    found = set(re.findall(r'v="([A-Za-z0-9+/]{16,}={0,2})"', text))
    if not found:
        print('没找到 v="..." 形式的加密字段，请确认文件是 dumpdatamodel.cgi 的保存结果')
        return
    for val in sorted(found):
        try:
            print("%s  ->  %s" % (val, decrypt(val)))
        except Exception:
            pass


def main(argv):
    if len(argv) == 3 and argv[1] == "-d":
        print(decrypt(argv[2]))
    elif len(argv) == 3 and argv[1] == "-e":
        print(encrypt(argv[2]))
    elif len(argv) == 3 and argv[1] == "-f":
        scan(argv[2])
    else:
        print(__doc__.strip())


if __name__ == "__main__":
    main(sys.argv)
