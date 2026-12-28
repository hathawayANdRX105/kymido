"""grep —— 会话范围内的内容搜索，语义对齐 ripgrep 的默认行为。

两条实现路径，输出与预算一致：
- 快路径：系统上能找到 `rg` 且 `KYMIDO_GREP_USE_RG` 未设为 `0` 时，用
  `rg --json` 在子进程里搜索（ripgrep 自身的忽略规则、`glob` 与正则引擎）；
- 回退路径：纯 Python 走查（`os.walk` + `re`/`str.find` + 自带的 .gitignore
  解析），在找不到 `rg` 或快路径失败时使用。

预算与输出格式（两条路径共用）：
- match 行为 `path:line: text`，context 行为 `path-line- text`，上下文组之间
  输出 `--`；全局最多 limit 条（默认与上限 200，上下文行也计入）、
  64 KiB，超限在末尾追加恢复建议；
- 默认跳过隐藏路径与 .gitignore 命中的路径；`include_hidden_and_ignored=true`
  时两者都纳入，但仍排除 `.git`、`node_modules`、`zig-cache`、`.zig-cache`
  及常见二进制扩展名；
- 单个文件超过 1 MiB 或含 NUL 字节时跳过；
- 每次调用最多遍历 10,000 个候选文件 / 64 MiB 输入，时间预算 180 秒。
"""

from __future__ import annotations

import base64
import fnmatch
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass

from g0_core.harness_types.tool_contract import (
    Call,
    Env,
    Kind,
    Parameters,
    Property,
    Result,
    Risk,
)

from ..common.args import arg_boolean, arg_integer, arg_string
from ..common.paths import OutsideCwd, resolve_in_cwd
from ..common.results import make_result

TOOL_DESCRIPTION = (
    "Search file contents to locate symbols, references, imports, configuration keys, errors, or TODOs. Use "
    "read to inspect a known file. "
    "Every call MUST include `pattern` as a regex, `path` as a file or directory inside the session cwd, and "
    "`glob` as the candidate-file filter. "
    "Directories are searched recursively, and `glob` filters files rather than directory traversal, so "
    "narrow path first. "
    "Example, one call per line:\n```json\n{\"pattern\":\"TODO\",\"path\":\"src/tool\",\"glob\":\"*.py\"}\n```\n"
    "Optional: `fixed_strings=true` matches literal text, `context=N` adds surrounding lines, and `limit=N` "
    "caps returned output lines with context, default 200. Matching is case-insensitive by default, and "
    "`case_insensitive=false` gives exact case. Directory traversal skips hidden and ignore-excluded entries "
    "by default. `include_hidden_and_ignored=true` includes both within the same path and glob, without "
    "lifting binary, size or fixed directory exclusions. "
    "Example, one call per line:\n```json\n{\"pattern\":\"timeout\",\"path\":\"src/.config\",\"glob\":\"*.toml\",\"include_hidden_and_ignored\":true}\n```\n"
    "Each search has a 3-minute cooperative budget, 100,000 traversal entries, 10,000 files, and 64 MiB total "
    "input. One blocking filesystem or regex operation may overrun the budget. Limits produce incomplete or "
    "truncated results, not proof of no matches. "
    "Before retrying, narrow path/glob and check hidden/ignore filtering, and enable inclusion only in that "
    "narrowed scope when needed."
)

PARAMETERS = Parameters(
    properties=(
        Property("pattern", Kind.STRING, "Required. Regular expression to search for. Set fixed_strings=true for literal text."),
        Property(
            "path",
            Kind.STRING,
            "Required. A single file, or a directory scanned recursively inside the session cwd. Keep it narrow.",
        ),
        Property(
            "glob",
            Kind.STRING,
            "Required. Filter paths relative to a directory path, or relative to session cwd for a single-file path. * can cross directory separators, at most one **, and a ! prefix excludes. It does not prune directory traversal.",
        ),
        Property("fixed_strings", Kind.BOOLEAN, "Optional. Treat pattern as literal text instead of a regex."),
        Property("context", Kind.INTEGER, "Optional. Include this many surrounding lines on each side, defaults to 0, maximum 100."),
        Property("limit", Kind.INTEGER, "Optional. Maximum output lines to return, context lines included, defaults to 200, which is also the cap."),
        Property("case_insensitive", Kind.BOOLEAN, "Match without case sensitivity, defaults to true."),
        Property(
            "include_hidden_and_ignored",
            Kind.BOOLEAN,
            "Optional. Include hidden paths and ignore-excluded files together, still confined to the required path and glob. Defaults to false.",
        ),
    ),
    required=("pattern", "path", "glob"),
)

