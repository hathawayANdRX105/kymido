// Collapsible：单个可折叠区域（bits-ui 原语）。
import Content from './collapsible_content.svelte'
import Trigger from './collapsible_trigger.svelte'
import Root from './collapsible.svelte'

export {
	Root,
	Content,
	Trigger,
	//
	Root as Collapsible,
	Content as CollapsibleContent,
	Trigger as CollapsibleTrigger,
}
