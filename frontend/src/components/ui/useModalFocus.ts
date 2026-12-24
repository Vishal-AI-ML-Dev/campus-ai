"use client"

import { useEffect, useRef, type RefObject } from "react"

const FOCUSABLE =
	"button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),a[href]"

/**
 * Keyboard behaviour of an open modal: focus moves in (to `initial`, or the
 * first control), Tab stays inside, Escape closes, and focus goes back to
 * where it was once the modal is gone.
 */
export function useModalFocus(
	panel: RefObject<HTMLElement | null>,
	onClose: () => void,
	initial?: RefObject<HTMLElement | null>,
) {
	const close = useRef(onClose)
	useEffect(() => {
		close.current = onClose
	}, [onClose])

	useEffect(() => {
		const before = document.activeElement as HTMLElement | null
		const controls = () => [...(panel.current?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? [])]
		;(initial?.current ?? controls()[0])?.focus()
		const onKey = (e: KeyboardEvent) => {
			if (e.key === "Escape") close.current()
			if (e.key !== "Tab") return
			const all = controls()
			const edge = e.shiftKey ? all[0] : all[all.length - 1]
			const inside = panel.current?.contains(document.activeElement)
			if (inside && document.activeElement !== edge) return
			e.preventDefault()
			;(e.shiftKey ? all[all.length - 1] : all[0])?.focus()
		}
		document.addEventListener("keydown", onKey)
		return () => {
			document.removeEventListener("keydown", onKey)
			if (before?.isConnected) before.focus()
		}
	}, [panel, initial])
}