MAX_MATCHES = 200
MAX_OUTPUT_BYTES = 64 * 1024
MAX_FILE_BYTES = 1024 * 1024
MAX_MATCHES_PER_FILE = 20
MAX_LINE_BYTES = 2000
MAX_CONTEXT_LINES = 100
MAX_GLOB_WILDCARDS = 1
MAX_SEARCH_TIME_MS = 180_000
MAX_TRAVERSED_FILES = 10_000
MAX_SEARCH_INPUT_BYTES = 64 * 1024 * 1024
MAX_WALK_ENTRIES = 100_000
MAX_PATTERN_BYTES = 1024
MAX_GLOB_BYTES = 1024

EXCLUDED_DIRS = frozenset({".git", "node_modules", "zig-cache", ".zig-cache"})
EXCLUDED_EXTENSIONS = frozenset(
    {
        "png", "jpg", "jpeg", "gif", "bmp", "ico", "webp", "tiff", "pdf", "zip", "gz", "tgz", "bz2",
        "xz", "zst", "7z", "rar", "jar", "so", "o", "a", "dylib", "dll", "exe", "wasm", "class", "pyc",
        "mp3", "mp4", "mkv", "avi", "mov", "webm", "woff", "woff2", "ttf", "otf", "eot", "sqlite", "db",
    }
)


class _Usage(Exception):
    """参数不合法；消息原样作为 failed 结果返回给模型。"""


@dataclass(frozen=True, slots=True)
class _Options:
    """已校验的 grep 参数。"""

    pattern: str
    glob: str
    fixed_strings: bool
    case_insensitive: bool
    include_hidden_and_ignored: bool
    context: int
    limit: int = MAX_MATCHES
    path: str = "."


def _clamp_limit(value: int | None) -> int:
    """limit 不传时为上限；非正数回落到上限，超过上限按上限。"""
    if value is None or value <= 0:
        return MAX_MATCHES
    return min(value, MAX_MATCHES)


class _Output:
    """全局输出预算：最多 limit 条（默认 MAX_MATCHES）、MAX_OUTPUT_BYTES 字节。"""

    def __init__(self, match_limit: int = MAX_MATCHES) -> None:
        self.match_limit = match_limit
        self.entries = 0
        self.text = ""
        self.truncated = False
        self.timed_out = False
        self.more = False
        self._size = 0

    def add_line(self, line: str) -> bool:
        """在配额内追加一行输出；超过条数或字节上限返回 False。"""
        size = len(line.encode("utf-8"))
        if self.entries >= self.match_limit or size > MAX_OUTPUT_BYTES - self._size:
            self.truncated = True
            return False
        self.text += line
        self._size += size
        self.entries += 1
        return True

    def break_context(self) -> bool:
        """在上下文片段之间插入分隔行；预算不够时标记截断并返回 False。"""
        if not self.text:
            return True
        if self._size + 3 > MAX_OUTPUT_BYTES:
            self.truncated = True
            return False
        self.text += "--\n"
        self._size += 3
        return True


def _clamp_line(text: str) -> tuple[str, str]:
    raw = text.encode("utf-8")
    if len(raw) <= MAX_LINE_BYTES:
        return text, ""
    end = MAX_LINE_BYTES
    while end > 0 and (raw[end] & 0xC0) == 0x80:
        end -= 1
    return raw[:end].decode("utf-8", "ignore"), "…"


# ---- 快路径：rg 子进程 ----


def rg_executable() -> str | None:
    """快路径判定：`KYMIDO_GREP_USE_RG=0` 禁用；否则 PATH 上有 `rg` 就用。"""
    if os.environ.get("KYMIDO_GREP_USE_RG", "1") == "0":
        return None
    return shutil.which("rg")


