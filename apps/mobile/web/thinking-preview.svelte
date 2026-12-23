<script lang="ts">
	// 头部预览：四种运行阶段各一条消息 + 结束态（仅本地开发用）。
	import AssistantMessage from '$kit/chat-message/assistant_message.svelte'
	import type { ChatMessage, ChatReasoningPart, ChatToolPart } from '$kit/chat-message/types.js'

	const reasoning: ChatReasoningPart = {
		id: 'r1',
		type: 'reasoning',
		text: '先梳理任务依赖：装依赖、跑构建、再验证输出，最后检查产物。',
		attemptId: 1,
	}
	const tool: ChatToolPart = {
		id: 't1',
		type: 'tool',
		tool: {
			id: 'call-1',
			name: 'bash',
			kind: 'execute',
			title: 'pnpm install',
			status: 'running',
			input: 'pnpm install',
		},
	}

	// running：当前尝试正在输出正文
	const runningMsg: ChatMessage = {
		id: 'm-running',
		role: 'assistant',
		text: '正在整理仓库结构',
		parts: [
			{ ...reasoning, attemptId: undefined },
			{ id: 'x1', type: 'text', text: '正在整理仓库结构', attemptId: 2 },
		],
		status: 'streaming',
	}
	// thinking：当前尝试正在产出思考
	const thinkingMsg: ChatMessage = {
		id: 'm-thinking',
		role: 'assistant',
		text: '',
		parts: [
			{ ...tool, tool: { ...tool.tool, status: 'completed' as const } },
			{ id: 'r2', type: 'reasoning', text: '先梳理任务依赖，再确认 UI 目录。', attemptId: 2 },
		],
		status: 'streaming',
	}
	// tool：工具正在运行
	const toolMsg: ChatMessage = {
		id: 'm-tool',
		role: 'assistant',
		text: '',
		parts: [reasoning, tool],
		status: 'streaming',
	}
	// blocked：请求已发出，还没有任何输出（2 秒后切到 blocked）
	const blockedMsg: ChatMessage = {
		id: 'm-blocked',
		role: 'assistant',
		text: '',
		parts: [],
		status: 'streaming',
	}
	// 结束态：过程正文（text）进了工作记录列表，只有 final 放在底部。
	const doneMsg: ChatMessage = {
		id: 'm-done',
		role: 'assistant',
		text: '先看目录。仓库结构已经理清。',
		parts: [
			{ ...reasoning, attemptId: undefined },
			{ id: 'p1', type: 'text' as const, text: '先看目录。' },
			{ ...tool, tool: { ...tool.tool, status: 'completed' as const, output: 'ok' } },
			{ id: 'f1', type: 'final' as const, text: '仓库结构已经理清。' },
		],
		status: 'done' as const,
		elapsedMs: 65_000,
	}
	// 运行中：过程正文正在流式输出（属于当前尝试，显示在点阵与第二行摘要里）
	const textStreamMsg: ChatMessage = {
		id: 'm-text',
		role: 'assistant',
		text: '先看目录，然后读 README。\n第二行正文。',
		parts: [
			{ id: 'r3', type: 'reasoning', text: '先看目录。', attemptId: 1 },
			{ id: 'p2', type: 'text', text: '先看目录，然后读 README。\n第二行正文。', attemptId: 2 },
		],
		status: 'streaming',
	}
</script>

<div class="min-h-screen bg-background p-4 text-foreground">
	<div class="mx-auto max-w-md space-y-8">
		<AssistantMessage message={runningMsg} />
		<AssistantMessage message={thinkingMsg} />
		<AssistantMessage message={toolMsg} />
		<AssistantMessage message={blockedMsg} />
		<AssistantMessage message={textStreamMsg} />
		<AssistantMessage message={doneMsg} />
		<div class="space-y-1 rounded border border-border p-2">
			<div class="text-xs text-muted-foreground">展开后（工作记录列表）</div>
			<button type="button" class="rounded border border-border px-2 py-1 text-xs" onclick={() => document.querySelectorAll('[data-chat-role="assistant"] [data-slot="collapsible-trigger"]').forEach((el) => el.click())}>全部展开</button>
		</div>
	</div>
</div>
