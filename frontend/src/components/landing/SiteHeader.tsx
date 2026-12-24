"use client"

/**
 * Campus AI - public site header with a mobile navigation drawer.
 *
 * From `lg` (1024 px) the links sit inline. Below that a menu button opens a
 * full-height panel under the header: Escape, the menu button, a link or
 * widening the window closes it, focus stays inside while it is open and returns to the
 * menu button afterwards, and the page behind does not scroll.
 */

import Link from "next/link"
import { useCallback, useEffect, useRef, useState } from "react"
import BrandMark from "@/components/landing/BrandMark"
import { LANDING_NAV } from "@/components/landing/landingContent"
import ThemeToggle from "@/components/ThemeToggle"

const PANEL_ID = "site-mobile-nav"

export default function SiteHeader() {
	const [open, setOpen] = useState(false)
	const menuButtonRef = useRef<HTMLButtonElement>(null)
	const panelRef = useRef<HTMLDivElement>(null)
	const restoreFocusRef = useRef(false)

	const close = useCallback((restoreFocus: boolean) => {
		restoreFocusRef.current = restoreFocus
		setOpen(false)
	}, [])

	useEffect(() => {
		if (!open && restoreFocusRef.current) {
			restoreFocusRef.current = false
			menuButtonRef.current?.focus()
		}
	}, [open])

	useEffect(() => {
		if (!open) return
		const previousOverflow = document.body.style.overflow
		document.body.style.overflow = "hidden"
		panelRef.current?.querySelector<HTMLElement>("a[href]")?.focus()

		const desktop = window.matchMedia("(min-width: 1024px)")
		const onChange = () => {
			if (desktop.matches) close(false)
		}
		const onKey = (event: KeyboardEvent) => {
			if (event.key === "Escape") {
				event.preventDefault()
				close(true)
				return
			}
			if (event.key !== "Tab" || !panelRef.current || !menuButtonRef.current) return
			// Focus cycles through the menu button and the panel's links.
			const items = [
				menuButtonRef.current,
				...panelRef.current.querySelectorAll<HTMLElement>("a[href], button:not([disabled])"),
			]
			const first = items[0]
			const last = items[items.length - 1]
			if (event.shiftKey && document.activeElement === first) {
				event.preventDefault()
				last.focus()
			} else if (!event.shiftKey && document.activeElement === last) {
				event.preventDefault()
				first.focus()
			}
		}
		desktop.addEventListener("change", onChange)
		document.addEventListener("keydown", onKey)
		return () => {
			document.body.style.overflow = previousOverflow
			desktop.removeEventListener("change", onChange)
			document.removeEventListener("keydown", onKey)
		}
	}, [open, close])

	const linkClass =
		"rounded-md px-1 py-1 text-sm font-medium text-slate-600 transition-colors hover:text-slate-950 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:text-slate-300 dark:hover:text-white"

	return (
		<header className="sticky top-0 z-40 border-b border-slate-200/80 bg-white/85 backdrop-blur-md supports-[backdrop-filter]:bg-white/70 dark:border-white/10 dark:bg-slate-950/85 dark:supports-[backdrop-filter]:bg-slate-950/70">
			<a
				href="#main"
				className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-white focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-indigo-700 focus:shadow-lg dark:focus:bg-slate-900 dark:focus:text-indigo-300"
			>
				Skip to content
			</a>
			<div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
				<BrandMark />

				<nav aria-label="Main" className="hidden items-center gap-7 lg:flex">
					{LANDING_NAV.map((link) => (
						<Link key={link.href} href={link.href} className={linkClass}>
							{link.label}
						</Link>
					))}
				</nav>

				<div className="flex items-center gap-2 sm:gap-3">
					<ThemeToggle />
					<Link href="/login" className={`hidden sm:inline-flex ${linkClass} px-2`}>
						Sign in
					</Link>
					<Link
						href="/#product"
						className="hidden rounded-lg bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2 text-sm font-semibold text-white shadow-sm shadow-indigo-500/25 transition hover:from-indigo-500 hover:to-violet-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 dark:focus-visible:ring-offset-slate-950 sm:inline-flex"
					>
						Take the tour
					</Link>
					<button
						ref={menuButtonRef}
						type="button"
						aria-expanded={open}
						aria-controls={PANEL_ID}
						aria-label={open ? "Close menu" : "Open menu"}
						onClick={() => (open ? close(true) : setOpen(true))}
						className="grid h-9 w-9 place-items-center rounded-lg border border-slate-200 bg-white text-slate-700 transition hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:border-white/15 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-white/10 lg:hidden"
					>
						<svg aria-hidden="true" viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
							{open ? <path d="M6 6l12 12M18 6L6 18" /> : <path d="M4 7h16M4 12h16M4 17h16" />}
						</svg>
					</button>
				</div>
			</div>

			{open ? (
				<>
					{/* Absolute, not fixed: the header's backdrop-filter makes it the
					    containing block for fixed children. The panel covers the
					    viewport below the header, so nothing behind it shows. */}
					<div
						ref={panelRef}
						id={PANEL_ID}
						className="absolute inset-x-0 top-16 z-40 h-[calc(100dvh-4rem)] overflow-y-auto border-t border-slate-200 bg-white px-4 pb-8 pt-2 dark:border-white/10 dark:bg-slate-950 sm:px-6 lg:hidden"
					>
						<nav aria-label="Mobile">
							<ul className="divide-y divide-slate-100 dark:divide-white/5">
								{LANDING_NAV.map((link) => (
									<li key={link.href}>
										<Link
											href={link.href}
											onClick={() => close(false)}
											className="block rounded-md px-2 py-3.5 text-base font-medium text-slate-800 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:text-slate-100 dark:hover:bg-white/5"
										>
											{link.label}
										</Link>
									</li>
								))}
							</ul>
						</nav>
						<div className="mt-4 grid gap-3 sm:grid-cols-2">
							<Link
								href="/login"
								onClick={() => close(false)}
								className="rounded-lg border border-slate-300 px-4 py-3 text-center text-sm font-semibold text-slate-800 transition hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:border-white/15 dark:text-slate-100 dark:hover:bg-white/5"
							>
								Sign in
							</Link>
							<Link
								href="/#product"
								onClick={() => close(false)}
								className="rounded-lg bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-3 text-center text-sm font-semibold text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 dark:focus-visible:ring-offset-slate-950"
							>
								Take the tour
							</Link>
						</div>
					</div>
				</>
			) : null}
		</header>
	)
}
