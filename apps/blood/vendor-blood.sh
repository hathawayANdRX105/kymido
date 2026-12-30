#!/usr/bin/env bash
# 把 Blood 官方仓库（v0.0.26）里构建所需的 std/ 与 pkg/ 复制到 vendor/。
# vendor/ 不入库；本脚本与固定的 Blood 版本标签一起进仓库，保证可复现。
#
# 用法：apps/blood/vendor-blood.sh [BLOOD_SRC_DIR]
#   BLOOD_SRC_DIR 是 Blood 仓库 checkout（默认 ../blood-ref/blood-src 或 $BLOOD_SRC）。
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
src=${1:-${BLOOD_SRC:-$here/../../../blood-ref/blood-src}}
tag=${BLOOD_TAG:-v0.0.26}
dst=$here/vendor

if [ ! -d "$src/std" ]; then
	echo "找不到 $src/std；先 checkout Blood $tag 或传入 BLOOD_SRC" >&2
	exit 1
fi

rm -rf "$dst"
mkdir -p "$dst/pkg"
# std/：去掉测试文件即可，其余原样。
cp -R "$src/std" "$dst/std"
find "$dst/std" -name '*_tests.blood' -delete
find "$dst/std" -name '*.md' -delete
for p in http schedule tls html jni; do
	mkdir -p "$dst/pkg/$(dirname "$p")" 2>/dev/null || true
done
# pkg/tls/io 是 tls 下的子包，按目录复制整个 tls 即可。
cp -R "$src/pkg/http" "$dst/pkg/http"
cp -R "$src/pkg/schedule" "$dst/pkg/schedule"
cp -R "$src/pkg/tls" "$dst/pkg/tls"
cp -R "$src/pkg/html" "$dst/pkg/html"
cp -R "$src/pkg/jni" "$dst/pkg/jni"
find "$dst/pkg" -name '*_tests.blood' -delete
find "$dst/pkg" -name '*.md' -delete
# refusals/ 是故意编译失败的样例；h3 依赖没 vendor 的 quic，openssl 要链接系统 libssl。
rm -rf "$dst/pkg/http/refusals" "$dst/pkg/http/h3" "$dst/pkg/tls/openssl"

# pkg/http 的 package.blood 里有一行 unloaded: ["pkg/http/refusals/*.blood"]；
# refusals 目录已删，留着这行会被判为“引用了包外的文件”。
python3 - "$dst/pkg/http/package.blood" <<'PY'
import pathlib, sys
f = pathlib.Path(sys.argv[1])
lines = f.read_text().splitlines(keepends=True)
f.write_text("".join(l for l in lines if "refusals" not in l))
PY

# 测试文件已删，verify 包也没 vendor：去掉各 package.blood 里的 test_deps / test_caps，
# 否则会报 “dependency 'verify' is not a workspace member”。
python3 - "$dst" <<'PY'
import pathlib, re, sys
root = pathlib.Path(sys.argv[1])
for p in root.rglob("package.blood"):
    lines = p.read_text().splitlines(keepends=True)
    out, skip = [], False
    for l in lines:
        if skip:
            if l.strip() == "]":
                skip = False
            continue
        if re.match(r"\s*test_deps:\s*\[.*\]\s*$", l):
            continue
        if re.match(r"\s*test_deps:\s*\[", l):
            skip = True
            continue
        if re.match(r"\s*test_caps:\s*\[.*\]\s*$", l):
            continue
        out.append(l)
    p.write_text("".join(out))
PY

echo "vendored Blood $tag into $dst"
du -sh "$dst"
