// 思考链折叠面板：无边框、无背景的步骤时间线。
// 移植自 svelte-ai-elements 的 chain-of-thought（见 ui-refs/svelte-ai-elements）。
import ChainOfThought from './chain_of_thought.svelte'
import ChainOfThoughtHeader from './chain_of_thought_header.svelte'
import ChainOfThoughtStep from './chain_of_thought_step.svelte'
import ChainOfThoughtContent from './chain_of_thought_content.svelte'
import ChainOfThoughtSearchResults from './chain_of_thought_search_results.svelte'
import ChainOfThoughtSearchResult from './chain_of_thought_search_result.svelte'
import ChainOfThoughtImage from './chain_of_thought_image.svelte'

export {
	ChainOfThoughtContext,
	getChainOfThoughtContext,
	setChainOfThoughtContext,
} from './chain_of_thought_context.svelte.js'
export { chainRailAt, railHasIn, railHasOut, type ChainRail } from './rail.js'

export {
	ChainOfThought,
	ChainOfThoughtHeader,
	ChainOfThoughtStep,
	ChainOfThoughtContent,
	ChainOfThoughtSearchResults,
	ChainOfThoughtSearchResult,
	ChainOfThoughtImage,
	//
	ChainOfThought as Root,
	ChainOfThoughtHeader as Header,
	ChainOfThoughtStep as Step,
	ChainOfThoughtContent as Content,
	ChainOfThoughtSearchResults as SearchResults,
	ChainOfThoughtSearchResult as SearchResult,
	ChainOfThoughtImage as Image,
}
