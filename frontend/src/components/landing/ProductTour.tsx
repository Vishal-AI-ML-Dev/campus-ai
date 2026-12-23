"use client"

/**
 * Campus AI - embedded product tour for the marketing landing page.
 *
 * Embeds the self-contained tour (public/demo/campus-ai-tour.html) in a frame,
 * lets visitors pick a role and opens a fullscreen view. The tour shows only
 * Available workflows with generic sample data; it follows the site theme
 * itself (same origin) and does not autoplay for reduced-motion users.
 *
 * Fullscreen view: a modal dialog rendered into <body>. While it is open the
 * rest of the page is inert and does not scroll; Escape (also pressed inside
 * the tour frame, which posts a same-origin message), the Close button or the
 * backdrop closes it and focus returns to the button that opened it.
 */

import { useCallback, useEffect, useRef, useState } from "react"
import { createPortal } from "react-dom"

const DEMO_SRC = "/demo/campus-ai-tour.html"
const ESCAPE_MESSAGE = "campus-ai-tour:escape"

type RoleOption = { id: string; label: string; desc: string }

export const TOUR_ROLE_OPTIONS: RoleOption[] = [
	{ id: "full", label: "Full tour", desc: "Every role, one after another" },
	{ id: "student", label: "Student", desc: "Attendance, skills, résumé, drives" },
	{ id: "teacher", label: "Teacher", desc: "Verify queue, attendance, assignments" },
	{ id: "tpo", label: "Placement team", desc: "Drives, applications, recruiters" },
	{ id: "recruiter", label: "Recruiter", desc: "Candidates and offers" },
	{ id: "admin", label: "Administrator", desc: "Structure, users, audit log" },
]

function FullscreenTour({ src, onClose }: { src: string; onClose: () => void }) {
	const closeRef = useRef<HTMLButtonElement>(null)
	const dialogRef = useRef<HTMLDivElement>(null)

	useEffect(() => {
		const dialog = dialogRef.current
		// Everything else in <body> becomes inert while the dialog is open.
		const others = Array.from(document.body.children).filter(
			(el): el is HTMLElement => el instanceof HTMLElement && el !== dialog && !el.hasAttribute("inert"),
		)
		others.forEach((el) => el.setAttribute("inert", ""))
		const previousOverflow = document.body.style.overflow
		document.body.style.overflow = "hidden"
		closeRef.current?.focus()

		const onKey = (event: KeyboardEvent) => {
			if (event.key === "Escape") {
				event.preventDefault()
				onClose()
			}
		}
		const onMessage = (event: MessageEvent) => {
			if (event.origin !== window.location.origin) return
			if (event.data && typeof event.data === "object" && event.data.type === ESCAPE_MESSAGE) onClose()
		}
		document.addEventListener("keydown", onKey)
		window.addEventListener("message", onMessage)
		return () => {
			others.forEach((el) => el.removeAttribute("inert"))
			document.body.style.overflow = previousOverflow
			document.removeEventListener("keydown", onKey)
			window.removeEventListener("message", onMessage)
		}
	}, [onClose])

	return createPortal(
		<div
			ref={dialogRef}
			role="dialog"
			aria-modal="true"
			aria-labelledby="tour-dialog-title"
			className="fixed inset-0 z-[60] flex flex-col bg-slate-950 p-2 sm:p-4"
		>
			<div className="flex shrink-0 items-center justify-between gap-3 px-2 pb-2 sm:pb-3">
				<h2 id="tour-dialog-title" className="truncate text-sm font-semibold text-white sm:text-base">
					Campus AI product tour <span className="font-normal text-slate-300">· sample data</span>
				</h2>
				<button
					ref={closeRef}
					type="button"
					onClick={onClose}
					className="inline-flex shrink-0 items-center gap-2 rounded-lg border border-white/30 bg-white/10 px-4 py-2 text-sm font-semibold text-white transition hover:bg-white/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
				>
					Close
					<svg aria-hidden="true" viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
						<path d="M5 5l10 10M15 5L5 15" />
					</svg>
				</button>
			</div>
			<iframe
				src={src}
				title="Campus AI product tour, fullscreen"
				className="min-h-0 w-full flex-1 rounded-xl border border-white/10 bg-white dark:bg-slate-950"
			/>
		</div>,
		document.body,
	)
}

