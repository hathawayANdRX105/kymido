# kymido × Blood 后端（试验分支 `wt/blood-backend`）

用 [Blood](https://github.com/anomalyco/blood) v0.0.26 重写 kymido 后端的**第一个可运行切片**，
用来验证一件事：**Blood 写的 HTTP 服务，编译成 `libkymido.so` 塞进 APK，在这台 vivo（Android 16,
arm64）上能不能跑起来。**

能跑通，就说明整个方向成立：后端是原生代码、无运行时、无子进程，APK 只是一个 Java WebView 壳。

## 为什么是 Blood，不是 Go/Zig

- Blood 官方支持 `--target android-arm64 --emit cdylib`，产物是 16 KiB 页对齐的标准 `.so`，
  与 Termux 里那些能跑的原生库同形态；
- 自带 `pkg/http`（HTTP/1.1 服务端 + 静态文件 + 路由）、`pkg/jni`、`bsqlite`（纯 Blood SQLite），
  后端需要的东西基本都在同一个仓库里；
- 无 GC、无 `unsafe`、编译期所有权检查 —— 这部分正好覆盖 kymido 后端的大部分"胶水"逻辑。

## 目录

```
apps/blood/
  workspace.blood        各成员：vendor/std、vendor/pkg/*、app
  app/                   kymido 后端本身（package.blood + src/main.blood）
  vendor/                Blood v0.0.26 的 std/ 与 pkg/{http,schedule,tls,html,jni}（vendor-blood.sh 生成，不入库）
  vendor-blood.sh        从 Blood checkout 复制 vendor/ 的脚本
  run-elftest.sh         在手机 Termux 里直接执行 APK 里的 .so（绕开 Android 安装器）
android-e2e/             最小 APK：一个 Activity + libkymido.so + 前端静态资源
.github/workflows/blood-apk.yml
```

## 本地

```sh
# 1) 需要 Blood v0.0.26 的 checkout（github.com/anomalyco/blood，tag v0.0.26）
BLOOD_SRC=/path/to/blood apps/blood/vendor-blood.sh

# 2) 类型检查 / 跑测试
cd apps/blood && BLOOD_STD_STORE=0 blood check . && BLOOD_STD_STORE=0 blood test

# 3) 本机运行（桌面 linux 或 Termux）
BLOOD_STD_STORE=0 blood run kymido_server
curl http://127.0.0.1:3123/healthz
```

跨编译到 Android（需要 NDK 27+）：

```sh
ANDROID_NDK_HOME=/path/to/ndk/27.x blood build kymido_server --release \
  --emit cdylib --target android-arm64 -o libkymido.so
```

CI 里这三步都在 `.github/workflows/blood-apk.yml` 里，产物是 `kymido-blood-apk`。

## APK 里的形态

```
lib/arm64-v8a/libkymido.so           Blood 编出的后端（http.serve 监听 127.0.0.1:3123）
assets/web/**                        前端（Vite 构建产物，启动时解到 filesDir/web）
MainActivity                         解资源 → 后台线程调 Native.start(3123) → 轮询 /healthz → WebView
```

没有 Chaquopy、没有 Python、没有解压运行时、没有子进程 —— 与 v5 诊断包同一种加载路径。
