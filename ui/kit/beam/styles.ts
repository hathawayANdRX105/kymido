// Dark uses the hover border for focus. Light keeps the border transparent and
// uses the panel shadow so the gray border cannot cover the monochrome beam.
export const editorHoverClass =
	'hover:border-line-hover light:hover:border-transparent light:hover:shadow-[var(--panel-shadow)]'

export const editorFocusClass =
	'focus-visible:border-line-hover light:focus-visible:border-transparent light:focus-visible:shadow-[var(--panel-shadow)]'

export const editorSelectedClass =
	'border-line-hover light:border-transparent light:shadow-[var(--panel-shadow)]'

export const editorReducedFocusClass =
	'motion-reduce:focus-visible:outline-solid! motion-reduce:focus-visible:outline-2 motion-reduce:focus-visible:outline-offset-2 motion-reduce:focus-visible:outline-ring'

// The button owns the line so icon-only mobile controls keep the same feedback.
export const editorGrowClass =
	'relative after:pointer-events-none after:absolute after:inset-x-0 after:bottom-0 after:h-px after:origin-left after:scale-x-0 after:rounded-full after:bg-current light:after:bg-[image:var(--editor-grow-gradient)] after:transition-transform after:duration-300 after:ease-out hover:after:scale-x-25 data-[selected=true]:after:scale-x-100 motion-reduce:after:transition-none'
