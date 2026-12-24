import Close from './drawer_close.svelte'
import Content from './drawer_content.svelte'
import Header from './drawer_header.svelte'
import Overlay from './drawer_overlay.svelte'
import Portal from './drawer_portal.svelte'
import Title from './drawer_title.svelte'
import Trigger from './drawer_trigger.svelte'
import Root from './drawer.svelte'

export {
	Root,
	Close,
	Trigger,
	Portal,
	Overlay,
	Content,
	Header,
	Title,
	//
	Root as Drawer,
	Close as DrawerClose,
	Trigger as DrawerTrigger,
	Portal as DrawerPortal,
	Overlay as DrawerOverlay,
	Content as DrawerContent,
	Header as DrawerHeader,
	Title as DrawerTitle,
}

export { DRAWER_BOTTOM_HEIGHT, DRAWER_SETTLE_MS } from './drawer_content.svelte'
export type { DrawerSide } from './drawer_content.svelte'
export type { DrawerHeaderTab } from './drawer_header.svelte'
