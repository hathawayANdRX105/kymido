#!/usr/bin/env python3
"""把方案 A 的运行时打包成 APK assets/runtime/rootfs.tgz。

内容 = Alpine minirootfs（shell + apk 安装管理器 + git 等工具）
     + proot 三件套（bin/proot、loader、libtalloc、libandroid-shmem 也进 rootfs，
       这样 guest 里的 proot 走 guest 自己的库；proot 本体从 host nativeLibraryDir exec）。

CI (linux-x86_64) 跑：下载 pinned 制品 → 解 .deb → 收成一个 tgz。
不 chroot、不 qemu（apk 装包在 CI 里用 chroot 版另做；本脚本只做离线打包，
基本 shell + apk 自带，工具按需 apk add）。

符号链接：tgz 里保留为**相对**链接（如 bin/sh -> busybox），Java 解压时用
Files.createSymbolicLink 原样建——Android 的 data 分区支持符号链接。

用法: pack_rootfs.py --out <rootfs.tgz> [--workdir DIR]
"""
from __future__ import annotations

import argparse
import gzip
import io
import lzma
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

ALPINE_VER = "3.21.9"
ALPINE_BASE = f"https://dl-cdn.alpinelinux.org/alpine/v3.21/releases/aarch64"
ALPINE_TGZ = f"alpine-minirootfs-{ALPINE_VER}-aarch64.tar.gz"

TERMUX_POOL = "https://packages.termux.dev/apt/termux-main/pool/main"
# pinned sha256（防上游换包；改版本必须同步改这里）
DEBS = {
    "proot.deb": {
        "url": f"{TERMUX_POOL}/p/proot/proot_5.1.107.107_aarch64.deb",
        "sha256": "5436ecca1fa271ec1dfb8e48dd5df9bd2a6eba4e29c7f5066a07bddc7906beb3",
    },
    "libtalloc.deb": {
        "url": f"{TERMUX_POOL}/libt/libtalloc/libtalloc_2.6.0_aarch64.deb",
        "sha256": "9e1a28ccd53d96cf3f45ee51275f006f642cada4ee551dc38a1a96d4978d753d",
    },
    "android-shmem.deb": {
        "url": f"{TERMUX_POOL}/liba/libandroid-shmem/libandroid-shmem_0.7_aarch64.deb",
        "sha256": "0da3a24d558b93c92bcf8d611e0826a99ff96e396b148e6cdf33b47c47c57ff6",
    },
}


def fetch(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        return
    print(f"  ↓ {url}", flush=True)
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "kymido-pack/1"})
            with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as out:
                shutil.copyfileobj(resp, out)
            return
        except Exception as exc:  # noqa: BLE001
            if attempt == 2:
                raise SystemExit(f"下载失败 {url}: {exc}") from exc
    raise SystemExit(f"下载失败 {url}")


def deb_data_tar(path: Path) -> bytes:
    """返回 .deb 里 data.tar.* 的内容（解压后的 tar 字节）。"""
    data = path.read_bytes()
    if data[:8] != b"!<arch>\n":
        raise SystemExit(f"{path} 不是 ar 归档")
    off = 8
    while off < len(data):
        header = data[off : off + 60]
        name = header[0:16].decode("ascii", "replace").strip().rstrip("/")
        size = int(header[48:58].decode("ascii", "replace").strip())
        body = data[off + 60 : off + 60 + size]
        off += 60 + size + (size % 2)
        if name.startswith("data.tar"):
            if name.endswith(".xz"):
                return lzma.decompress(body)
            if name.endswith(".gz"):
                return gzip.decompress(body)
            if name.endswith(".zst"):
                import zstandard  # type: ignore

                return zstandard.ZstdDecompressor().decompress(body)
            return body
    raise SystemExit(f"{path}: 无 data.tar")


def _rewrite_link(m: tarfile.TarInfo) -> None:
    """绝对符号链接改相对链接：tgz 里保留，Java 侧用 createSymbolicLink 原样建。"""
    if m.issym() and m.linkname.startswith("/"):
        here = os.path.dirname(m.name)
        try:
            m.linkname = os.path.relpath(m.linkname.lstrip("/"), here or ".")
        except ValueError:
            pass  # 无解就保持原样