def _run_rg(rg: str, root: str, base: str, opts: _Options, deadline: float) -> _Output:
    # --no-ignore：ripgrep 的 --glob 白名单会绕过 .gitignore，而我们的语义是
    # “glob 过滤 + ignore 规则同时生效”，所以忽略规则统一在本模块过滤。
    command = [
        rg,
        "--json",
        "--no-config",
        "--no-require-git",
        "--no-ignore",
        "--glob",
        opts.glob,
        "--max-filesize",
        str(MAX_FILE_BYTES),
        "-m",
        str(MAX_MATCHES_PER_FILE),
    ]
    if opts.case_insensitive:
        command.append("-i")
    if opts.fixed_strings:
        command.append("-F")
    if opts.context > 0:
        command += ["-C", str(opts.context)]
    if opts.include_hidden_and_ignored:
        command.append("--hidden")
    command += ["--", opts.pattern, root]

    try:
        proc = subprocess.run(
            command,
            cwd=base,
            capture_output=True,
            timeout=max(1.0, deadline - time.monotonic()),
            check=False,
        )
    except subprocess.TimeoutExpired:
        out = _Output(opts.limit)
        out.timed_out = True
        return out
    except OSError:
        raise _Usage("rg unavailable") from None
    if proc.returncode not in (0, 1):
        message = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise _Usage(message[0] if message else "invalid pattern")

    records: list[tuple[str, int, int, str]] = []
    for raw in proc.stdout.splitlines():
        try:
            record = json.loads(raw)
        except ValueError:
            continue
        kind = record.get("type")
        if kind not in ("match", "context"):
            continue
        data = record["data"]
        path = _rg_path(data["path"])
        if path is None:
            continue
        display = os.path.relpath(path, base).replace(os.sep, "/")
        if not opts.include_hidden_and_ignored and _path_ignored(path):
            continue
        line_number = int(data.get("line_number") or 0)
        text = _rg_text(data["lines"]).rstrip("\r\n")
        records.append((display, line_number, 0 if kind == "match" else 1, text))
    # 与回退路径同一顺序：先按展示路径，再按行号；match 先于同行的 context。
    records.sort(key=lambda item: (item[0], item[1], item[2]))

    out = _Output(opts.limit)
    last_path: str | None = None
    last_line = 0
    for display, line_number, is_context, text in records:
        if last_path == display and line_number > last_line + 1 and out.entries:
            if not out.break_context():
                break
        text, ellipsis = _clamp_line(text)
        if is_context:
            ok = out.add_line(f"{display}-{line_number}- {text}{ellipsis}\n")
        else:
            ok = out.add_line(f"{display}:{line_number}: {text}{ellipsis}\n")
        if not ok:
            break
        last_path = display
        last_line = line_number
    return out


def _rg_path(value: dict[str, object]) -> str | None:
    if "bytes" in value:
        return base64.b64decode(str(value["bytes"])).decode("utf-8", "surrogateescape")
    if "text" in value:
        return str(value["text"])
    return None


def _rg_text(value: dict[str, object]) -> str:
    if "bytes" in value:
        return base64.b64decode(str(value["bytes"])).decode("utf-8", "replace")
    return str(value.get("text", ""))


def _path_ignored(path: str) -> bool:
    """判断一个路径是否被固定排除目录或 .gitignore 规则命中（快路径用）。"""
    parts = path.replace(os.sep, "/").split("/")
    if any(part in EXCLUDED_DIRS for part in parts[:-1]):
        return True
    current = os.path.dirname(os.path.abspath(path))
    ignore = _IgnoreRules()
    ignore.load_ancestors(current)
    # 从当前目录向上：该路径所在目录及祖先的 .gitignore 都适用于它。
    directory = current
    while True:
        ignore._load_rules(directory)
        parent = os.path.dirname(directory)
        if parent == directory:
            break
        directory = parent
    return ignore.is_ignored(os.path.abspath(path))


# ---- 回退路径：纯 Python ----


def _compile_matcher(opts: _Options) -> re.Pattern[str]:
    flags = re.IGNORECASE if opts.case_insensitive else 0
    source = re.escape(opts.pattern) if opts.fixed_strings else opts.pattern
    try:
        return re.compile(source, flags)
    except re.error as exc:
        raise _Usage(f"invalid pattern: {exc}") from exc


