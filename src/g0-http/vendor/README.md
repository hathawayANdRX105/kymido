mi-http 源码镜像（vendored）
================================

来源：hathawayANdRX105/mi-http（提交 fd9a36e）。本目录是源码副本，不是
`build.zig.zon` 里的 URL+hash 依赖，因此应用侧不联网也能构建。

规则：

- 本目录只放 mi-http 的 `src/`，不搬运它的 build.zig、示例与测试。
- `serve.zig` 是 `http_serve` 模块入口，`router.zig` 是 `http_router` 模块入口；
  两个模块由 core 的 `build.zig` 创建，与原先 `mi_http` 依赖导出的模块名一致。
- 本包不依赖任何 kymido 业务词汇；升级时整目录覆盖，并同步 `http/README.md`
  记录的基线提交。
