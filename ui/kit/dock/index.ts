import Root from './dock.svelte'
import Group from './dock_group.svelte'
import Center from './dock_center.svelte'
import Item from './dock_item.svelte'
import Slot from './dock_slot.svelte'
import { DockState, useDock } from './dock_state.svelte.js'

export {
	Root,
	Group,
	Center,
	Item,
	Slot,
	//
	Root as Dock,
	Group as DockGroup,
	Center as DockCenter,
	Item as DockItem,
	Slot as DockSlot,
	DockState,
	useDock,
}