def _compile_glob(glob: str) -> tuple[re.Pattern[str], bool]:
    exclude = glob.startswith("!")
    pattern = glob[1:] if exclude else glob
    if not pattern:
        raise _Usage("glob must not be empty")
    return re.compile(_glob_to_regex(pattern)), exclude


def _glob_to_regex(pattern: str) -> str:
    """globset 风格：`*` 可跨 `/`，`?` 单字符，`**` 任意多段，`[...]` 字符类。"""
    out: list[str] = []
    i = 0
    n = len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "*":
            if i + 1 < n and pattern[i + 1] == "*":
                out.append(".*")
                i += 2
                if i < n and pattern[i] == "/":
                    i += 1
                continue
            out.append(".*")
        elif ch == "?":
            out.append(".")
        elif ch == "[":
            close = pattern.find("]", i + 1)
            if close == -1:
                out.append(re.escape(ch))
            else:
                body = pattern[i + 1 : close]
                if body.startswith("!"):
                    body = "^" + body[1:]
                out.append(f"[{body}]")
                i = close + 1
                continue
        else:
            out.append(re.escape(ch))
        i += 1
    return "^" + "".join(out) + "$"


def _glob_matches(root: str, path: str, glob_re: re.Pattern[str], exclude: bool) -> bool:
    relative = os.path.relpath(path, root).replace(os.sep, "/")
    return bool(glob_re.match(relative)) != exclude


def _is_binary_extension(path: str) -> bool:
    return os.path.splitext(path)[1].lstrip(".").lower() in EXCLUDED_EXTENSIONS


def _ignore_match(relative: str, pattern: str) -> bool:
    dir_only = pattern.endswith("/")
    if dir_only:
        pattern = pattern[:-1]
    if "/" in pattern:
        return relative == pattern or relative.startswith(pattern + "/") or bool(fnmatch.fnmatch(relative, pattern))
    parts = relative.split("/")
    for index, part in enumerate(parts):
        if fnmatch.fnmatch(part, pattern):
            if dir_only and index == len(parts) - 1:
                continue
            return True
    return False


class _IgnoreRules:
    """按目录加载的 .gitignore 规则：嵌套目录的规则覆盖上层，`!` 取反。"""

    def __init__(self) -> None:
        self._rules: list[tuple[str, list[tuple[bool, str]]]] = []

    def load_ancestors(self, root: str) -> None:
        """ripgrep 默认会读取父目录的 .gitignore；向上走到仓库根或文件系统根。"""
        ancestors: list[str] = []
        current = os.path.dirname(os.path.abspath(root))
        while True:
            ancestors.append(current)
            if os.path.isdir(os.path.join(current, ".git")):
                break
            parent = os.path.dirname(current)
            if parent == current:
                break
            current = parent
        for directory in reversed(ancestors):
            self._load_rules(directory)

    def _load_rules(self, directory: str) -> None:
        path = os.path.join(directory, ".gitignore")
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                lines = handle.read().splitlines()
        except OSError:
            lines = []
        rules: list[tuple[bool, str]] = []
        for line in lines:
            if not line or line.lstrip().startswith("#"):
                continue
            negate = line.startswith("!")
            if negate:
                line = line[1:]
            line = line.lstrip("/")
            if line:
                rules.append((negate, line.rstrip()))
        self._rules.append((directory, rules))

    def is_ignored(self, path: str) -> bool:
        """按已加载的 .gitignore 规则判断路径是否被忽略（支持 `!` 取反）。"""
        ignored = False
        for directory, rules in self._rules:
            relative = os.path.relpath(path, directory).replace(os.sep, "/")
            for negate, pattern in rules:
                if _ignore_match(relative, pattern):
                    ignored = not negate
        return ignored


