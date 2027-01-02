#!/usr/bin/env bash
# 方案 A 的运行时打包（CI / linux-x86_64 一步到位）：
#   1. pack_rootfs.py 下载并 sha256 校验 pinned 制品（Alpine minirootfs + proot 三件套）
#   2. qemu-user-static + chroot 往 rootfs 里 apk add 工具（bash/git/ripgrep/curl/tar）
#   3. 打成 assets/runtime/rootfs.tgz + assets/runtime/VERSION
#   4. prepare_proot_jni.py 把 proot/loader/libtalloc/libandroid-shmem 放进 jniLibs/arm64-v8a
#
# qemu 只在构建期用；产物是普通 ELF，运行时由 jniLibs 的 proot 在手机上解释执行。
# 预算：解压 ~19-24MB（超 24MB 退出 1，APK 里 assets 会顶爆）。
#
# 用法: build-runtime-rootfs.sh <assets-runtime-dir> <jniLibs-arm64-v8a-dir>
set -euo pipefail

ASSETS_OUT="${1:?用法: build-runtime-rootfs.sh <assets/runtime> <jniLibs/arm64-v8a>}"
JNILIBS_OUT="${2:?缺少 jniLibs 输出目录}"
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="${RUNNER_TEMP:-/tmp}/kymido-rootfs"
mkdir -p "$WORK"

echo "========== 1) 打基础 rootfs（Alpine + proot 三件套，3.8MB）=========="
python3 "$HERE/pack_rootfs.py" --out "$WORK/base.tgz" --workdir "$WORK/dl"

echo "========== 2) 解出来 + qemu chroot apk add 工具 =========="
ROOTFS="$WORK/rootfs"
rm -rf "$ROOTFS" && mkdir -p "$ROOTFS"
tar -xzf "$WORK/base.tgz" -C "$ROOTFS"

# 新 runner 的 apt 索引可能过期，先 update。
# chroot 里先有 /dev/null（git 等工具硬要它），否则自检全挂。
sudo mkdir -p "$ROOTFS/dev"
sudo mknod -m 666 "$ROOTFS/dev/null" c 1 3 2>/dev/null || true
sudo mknod -m 666 "$ROOTFS/dev/zero" c 1 5 2>/dev/null || true

sudo apt-get update -qq >/dev/null
# ubuntu-24.04 起 qemu-user-static 改名 qemu-user-binfmt，逐个试到装上一个。
installed=""
for pkg in qemu-user-static qemu-user-binfmt qemu-user; do
    if sudo apt-get install -y -qq "$pkg" >/dev/null 2>&1; then
        installed="$pkg"
        break
    fi
done
if [ -z "$installed" ]; then
    echo "::error::装不到 qemu aarch64 模拟器（三个候选包都失败）"
    exit 1
fi
echo "  ✓ $installed"
# 二进制名随包变（qemu-aarch64-static / qemu-aarch64 / qemu-binfmt 的 wrapper）。
QEMU_BIN=""
for cand in qemu-aarch64-static qemu-aarch64 /usr/libexec/qemu-binfmt/aarch64-binfmt-P \
            /usr/bin/qemu-aarch64-static; do
    if [ -x "$cand" ] 2>/dev/null || command -v "$cand" >/dev/null 2>&1; then
        QEMU_BIN="$(command -v "$cand" 2>/dev/null || echo "$cand")"
        break
    fi
done
if [ -z "$QEMU_BIN" ]; then
    QEMU_BIN="$(dpkg -L qemu-user-binfmt 2>/dev/null | grep -E '/qemu-aarch64(-static)?$' | head -1)"
fi
if [ -z "$QEMU_BIN" ] || [ ! -x "$QEMU_BIN" ]; then
    echo "::error::找不到 qemu-aarch64（dpkg -L qemu-user-binfmt：$(dpkg -L qemu-user-binfmt 2>/dev/null | grep aarch64 | head -3 | tr '\n' ' ')）"
    exit 1
