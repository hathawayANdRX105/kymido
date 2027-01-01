"""探针：不带 done/report 的纯对话几轮，看上游返回的 finish_reason 与正文的对应关系。

问题（真实设计依据）：
1. 除了 tool_calls，还会出现别的 finish_reason 吗？
2. stop 附带的文本是不是就是「最后的回复正文」？
3. 工具列在请求里但从不被要求用时，会不会莫名发 tool_calls？

直接打 /v1/chat/completions，不经 harness 循环——这里只要上游行为（完成协议已改
由 finish_reason 判定，见 g2_harness_runtime/completion.py）。多轮历史按 OpenAI 协议回放。
用法：EVAL_BASE_URL=... EVAL_API_KEY=... EVAL_MODEL=... python3 -B scripts/finish_probe.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

BASE = os.environ.get("EVAL_BASE_URL", "")
KEY = os.environ.get("EVAL_API_KEY", "")
MODEL = os.environ.get("EVAL_MODEL", "")


def call(messages, tools=None, max_tokens=1024):
    """打一次 chat/completions，返回 (finish_reason, content, tool_call_names)。"""
    body = {"model": MODEL, "messages": messages, "max_tokens": max_tokens, "stream": False}
    if tools:
        body["tools"] = tools
    req = urllib.request.Request(
        BASE.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {KEY}"},
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        root = json.loads(resp.read())
    choice = root["choices"][0]
    msg = choice["message"]
    return choice.get("finish_reason"), msg.get("content") or "", [c["function"]["name"] for c in (msg.get("tool_calls") or [])]


READ_TOOL = [{
    "type": "function",
    "function": {
        "name": "read",
        "description": "Read a text file. Use `path` relative to the working directory.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
    },
}]


def show(tag, finish, content, calls):
    head = " ".join(content.split())[:70] or "<empty>"
    print(f"  {tag:<26} finish={str(finish):<11} calls={','.join(calls) or '-':<8} text={head}")


def scenario_pure_chat():
    """场景 A：纯对话，请求里没有任何工具。多轮，看 finish_reason 只有 stop 吗。"""
    print("\n== A: 纯对话 4 轮（请求里无 tools）")
    history = [
        {"role": "system", "content": "You are a coding agent. Answer briefly."},
        {"role": "user", "content": "什么是单元测试？一句话。"},
    ]
    for i in range(4):
        finish, content, calls = call(history)
        show(f"turn {i + 1}", finish, content, calls)
        history.append({"role": "assistant", "content": content})
        history.append({"role": "user", "content": [
            "再举一个具体例子。",
            "这个例子和上一个区别是什么？",
            "那什么情况下不该写测试？一句话。",
            "谢谢，就是这些。",


        ][i]})


def scenario_tools_present():
    """场景 B：工具在请求里，但对话从不要求用工具——会不会无端 tool_calls。"""
    print("\n== B: 带工具但只要聊天 3 轮（观察是否冒出 tool_calls）")
    history = [
        {"role": "system", "content": "You are a coding agent with tools. Answer the user directly when it is just conversation."},
        {"role": "user", "content": "今天日期是哪天？随便说个近似的。"},
    ]
    for i in range(3):
        finish, content, calls = call(history, tools=READ_TOOL)
        show(f"turn {i + 1}", finish, content, calls)
        history.append({"role": "assistant", "content": content})
        history.append({"role": "user", "content": [
            "好的。",
            "那你再说一句别的。",
            "结束。",

        ][i]})


def scenario_tool_then_chat():
    """场景 C：先用一次工具，工具结果回传后要一句话总结——看 stop 文本与正文。"""
    print("\n== C: 一次工具调用后收尾")
    probe_tmp = Path(tempfile.gettempdir()) / "probe_tmp.txt"
    probe_tmp.write_text("alpha\nbeta\ngamma\n", encoding="utf-8")
    history = [
        {"role": "system", "content": "You are a coding agent. Call tools when files matter, then give a final answer."},
        {"role": "user", "content": f"读一下 {probe_tmp} 告诉我第二行是什么。"},
    ]
    finish, content, calls = call(history, tools=READ_TOOL)
    show("1a 要调工具", finish, content, calls)
    history.append({"role": "assistant", "content": content or None,
                    "tool_calls": [{"id": "t1", "type": "function", "function": {"name": "read", "arguments": json.dumps({"path": str(probe_tmp)})}}]})
    history.append({"role": "tool", "tool_call_id": "t1", "content": "file_hash: abc\nlines: 1-3/3\n1: alpha\n2: beta\n3: gamma\n"})
    finish, content, calls = call(history, tools=READ_TOOL)
    show("1b 工具结果后总结", finish, content, calls)
    history.append({"role": "assistant", "content": content})
    history.append({"role": "user", "content": "就这一句，你确定吗？"})
    finish, content, calls = call(history, tools=READ_TOOL)
    show("1c 追问确认", finish, content, calls)


def scenario_midturn():
    """场景 D: 工作做到一半的追问——模型要不要继续调工具，还是直接 stop。"""
    print("\n== D: 一轮只答不做（检查 stop 与正文同回）")
    history = [
        {"role": "system", "content": "You are a coding agent."},
        {"role": "user", "content": "你觉得 Python 3.14 和 3.13 有什么明显区别？不用读文件，凭记忆说三点。"},
    ]
    finish, content, calls = call(history, tools=READ_TOOL)
    show("凭记忆答题", finish, content, calls)
    print(f"         正文全长 {len(content)} 字符，可见字符有 {'是' if any(ch.isalnum() or ord(ch) >= 0x80 for ch in content) else '否'}")


if __name__ == "__main__":
    if not (BASE and KEY and MODEL):
        print("SKIP: 缺 EVAL_BASE_URL / EVAL_API_KEY / EVAL_MODEL")
        raise SystemExit(2)
    scenario_pure_chat()
    scenario_tools_present()
    scenario_tool_then_chat()
    scenario_midturn()
