import { createContext, type Component, type Snippet } from "svelte";
import type { Tooltip } from "layerchart";

export const THEMES = { light: "", dark: ".dark" } as const;

export type ChartConfig = {
	[k in string]: {
		label?: string;
		icon?: Component;
	} & (
		| { color?: string; theme?: never }
		| { color?: never; theme: Record<keyof typeof THEMES, string> }
	);
};

export type ExtractSnippetParams<T> = T extends Snippet<[infer P]> ? P : never;

export type TooltipPayload = Tooltip.TooltipSeries;

// 键优先级的判定是一条谓词链，而非取值分支：每个分支都在
// 询问关于 payload 的不同问题。提前返回使代码保持扁平。
function pickLabelKey(
	payload: TooltipPayload,
	key: string,
	payloadConfig: Record<string, unknown> | undefined,
	data: Record<string, any> | null | undefined
): string {
	if (payload.key === key) return payload.key;
	if (payload.label === key) return payload.label;
	if (key in payload && typeof payload[key as keyof typeof payload] === "string") {
		return payload[key as keyof typeof payload] as string;
	}
	if (
		payloadConfig !== undefined &&
		key in payloadConfig &&
		typeof payloadConfig[key] === "string"
	) {
		return payloadConfig[key] as string;
	}
	if (data != null && key in data && typeof data[key] === "string") {
		return data[key] as string;
	}
	return key;
}

// 从 payload 中提取条目配置的辅助函数。
export function getPayloadConfigFromPayload(
	config: ChartConfig,
	payload: TooltipPayload,
	key: string,
	data?: Record<string, any> | null
) {
	if (typeof payload !== "object" || payload === null) return undefined;

	const payloadConfig =
		"config" in payload && typeof payload.config === "object" && payload.config !== null
			? payload.config
			: undefined;

	const configLabelKey = pickLabelKey(payload, key, payloadConfig, data);

	return configLabelKey in config ? config[configLabelKey] : config[key as keyof typeof config];
}

type ChartContextValue = {
	config: ChartConfig;
};

const [getChartContextValue, setChartContextValue] = createContext<ChartContextValue>();

export function setChartContext(value: ChartContextValue) {
	return setChartContextValue(value);
}

export function useChart() {
	return getChartContextValue()!;
}