fi
echo "  ✓ qemu: $QEMU_BIN"
cp "$QEMU_BIN" "$ROOTFS/usr/bin/qemu-aarch64-static"
# binfmt_misc 必须在：chroot 里的 aarch64 ELF 要靠它转交 qemu。
if ! ls /proc/sys/fs/binfmt_misc/qemu-aarch64 >/dev/null 2>&1; then
    sudo systemctl restart systemd-binfmt 2>/dev/null || sudo service binfmt-support restart 2>/dev/null || true
    sleep 2
fi
ls /proc/sys/fs/binfmt_misc/ | grep -q qemu-aarch64 || {
    echo "::error::qemu-aarch64 binfmt 不可用（chroot 会 exec format error）"
    ls /proc/sys/fs/binfmt_misc/ || true
    exit 1
}
echo "  ✓ qemu-aarch64 binfmt 已注册"

# apk 要 DNS + 真实时区无关；bind 不了宿主 resolv 就写一份（构建期临时，打完删）。
sudo cp /etc/resolv.conf "$ROOTFS/etc/resolv.conf"

# 「基本 shell + 安装管理器 + 工具」19MB 版的清单：只加 busybox 没有的：
#   bash（git hook / 复杂脚本的 shell）、git（VCS）、ripgrep（搜索）。
# curl/tar/gzip/sed/awk/find 都由 busybox 顶（busybox wget 出站），实测能压到 ~20MB。
# 只装 git + ripgrep：bash 不装（Alpine 默认 /bin/sh 就是 busybox sh，git 不硬依赖 bash；
# bash+readline+ncurses 合计 1.6MB，普通脚本用 busybox sh 跑得动）。
# 体积纪律：装前先想 apk 的硬依赖链（git → libcurl → nghttp2/brotli/zstd/idn2/unistring ≈ 6MB
# 是省不掉的，除非放弃本地 git；curl/psl 可选依赖 apk 不会自动拉）。
sudo chroot "$ROOTFS" /sbin/apk update >/dev/null
sudo chroot "$ROOTFS" /sbin/apk add --no-cache --no-scripts \
    git ripgrep || {
    echo "::error::apk add 失败（chroot/qemu 环境问题）"
    exit 1
}

echo "--- 自检：工具在 guest 里跑得起来"
sudo chroot "$ROOTFS" /bin/sh -c \
    'export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
     echo "sh: $(/bin/sh -c echo OK)"
     echo "git: $(git --version)"
     echo "rg: $(rg --version | head -1)"
     echo "apk: $(apk info | wc -l) 包"' || {
    echo "::error::guest 自检失败"
    exit 1
}

