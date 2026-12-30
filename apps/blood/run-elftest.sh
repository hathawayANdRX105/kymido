#!/bin/bash
# 在手机 Termux 里跑：静态提取 APK 里的 libkymido.so 并执行它。
#
# 目的：绕开 Android 安装器/加载器，直接验证 Blood 编出的 aarch64 ELF 能不能在这台
# vivo（Android 16）上跑。能跑通，就说明「Blood 后端 + APK 壳」这条路通；跑不通，
# 报错会指出缺哪个符号/什么 ABI 问题。
#
# 依赖：aarch64 的 Termux 上有 unzip/tar、以及一个能加载 glibc ELF 的 loader。
# 本脚本自带 glibc 雏形：从 Bash 替换的方式见下方 GLIBC 段落。
set -u

APK=${1:-$HOME/storage/downloads/kymido-blood.apk}
WORK=${WORK:-$HOME/.kymido-elftest}
GLIBC_TAR=${GLIBC_TAR:-$HOME/storage/downloads/glibc.aarch64.tar.xz}

echo "== APK: $APK"
if [ ! -f "$APK" ]; then
	echo "找不到 APK。先让 Pi 把 kymido-blood.apk 放进 Download，或传路径。" >&2
	exit 1
fi

rm -rf "$WORK"
mkdir -p "$WORK"
unzip -o -q "$APK" "lib/arm64-v8a/*" -d "$WORK"
ls -la "$WORK/lib/arm64-v8a" 2>/dev/null || { echo "APK 里没有 lib/arm64-v8a" >&2; exit 1; }

SO=$(ls "$WORK"/lib/arm64-v8a/libkymido.so 2>/dev/null | head -1)
if [ -z "$SO" ]; then
	echo "没有 libkymido.so" >&2
	exit 1
fi
cp "$SO" "$WORK/libkymido.so"
echo "== libkymido.so $(stat -c%s "$WORK/libkymido.so") 字节"

# glibc 根：termux-glibc 仓库的包解到这里（只解一次）
GLIBC=$WORK/glibc
if [ ! -x "$GLIBC/usr/lib/libc.so.6" ] && [ ! -e "$GLIBC/lib/ld-linux-aarch64.so.1" ]; then
	if [ -f "$GLIBC_TAR" ]; then
		mkdir -p "$GLIBC"
		echo "== 解 glibc：$GLIBC_TAR"
		tar -xJf "$GLIBC_TAR" -C "$GLIBC" 2>/dev/null || tar -xf "$GLIBC_TAR" -C "$GLIBC"
	else
		echo "缺 glibc 根：把 termux-glibc 的 glibc 包放到 $GLIBC_TAR（或设置 GLIBC_TAR）" >&2
		echo "下载：https://packages-cf.termux.dev/apt/termux-glibc/pool/main/g/glibc/" >&2
		exit 2
	fi
fi

LD=$(ls "$GLIBC"/lib/ld-linux-aarch64.so.1 "$GLIBC"/usr/lib/ld-linux-aarch64.so.1 "$GLIBC"/data/data/com.termux/files/usr/glibc/lib/ld-linux-aarch64.so.1 2>/dev/null | head -1)
if [ -z "$LD" ]; then
	echo "glibc 里找不到 ld-linux-aarch64.so.1" >&2
	find "$GLIBC" -name 'ld-linux*' 2>/dev/null | head -5 >&2
	exit 2
fi
echo "== loader: $LD"

# 数据目录与前端
export KYMIDO_DATA_DIR=$WORK/data
export KYMIDO_LISTEN=127.0.0.1:3123
export KYMIDO_WEB_ROOT=$WORK/web
mkdir -p "$KYMIDO_DATA_DIR"
unzip -o -q "$APK" "assets/web/*" -d "$WORK/assets" 2>/dev/null
if [ -d "$WORK/assets/assets/web" ]; then
	cp -R "$WORK/assets/assets/web" "$WORK/web"
fi

echo "== 跑 8 秒，然后请求 /healthz"
"$LD" --library-path "$GLIBC/lib:$GLIBC/usr/lib:$GLIBC/data/data/com.termux/files/usr/glibc/lib:$WORK/lib/arm64-v8a" \
	"$WORK/lib/arm64-v8a/libkymido.so" --elf-run &
PID=$!
sleep 3
if command -v curl >/dev/null 2>&1; then
	curl -s --max-time 3 "http://127.0.0.1:3123/healthz" && echo
else
	wget -qO- --timeout=3 "http://127.0.0.1:3123/healthz" && echo
fi
sleep 5
kill $PID 2>/dev/null
wait $PID 2>/dev/null
echo "== 结束"