def _walk(root: str, glob_re: re.Pattern[str], exclude: bool, include_all: bool, deadline: float) -> tuple[list[str], bool]:
    """返回 (候选文件列表, 是否不完整)。"""
    files: list[str] = []
    total_bytes = 0
    incomplete = False
    entries_seen = 0
    ignore = _IgnoreRules()
    if not include_all:
        ignore.load_ancestors(root)
    for dirpath, dirnames, filenames in os.walk(root):
        entries_seen += len(dirnames) + len(filenames)
        if time.monotonic() >= deadline or entries_seen > MAX_WALK_ENTRIES:
            incomplete = True
            break
        if not include_all:
            ignore._load_rules(dirpath)
            dirnames[:] = sorted(
                d for d in dirnames if d not in EXCLUDED_DIRS and not d.startswith(".") and not ignore.is_ignored(os.path.join(dirpath, d))
            )
        else:
            dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDED_DIRS)
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            if not include_all and (name.startswith(".") or ignore.is_ignored(full)):
                continue
            if _is_binary_extension(full) or not _glob_matches(root, full, glob_re, exclude):
                continue
            try:
                size = os.path.getsize(full)
            except OSError:
                incomplete = True
                continue
            if size > MAX_FILE_BYTES:
                continue
            if len(files) >= MAX_TRAVERSED_FILES or total_bytes + size > MAX_SEARCH_INPUT_BYTES:
                incomplete = True
                break
            total_bytes += size
            files.append(full)
        if incomplete:
            break
    files.sort()
    return files, incomplete


