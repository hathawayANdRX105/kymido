#!/usr/bin/env python3
"""把 Termux 的 proot 三件套（proot + libtalloc + libandroid-shmem）整理成 Android jniLibs。

为什么改名：
  Android 只从 nativeLibraryDir（/data/app/.../lib/arm64）exec，那是唯一对
  targetSdk >= 29 也合法的 exec 位置；而 jniLibs 里文件名必须以 `lib` 开头、`.so` 结尾
  （如 libkymido.so），AGP 才认。proot 的可执行文件和 loader 就按 AndCode 的方案
  借用这个命名空间打包，运行时从 nativeLibraryDir 直接 exec。

为什么 patch NEEDED：
  libtalloc 的 SONAME 随版本漂（libtalloc.so.2.3.1 / .2.6.0 ...），jniLibs 里必须叫
  `libtalloc.so`（以 .so 结尾），所以把 proot ELF 里的 `libtalloc.so.2` 字符串原地替换成
  `libtalloc.so` + NUL 填充（等长替换，不改 ELF 布局）。libandroid-shmem 本来就叫 .so，不用动。

用法: prepare_proot_jni.py --debs-dir <dir> --out <jniLibs/arm64-v8a>
输入是 termux 的三个 .deb：proot、libtalloc、libandroid-shmem。
"""
from __future__ import annotations

import argparse
import gzip
import lzma
import io
import os
import stat
import sys
import tarfile
from pathlib import Path

# proot 二进制 / loader 放成什么样（jniLibs 命名约束）。
PROOT_OUT = "libkymido_proot.so"
LOADER_OUT = "libkymido_proot_loader.so"
TALLOC_OUT = "libtalloc.so"
SHMEM_OUT = "libandroid-shmem.so"

# proot 的 ELF 里要改的 NEEDED 字符串。
NEEDED_PATCHES = {
    b"libtalloc.so.2": b"libtalloc.so",
}


def deb_payload(path: Path) -> bytes:
    """返回 data.tar.* 的原始字节（解压后的 tar）。"""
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
                try:
                    import zstandard  # type: ignore

                    return zstandard.ZstdDecompressor().decompress(body)
                except ImportError:
                    raise SystemExit("data.tar.zst 需要 zstandard")
            return body
    raise SystemExit(f"{path} 里没有 data.tar")


def patch_needed(path: Path) -> None:
    """原地等长替换 ELF 里的 NEEDED 字符串（改布局会破坏 ELF 校验，等长替换不会）。"""
    payload = path.read_bytes()
    changed = False
    for old, new in NEEDED_PATCHES.items():
        if new in payload and old not in payload:
            continue  # 已经补过
        # 只在 .dynstr 这类字符串区做替换；旧串带 NUL 结尾，替换后 NUL 对齐。
        idx = payload.find(old + b"\0")
        if idx < 0:
            continue
        payload = payload[:idx] + new + b"\0" * (len(old) - len(new) + 1) + payload[idx + len(old) + 1:]
        changed = True
    if changed:
        path.write_bytes(payload)


def extract_one(tar_bytes: bytes, member_suffix: str) -> bytes:
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as tar:
        for member in tar.getmembers():
            if member.name.endswith(member_suffix):
                fh = tar.extractfile(member)
                if fh is None:
                    raise SystemExit(f"{member.name} 不是普通文件")
                return fh.read()
    raise SystemExit(f"deb 里找不到 {member_suffix}")


def write_exec(path: Path, blob: bytes, executable: bool) -> None:
    path.write_bytes(blob)
    mode = 0o755 if executable else 0o644
    path.chmod(mode)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--debs-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()

    debs = {p.name: p for p in args.debs_dir.glob("*.deb")}
    def find(*prefixes: str) -> Path:
        for name, p in debs.items():
            if any(name.startswith(prefix) for prefix in prefixes):
                return p
        raise SystemExit(f"{args.debs_dir} 里没有 {prefixes} 的 .deb")

    proot_deb = find("proot")
    talloc_deb = find("libtalloc", "talloc")
    # pack_rootfs.py 存的叫 android-shmem.deb，Termux 包名是 libandroid-shmem。
    shmem_deb = find("android-shmem", "libandroid-shmem")

    args.out.mkdir(parents=True, exist_ok=True)

    # 1. proot 二进制 → libkymido_proot.so（可 exec）
    proot = extract_one(deb_payload(proot_deb), "/bin/proot")
    (args.out / PROOT_OUT).write_bytes(proot)
    (args.out / PROOT_OUT).chmod(0o755)
    patch_needed(args.out / PROOT_OUT)

    # 2. loader → libkymido_proot_loader.so（proot 用 PROOT_LOADER 指向它，也是静态二进制）
    loader = extract_one(deb_payload(proot_deb), "/libexec/proot/loader")
    (args.out / LOADER_OUT).write_bytes(loader)
    (args.out / LOADER_OUT).chmod(0o755)

    # 3. libtalloc → libtalloc.so
    talloc_tar = deb_payload(talloc_deb)
    talloc_blob = extract_one(talloc_tar, "/libtalloc.so")  # 不带版本号的 symlink 目标可能是版本化的
    # 找真正的实体文件（可能只有 libtalloc.so.2.6.0）：优先未压缩实体
    with tarfile.open(fileobj=io.BytesIO(talloc_tar)) as tar:
        members = [m for m in tar.getmembers() if "/libtalloc.so" in m.name and m.isfile()]
        if not members:
            raise SystemExit("libtalloc deb 里没有 .so 文件")
        # 取最大的那个（实体，不是符号链接）
        members.sort(key=lambda m: m.size, reverse=True)
        fh = tar.extractfile(members[0])
        talloc_blob = fh.read() if fh else b""
    (args.out / TALLOC_OUT).write_bytes(talloc_blob)

    # 4. libandroid-shmem → libandroid-shmem.so（本来就是这个名字）
    shmem_blob = extract_one(deb_payload(shmem_deb), "/libandroid-shmem.so")
    (args.out / SHMEM_OUT).write_bytes(shmem_blob)

    print(f"jniLibs → {args.out}")
    total = 0
    for f in sorted(args.out.iterdir()):
        size = f.stat().st_size
        total += size
        exec_bit = "exec" if os.access(f, os.X_OK) else "    "
        print(f"  {exec_bit} {f.name:36s} {size:>10,} B")
    print(f"  合计 {total:,} B ≈ {total / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