echo "--- 瘦身：文档/man/缓存（运行时用不到）"
sudo rm -rf "$ROOTFS/usr/share/doc" "$ROOTFS/usr/share/man" "$ROOTFS/usr/share/info" \
           "$ROOTFS/usr/share/vim" "$ROOTFS/var/cache/apk"/* "$ROOTFS/tmp/"* 2>/dev/null || true
sudo find "$ROOTFS/usr" -name "*.a" -delete 2>/dev/null || true
sudo find "$ROOTFS/usr" -name "*.la" -delete 2>/dev/null || true

# bash 族：用 busybox sh 顶（git 不硬依赖 bash）。没装就不会有，兜底删一次。
sudo apk --root "$ROOTFS" del --no-scripts bash 2>/dev/null || true
sudo rm -f "$ROOTFS/bin/bash" "$ROOTFS/usr/bin/bash" 2>/dev/null || true

# git 的网络传输件：harness 只跑本地仓库（clone 走 apk/宿主），这三件 2.5MB 纯负重。
sudo rm -f "$ROOTFS/usr/libexec/git-core/git-http-push" \
           "$ROOTFS/usr/libexec/git-core/git-http-fetch" \
           "$ROOTFS/usr/libexec/git-core/git-remote-http" \
           "$ROOTFS/usr/libexec/git-core/git-sh-i18n--envsubst" \
           "$ROOTFS/usr/bin/git-shell" 2>/dev/null || true

# strip 全部 ELF（git 3MB / rg 3.1MB 的符号表占 30-40%）。用 runner 自带 NDK 的 llvm-strip。
STRIP_BIN=""
# workflow 把 NDK 路径导出成 ANDROID_NDK_HOME（见 Locate Android NDK 步骤）。
if [ -n "${ANDROID_NDK_HOME:-}" ] && [ -x "$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-strip" ]; then
    STRIP_BIN="$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-strip"
fi
if [ -n "$STRIP_BIN" ]; then
    echo "--- strip: $STRIP_BIN"
    sudo find "$ROOTFS" -type f -perm -u+x -exec file {} \; 2>/dev/null \
      | grep -F "ELF 64-bit LSB" | cut -d: -f1 \
      | xargs -r -I{} sudo "$STRIP_BIN" --strip-unneeded {} 2>/dev/null || true
else
    echo "::warning::没有 llvm-strip，跳过 strip"
fi

# 构建残骸：qemu、resolv、apk 缓存、tmp —— 运行时全不需要。
sudo rm -f "$ROOTFS/usr/bin/qemu-aarch64-static" "$ROOTFS/etc/resolv.conf"
sudo rm -rf "$ROOTFS/var/cache/apk/"* "$ROOTFS/tmp/"* 2>/dev/null || true
sudo chroot "$ROOTFS" /sbin/apk cache clean >/dev/null 2>&1 || true

echo "--- 大头在哪（决定删什么）"
sudo du -x --max-depth=2 "$ROOTFS" 2>/dev/null | sort -rn | head -16
sudo find "$ROOTFS" -type f -size +300k -printf '%s %p\n' 2>/dev/null | sort -rn | head -16

SIZE_MB=$(du -sm "$ROOTFS" | cut -f1)
echo "========== rootfs 解压后 ${SIZE_MB}MB =========="
if [ "$SIZE_MB" -gt 24 ]; then
    echo "::error::rootfs 超预算：${SIZE_MB}MB > 24MB（删掉用不上的工具）"
    exit 1
fi

echo "========== 3) 打 assets/runtime/rootfs.tgz =========="
sudo chown -R "$(id -u):$(id -g)" "$ROOTFS"
# 设备节点不打包：Java 解压器不认识 type '3'（字符设备），会直接抛异常中断解压；
# 而且 proot 启动时本来就会 -b /dev 绑宿主 /dev，guest 里这几个节点纯属多余。
sudo rm -f "$ROOTFS/dev/null" "$ROOTFS/dev/zero" 2>/dev/null || true
mkdir -p "$ASSETS_OUT"
tar -czf "$ASSETS_OUT/rootfs.tgz" -C "$ROOTFS" .
# VERSION：MainActivity 据此决定是否重解压（version 变了才解，避免每次启动重解 19MB）。
date -u +%Y%m%d-%H%M%S > "$ASSETS_OUT/VERSION"

# 完整性自证：解压入口数（文件+软链，不数目录，与 MainActivity.extractTgz 计数口径一致）。
# Java 侧解完对不上就不写就绪标记——把“解到一半静默停住”从最难查的 bug 变成启动日志一句话。
python3 - "$ASSETS_OUT/rootfs.tgz" "$ASSETS_OUT/rootfs.manifest" <<'PYM'
import sys, tarfile
src, dst = sys.argv[1], sys.argv[2]
n = 0
with tarfile.open(src) as t:
    for m in t:
        if m.isreg() or m.issym():
            n += 1
with open(dst, "w") as f:
    f.write(f"count={n}\n")
print(f"  rootfs.manifest: count={n}（文件+软链）")
PYM
ls -la "$ASSETS_OUT"
TGZ_KB=$(du -k "$ASSETS_OUT/rootfs.tgz" | cut -f1)
echo "========== 体积账（用户装机看到的） =========="
echo "  APK 下载增量 ≈ rootfs.tgz  = ${TGZ_KB} KB ≈ $(( (TGZ_KB + 512) / 1024 ))MB（assets 再被 APK 压一层，tgz 是 gzip 几乎无收益）"
echo "  安装后 data 占用 = ${SIZE_MB}MB（files/runtime/rootfs 解压后）"
echo "  proot jniLibs ≈ 378KB（随 .so 装进 /data/app，不算私有 data）"

echo "========== 4) proot 三件套 → jniLibs =========="
python3 "$HERE/prepare_proot_jni.py" \
    --debs-dir "$WORK/dl" \
    --out "$JNILIBS_OUT"

echo "========== 完成 =========="
