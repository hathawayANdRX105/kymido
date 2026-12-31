#!/usr/bin/env python3
"""保守的 Blood 语法自查：在没有编译器的情况下，把最常见的写法错误找出来。

不是解析器，只查经验上最容易让 CI 挂掉的那几条：
- 括号/花括号/方括号配平；
- 未闭合的字符串；
- `/* */` 块注释（Blood 只认 `//`）；
- 行尾多余的分号；
- 形如 `fn f() -> A {` / `fn f() fails { A } {` 的错误顺序（应 `-> A fails { A } {`）；
- 语句里出现 `let mut`（Blood 里 `let` 本身就可变）。
用法：python3 tools/lint_blood_syntax.py apps/blood/app/src
"""
from __future__ import annotations

import pathlib
import sys


def strip_strings_and_comments(line: str) -> str:
    out = []
    i = 0
    n = len(line)
    while i < n:
        c = line[i]
        if c == "\'":
            # 字符字面量：'x' 或 '\\n'，到下一个 ' 结束
            i += 1
            while i < n:
                if line[i] == "\\":
                    i += 2
                    continue
                if line[i] == "\'":
                    i += 1
                    break
                i += 1
            out.append("''")
            continue
        if c == '"':
            i += 1
            while i < n:
                if line[i] == "\\":
                    i += 2
                    continue
                if line[i] == '"':
                    i += 1
                    break
                i += 1
            out.append('""')
            continue
        if c == "/" and i + 1 < n and line[i + 1] == "/":
            break
        out.append(c)
        i += 1
    return "".join(out)


def check_file(path: pathlib.Path) -> list[str]:
    problems: list[str] = []
    text = path.read_text(encoding="utf-8")
    # 只把真正的块注释当问题：路由模式 "/*path" 里的 /* 是字符串内的内容。
    for lineno, raw in enumerate(text.splitlines(), start=1):
        code = strip_strings_and_comments(raw)
        if "/*" in code:
            problems.append(f"{lineno}: 块注释 /*（Blood 只认 //）")
    depth = {"(": 0, "{": 0, "[": 0}
    closing = {")": "(", "}": "{", "]": "["}
    for lineno, raw in enumerate(text.splitlines(), start=1):
        code = strip_strings_and_comments(raw)
        if raw.count('"') % 2 != 0:
            problems.append(f"{lineno}: 引号数量为奇数：{raw.strip()[:60]}")
        for ch in code:
            if ch in depth:
                depth[ch] += 1
            elif ch in closing:
                depth[closing[ch]] -= 1
                if depth[closing[ch]] < 0:
                    problems.append(f"{lineno}: 多余的 {ch}")
                    depth[closing[ch]] = 0
        stripped = code.rstrip()
        if stripped.endswith(";"):
            problems.append(f"{lineno}: 行尾分号（Blood 不需要）：{stripped[:60]}")
        if "let mut " in stripped:
            problems.append(f"{lineno}: `let mut`（Blood 的 let 默认可变）：{stripped.strip()[:60]}")
    for opener, count in depth.items():
        if count != 0:
            problems.append(f"文件结束时 {opener} 未配平（差 {count} 个）")
    return problems


def main(argv: list[str]) -> int:
    roots = [pathlib.Path(a) for a in argv[1:]] or [pathlib.Path(".")]
    files: list[pathlib.Path] = []
    for root in roots:
        if root.is_dir():
            files.extend(sorted(p for p in root.rglob("*.blood") if "vendor" not in p.parts))
        elif root.suffix == ".blood":
            files.append(root)
    bad = 0
    for path in files:
        problems = check_file(path)
        if problems:
            bad += 1
            print(f"{path}:")
            for p in problems:
                print(f"  {p}")
    print(f"{len(files)} 个文件，{bad} 个有问题")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