def _scan_file(path: str, display: str, matcher: re.Pattern[str], context: int, out: _Output, deadline: float) -> bool:
    """扫一个文件；返回 False 表示全局输出预算已耗尽。"""
    if time.monotonic() >= deadline:
        out.timed_out = True
        return False
    try:
        with open(path, "rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
    except OSError:
        return True
    if len(data) > MAX_FILE_BYTES or b"\x00" in data:
        return True
    lines = data.decode("utf-8", "replace").splitlines()
    matches: list[int] = []
    for index, line in enumerate(lines):
        if matcher.search(line):
            matches.append(index)
            if len(matches) >= MAX_MATCHES_PER_FILE:
                break
    if not matches:
        return True
    emitted: set[int] = set()
    last_end = -2
    for match_index in matches:
        start = max(0, match_index - context)
        end = min(len(lines), match_index + context + 1)
        if emitted and start > last_end + 1:
            if not out.break_context():
                return False
        for line_index in range(start, end):
            if line_index in emitted:
                continue
            emitted.add(line_index)
            text, ellipsis = _clamp_line(lines[line_index])
            if line_index == match_index:
                line = f"{display}:{line_index + 1}: {text}{ellipsis}\n"
            else:
                line = f"{display}-{line_index + 1}- {text}{ellipsis}\n"
            if not out.add_line(line):
                return False
        last_end = end - 1
    return True


def _run_python(root: str, base: str, opts: _Options, deadline: float) -> _Output:
    matcher = _compile_matcher(opts)
    glob_re, exclude = _compile_glob(opts.glob)
    out = _Output(opts.limit)
    if os.path.isfile(root):
        if not _glob_matches(base, root, glob_re, exclude):
            return out
        display = os.path.relpath(root, base).replace(os.sep, "/")
        _scan_file(root, display, matcher, opts.context, out, deadline)
        return out
    if not os.path.isdir(root):
        raise _Usage("no such path")
    files, incomplete = _walk(root, glob_re, exclude, opts.include_hidden_and_ignored, deadline)
    for path in files:
        display = os.path.relpath(path, base).replace(os.sep, "/")
        if not _scan_file(path, display, matcher, opts.context, out, deadline):
            break
    if incomplete:
        out.timed_out = True
    return out


# ---- 工具入口 ----


class GrepTool:
    """grep 工具实现：rg 快路径优先，回退纯 Python 走查。"""
    name = "grep"
    description = TOOL_DESCRIPTION
    risk = Risk.READ
    parameters = PARAMETERS

    def invoke(self, call: Call, env: Env) -> Result:
        """执行 grep 并把参数/边界错误转成 failed 结果。"""
        try:
            return make_result(call, self._execute(call, env), failed=False)
        except (_Usage, OutsideCwd, ValueError) as exc:
            return make_result(call, str(exc) or exc.__class__.__name__, failed=True)

    def _execute(self, call: Call, env: Env) -> str:
        """执行一次搜索：校验参数 → 快路径（rg）或回退路径 → 按预算整形输出。"""
        opts = _parse_options(call)
        resolved = resolve_in_cwd(env, opts.path)
        base = resolve_in_cwd(env, ".")
        if not os.path.exists(resolved):
            raise _Usage("no such path")

        deadline = time.monotonic() + MAX_SEARCH_TIME_MS / 1000.0
        out = _search(resolved, base, opts, deadline)
        match out:
            case _ if out.entries == 0 and not (out.timed_out or out.truncated or out.more):
                return "no matches"
            case _ if out.timed_out or out.truncated or out.more:
                return _format_incomplete(out, opts)
            case _:
                return out.text


def _parse_options(call: Call) -> "_Options":
    """校验并解析 grep 参数；非法参数抛 _Usage（消息回给模型）。"""
    args = _parse_call(call)
    pattern = arg_string(args, "pattern")
    if pattern is None:
        raise _Usage("invalid arguments")
    if pattern == "":
        raise _Usage("pattern must not be empty")
    path = arg_string(args, "path")
    glob = arg_string(args, "glob")
    if path is None or glob is None:
        raise _Usage("invalid arguments")
    if not path:
        raise _Usage("path must be a file or directory within the session cwd")
    if not glob:
        raise _Usage("glob must not be empty")
    if glob.count("**") > MAX_GLOB_WILDCARDS:
        raise _Usage("glob may contain at most one ** wildcard. Narrow the search scope.")
    if len(pattern.encode("utf-8")) > MAX_PATTERN_BYTES:
        raise _Usage(f"pattern exceeds {MAX_PATTERN_BYTES} bytes")
    if len(glob.encode("utf-8")) > MAX_GLOB_BYTES:
        raise _Usage(f"glob exceeds {MAX_GLOB_BYTES} bytes")
    case_insensitive = arg_boolean(args, "case_insensitive")
    context_raw = arg_integer(args, "context") or 0
    return _Options(
        pattern=pattern,
        glob=glob,
        fixed_strings=bool(arg_boolean(args, "fixed_strings")),
        case_insensitive=True if case_insensitive is None else case_insensitive,
        include_hidden_and_ignored=bool(arg_boolean(args, "include_hidden_and_ignored")),
        context=max(0, min(context_raw, MAX_CONTEXT_LINES)),
        limit=_clamp_limit(arg_integer(args, "limit")),
        path=path,
    )


def _search(resolved: str, base: str, opts: "_Options", deadline: float) -> "_Output":
    """优先 rg 快路径；不可用或失败时回退纯 Python 走查。"""
    rg = rg_executable()
    if rg is None:
        return _run_python(resolved, base, opts, deadline)
    # 单文件搜索时 rg 的 glob 以 cwd 为基准，先自行判定；不一致时直接无匹配。
    if os.path.isfile(resolved):
        glob_re, exclude = _compile_glob(opts.glob)
        if not _glob_matches(base, resolved, glob_re, exclude):
            return _Output(opts.limit)
    return _run_rg(rg, resolved, base, opts, deadline)


def _format_incomplete(out: "_Output", opts: "_Options") -> str:
    """不完整结果：保留已有输出，追加原因与缩小范围的恢复建议。"""
    parts = [out.text]
    if out.timed_out:
        parts.append("[incomplete: search time or work budget reached]\n")
    if out.truncated or out.more:
        parts.append("[truncated: more matches exist]\n")
    if opts.include_hidden_and_ignored:
        parts.append(
            "Recovery: narrow path or glob and retry. Hidden and ignored entries are already included, subject "
            "to fixed exclusions, so inspect the target hidden/ignored subtree instead of widening the search.\n"
        )
    else:
        parts.append(
            "Recovery: narrow path or glob and retry. Check whether hidden paths or ignore rules skip the target "
            "files, and use include_hidden_and_ignored=true only within that narrowed scope if needed.\n"
        )
    return "".join(parts)


def _parse_call(call: Call) -> dict[str, object]:
    try:
        value = json.loads(call.arguments)
    except (ValueError, TypeError) as exc:
        raise _Usage("invalid arguments") from exc
    if not isinstance(value, dict):
        raise _Usage("invalid arguments")
    return value


tool = GrepTool()