def stream_alpine(src_tgz: Path, out: tarfile.TarFile) -> None:
    """Alpine minirootfs 原样拷进输出（改写绝对符号链接为相对）。"""
    with tarfile.open(src_tgz) as src:
        for m in src.getmembers():
            _rewrite_link(m)
            if m.isreg():
                fh = src.extractfile(m)
                out.addfile(m, fh if fh is not None else io.BytesIO(b""))
            else:
                out.addfile(m)


DEB_KEEP_SUFFIX = (
    "/bin/proot",
    "/libexec/proot/loader",
    "/libtalloc.so",
    "/libandroid-shmem.so",
)


def stream_deb(tar_bytes: bytes, out: tarfile.TarFile) -> None:
    """termux .deb 的 data.tar 里只留 proot/loader/libtalloc/libandroid-shmem，路径重写成 guest 内。"""
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as src:
        for m in src.getmembers():
            if not m.isfile() or not any(m.name.endswith(p) for p in DEB_KEEP_SUFFIX):
                continue
            tail = m.name.split("/usr/", 1)
            if len(tail) != 2:
                continue
            m.name = "usr/" + tail[1]  # bin/proot、libexec/proot/loader、lib/libtalloc.so
            fh = src.extractfile(m)
            out.addfile(m, fh if fh is not None else io.BytesIO(b""))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--workdir", type=Path, default=Path("/tmp/kymido-rootfs-pack"))
    ap.add_argument("--with-tools", action="store_true",
                    help="CI + chroot 版：把 git/ripgrep/bash/curl 等也塞进去（~19MB）")
    args = ap.parse_args()
    work: Path = args.workdir
    work.mkdir(parents=True, exist_ok=True)

    print("== 下载 pinned 制品", flush=True)
    alpine_tgz = work / ALPINE_TGZ
    fetch(f"{ALPINE_BASE}/{ALPINE_TGZ}", alpine_tgz)
    fetch(f"{ALPINE_BASE}/{ALPINE_TGZ}.sha256", work / "alpine.sha256")
    # 校验官方 sha256
    want = (work / "alpine.sha256").read_text().split()[0]
    import hashlib

    got = hashlib.sha256(alpine_tgz.read_bytes()).hexdigest()
    if got != want:
        raise SystemExit(f"alpine sha256 不匹配: want={want} got={got}")
    print(f"  ✓ alpine sha256 {got[:16]}…")

    for name, meta in DEBS.items():
        dest = work / name
        fetch(meta["url"], dest)
        got = hashlib.sha256(dest.read_bytes()).hexdigest()
        if got != meta["sha256"]:
            raise SystemExit(f"{name} sha256 不匹配: want={meta['sha256']} got={got}")
        print(f"  ✓ {name} {got[:16]}…")

    # 1~3 三个来源流式写进同一个 tgz（不整包驻留内存）。
    args.out.parent.mkdir(parents=True, exist_ok=True)
    print(f"== 写 {args.out}", flush=True)
    with tarfile.open(args.out, "w:gz", format=tarfile.GNU_FORMAT) as out:
        print("  - Alpine minirootfs", flush=True)
        stream_alpine(alpine_tgz, out)
        for name in ("proot.deb", "libtalloc.deb", "android-shmem.deb"):
            print(f"  - {name}", flush=True)
            stream_deb(deb_data_tar(work / name), out)
        if args.with_tools:
            pre = work / "tools.tgz"
            if not pre.exists():
                raise SystemExit("--with-tools 需要先由 CI 用 chroot + apk 打好 tools.tgz")
            with tarfile.open(pre) as src:
                for m in src.getmembers():
                    _rewrite_link(m)
                    if m.isreg():
                        fh = src.extractfile(m)
                        out.addfile(m, fh if fh is not None else io.BytesIO(b""))
                    else:
                        out.addfile(m)

    size = args.out.stat().st_size
    print(f"✓ {args.out}  {size:,} B ≈ {size / 1024 / 1024:.1f} MB")
    if size > 26 * 1024 * 1024:
        print("警告：超过 26MB 预算（APK 里 assets 不压缩会顶爆）", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