export default function ProductTour() {
	const [role, setRole] = useState<string>("full")
	const [fullscreen, setFullscreen] = useState(false)
	const openerRef = useRef<HTMLButtonElement>(null)
	const src = `${DEMO_SRC}?tour=${role}`

	const close = useCallback(() => {
		setFullscreen(false)
		// The opener is inert until the dialog unmounts; focus it afterwards.
		requestAnimationFrame(() => openerRef.current?.focus())
	}, [])

	return (
		<section
			aria-labelledby="product-title"
			id="product"
			className="scroll-mt-20 border-y border-slate-200 bg-slate-100/70 py-16 dark:border-white/10 dark:bg-slate-900/40 sm:py-20"
		>
			<div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
				<div className="mx-auto max-w-3xl text-center">
					<p className="text-sm font-semibold uppercase tracking-[0.14em] text-indigo-600 dark:text-indigo-400">Product</p>
					<h2 id="product-title" className="mt-3 text-3xl font-semibold tracking-tight text-slate-950 text-balance dark:text-white sm:text-4xl">
						See the product, role by role
					</h2>
					<p className="mt-3 text-base leading-7 text-slate-600 text-pretty dark:text-slate-400">
						A guided preview of the Available workflows for each role. It uses sample data only, with no real
						students, companies or results. Pilot modules are not included.
					</p>
				</div>

				<div role="group" aria-label="Choose a role for the tour" className="mt-8 flex flex-wrap justify-center gap-2">
					{TOUR_ROLE_OPTIONS.map((option) => {
						const active = role === option.id
						return (
							<button
								key={option.id}
								type="button"
								aria-pressed={active}
								onClick={() => setRole(option.id)}
								title={option.desc}
								className={`rounded-full border px-4 py-2 text-sm font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 dark:focus-visible:ring-offset-slate-900 ${
									active
										? "border-indigo-600 bg-indigo-600 text-white dark:border-indigo-500 dark:bg-indigo-500"
										: "border-slate-300 bg-white text-slate-700 hover:border-indigo-300 hover:text-indigo-700 dark:border-white/15 dark:bg-slate-900 dark:text-slate-300 dark:hover:border-indigo-400/50 dark:hover:text-white"
								}`}
							>
								{option.label}
							</button>
						)
					})}
				</div>

				<div className="mx-auto mt-8 max-w-5xl rounded-2xl border border-slate-200 bg-white p-1.5 shadow-2xl shadow-slate-900/10 dark:border-white/10 dark:bg-slate-900 dark:shadow-black/40 sm:p-2">
					<div className="overflow-hidden rounded-xl border border-slate-200 dark:border-white/10">
						<div className="flex items-center gap-2 border-b border-slate-200 bg-slate-50 px-3 py-2 dark:border-white/10 dark:bg-slate-950/60 sm:px-4">
							<span aria-hidden="true" className="hidden h-2.5 w-2.5 rounded-full bg-slate-300 dark:bg-white/20 sm:block" />
							<span aria-hidden="true" className="hidden h-2.5 w-2.5 rounded-full bg-slate-300 dark:bg-white/20 sm:block" />
							<span aria-hidden="true" className="hidden h-2.5 w-2.5 rounded-full bg-slate-300 dark:bg-white/20 sm:block" />
							<span className="truncate text-xs font-medium text-slate-500 dark:text-slate-400 sm:ml-2">
								Product tour · sample data
							</span>
							<button
								ref={openerRef}
								type="button"
								onClick={() => setFullscreen(true)}
								className="ml-auto shrink-0 rounded-md px-2 py-1 text-xs font-semibold text-indigo-700 transition hover:bg-indigo-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:text-indigo-300 dark:hover:bg-white/10"
							>
								Open fullscreen
							</button>
						</div>
						<iframe
							key={src}
							src={src}
							title="Campus AI product tour"
							loading="lazy"
							className="block h-[480px] w-full bg-white dark:bg-slate-950 sm:h-[540px] lg:h-[600px]"
						/>
					</div>
				</div>
				<p className="mt-4 text-center text-xs text-slate-500 dark:text-slate-400">
					Use the controls under the preview to pause, go back or skip. It does not play automatically if your device asks
					for reduced motion.
				</p>
			</div>

			{fullscreen ? <FullscreenTour src={src} onClose={close} /> : null}
		</section>
	)
}
