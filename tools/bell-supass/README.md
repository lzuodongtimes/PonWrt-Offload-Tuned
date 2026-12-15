# 贝尔（Nokia / Alcatel-Lucent）光猫配置项解密

`dumpdatamodel.cgi` 里 `ealgo="ab"` 的字段（典型如 `SuPassword`，即 root 密码）是 **AES-256-CBC 加密后再 base64** 的结果，密钥与 IV 为固件内固定常量。

这个脚本用**纯 Python 标准库**实现 AES，不依赖 pycryptodome / cryptography，下下来就能跑，全程离线，不会向任何服务器发数据。

## 四个入口

| 入口 | 怎么用 | 适合 |
| --- | --- | --- |
| 在线网页 | 打开 https://lzuodongtimes.github.io/PonWrt-Offload-Tuned/ | 最省事，手机也行 |
| 本地网页 | 双击 `decode.html` | 不想联网 |
| 粘贴模式 | `python3 paste.py` | 有 Python，不想敲参数 |
| 命令行 | `python3 supass.py -d "密文"` | 脚本里调用、批量处理 |

## 用法

```sh
# 解密单条密文（SuPassword、宽带密码等均可）
python3 supass.py -d "22u6zmz4ygRP+o1jYHyVow=="

# 从 dumpdatamodel.cgi 保存的网页里直接扫出 SuPassword / Password / UserName
python3 supass.py -f dumpdatamodel.html

# 反向加密（改完配置要回写时用）
python3 supass.py -e "aDm8H%MdA"
```

Windows 下把 `python3` 换成 `python` 即可。

## 只粘密文：paste.py

```sh
python3 paste.py
```

进去后直接粘密文回车，粘一条出一行；粘整行 `<SuPassword ml="64" v="...">` 也行（会自动取引号里的内容），空行退出。

Codespaces 里 devcontainer 已配好别名，直接敲 `supass` 就能进粘贴模式。

## 在线网页（GitHub Pages）

直接打开：

> https://lzuodongtimes.github.io/PonWrt-Offload-Tuned/

把密文粘进文本框，点「解密」即可。支持多行、自动剔除 `v="..."` 外壳。

- 页面由本仓 `tools/bell-supass/decode.html` 通过 GitHub Pages 直发，没有后端
- 用浏览器自带的 WebCrypto，**全部本地计算**，不联网、不上传
- 手机上也能用；出问题可回退到本地文件版

## 本地网页：decode.html

下载 [`decode.html`](decode.html) 后双击用浏览器打开，功能与在线版完全一样。单文件无外部依赖，可拷到断网机器上用。

网页版与 Python 版用同一套算法常量，结果逐条一致。

## 不装 Python：Actions 表单（需仓库私有）

仓库转成私有后，去 Actions 跑「【工具】解密 SuPassword」，`cipher` 输入框里只填密文（整行 `<SuPassword ... v="...">` 粘进来也认），结果在 run 的 Summary 里。

> 公开仓库不要用 Actions 解：run 日志对所有访问者可见，等于把密码贴在公开网页上。那个工作流第一步就硬校验仓库必须为私有，公开仓会直接失败退出。

## 在浏览器里解（Codespaces）

本仓带了 `.devcontainer/devcontainer.json`，Codespaces 开箱就能用：

1. 仓库页右上 **Code** → **Codespaces** → **Create codespace on main**
2. 等半分钟左右，底部终端就绪（启动时会自动跑一次自检，打印出 `admin`）
3. 直接敲 `supass`（已配别名），或执行：

```sh
python3 tools/bell-supass/supass.py -d "22u6zmz4ygRP+o1jYHyVow=="
```

4. 用完点左下 **Codespaces: Stop**，别让它空转（免费账号每月 60 核时）

Codespaces 是你账号下的私有云机器，输出不进仓库、不进 Actions 日志，**公开仓库也能安全用**。

## 参数

| 参数 | 作用 |
| --- | --- |
| `-d <密文>` | base64 解码 → AES-256-CBC 解密 → 去 PKCS#7 padding |
| `-e <明文>` | 反向：PKCS#7 padding → AES 加密 → base64 |
| `-f <文件>` | 从保存的 `dumpdatamodel.cgi` 页面里批量提取并解密字段 |

## 正确性验证

脚本提交前跑过三项交叉校验，均通过：

1. **FIPS-197 官方向量**：AES-256，key `00..1f`，明文 `00112233445566778899aabbccddeeff` → 密文 `8ea2b7ca516745bfeafc49904b496089` ✔
2. **公开样本**：`OYdLWUVDdKQTPaCIeTqniA==` → `admin`；反过来 `encrypt("admin")` 也正好得到这个串 ✔
3. **加解密自洽**：`aDm8H%MdA`、`nE7jA%5m`、`CMCCAdmin`、`root` 多组往返均一致 ✔

网页版用 Node 的 WebCrypto 跑了同样五组样本，且密钥常量与 Python 版逐字比对一致，上线后用浏览器实测整行粘贴能解出 `shzpRKRFj2mx`。

## 与上游的关系

算法与密钥常量来自 [`thedroidgeek/nokia-router-cfg-tool.py`](https://gist.github.com/thedroidgeek/80c379aa43b71015d71da130f85a435a)（MIT），原始用途是解包/回包光猫的 `config.cfg`。本脚本只取了其中「单条密文解密」这一部分，并用标准库重写了 AES，目的是去掉 `pycryptodome` 依赖；如果需要解包整个 `config.cfg`（zlib + CRC32 整包格式），请直接用上游完整脚本。

## 说明

- 不包含也不依赖任何 exe。网上流传的「贝尔解密密文」工具是同一个算法的图形界面封装，行为无法审计，不建议再分发。
- 仅用于你自己拥有或已获授权的设备。拿到 root 密码后修改配置属刷机前置操作，风险自负。
- 如果是光猫固件自带的 Web 后台导出的配置，里面可能包含宽带账号、WiFi 密码等敏感信息，别传到公开地方。
