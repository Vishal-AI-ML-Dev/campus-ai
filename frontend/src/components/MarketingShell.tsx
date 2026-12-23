/**
 * Campus AI - Marketing chrome (header + footer) wrapper.
 *
 * Wrap every public marketing page in <MarketingShell> so the nav and footer
 * stay consistent. Auth pages (/login, /dashboard) do NOT use this.
 *
 * Footer links point only at pages that exist. There is no privacy or terms
 * page yet, so none is linked.
 */

import Link from "next/link"
import type { ReactNode } from "react"
import BrandMark from "@/components/landing/BrandMark"
import SiteHeader from "@/components/landing/SiteHeader"

type FooterColumn = { title: string; links: { label: string; href: string }[] }

const FOOTER_COLUMNS: FooterColumn[] = [
	{
		title: "Product",
		links: [
			{ label: "How it works", href: "/#how-it-works" },
			{ label: "Features", href: "/#features" },
			{ label: "Product tour", href: "/#product" },
			{ label: "Pricing", href: "/pricing" },
			{ label: "Responsible AI", href: "/#responsible-ai" },
			{ label: "FAQ", href: "/#faq" },
		],
	},
	{
		title: "Roles",
		links: [
			{ label: "Students", href: "/for-students" },
			{ label: "Teachers", href: "/for-teachers" },
			{ label: "Placement teams", href: "/for-tpos" },
			{ label: "Administrators", href: "/for-admins" },
		],
	},
	{
		title: "Account",
		links: [
			{ label: "Sign in", href: "/login" },
			{ label: "Request to join an institute", href: "/register" },
			{ label: "Contact", href: "/contact" },
		],
	},
]

export default function MarketingShell({ children }: { children: ReactNode }) {
	return (
		<div className="flex min-h-screen flex-col bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
			<SiteHeader />

			<main id="main" className="flex-1 overflow-x-clip">
				{children}
			</main>

			<footer className="border-t border-slate-200 bg-white dark:border-white/10 dark:bg-slate-950">
				{/* Two link columns on phones, with the brand row on top. */}
				<div className="mx-auto grid max-w-7xl grid-cols-2 gap-x-6 gap-y-8 px-4 py-10 sm:px-6 sm:py-12 md:grid-cols-[1.4fr_repeat(3,1fr)] md:gap-10 lg:px-8">
					<div className="col-span-2 max-w-xs md:col-span-1">
						<BrandMark />
						<p className="mt-3 text-sm leading-6 text-slate-600 dark:text-slate-400">
							One platform for attendance, academics, student development, placements and AI career preparation.
						</p>
					</div>
					{FOOTER_COLUMNS.map((column) => (
						<nav key={column.title} aria-label={`${column.title} links`}>
							<h2 className="text-sm font-semibold text-slate-900 dark:text-white">{column.title}</h2>
							<ul className="mt-3 space-y-2.5 text-sm">
								{column.links.map((link) => (
									<li key={link.href}>
										<Link
											href={link.href}
											className="rounded text-slate-600 transition-colors hover:text-slate-950 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:text-slate-400 dark:hover:text-white"
										>
											{link.label}
										</Link>
									</li>
								))}
							</ul>
						</nav>
					))}
				</div>
				<div className="border-t border-slate-200 dark:border-white/10">
					<div className="mx-auto flex max-w-7xl flex-col gap-2 px-4 py-6 text-xs text-slate-500 dark:text-slate-400 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
						<p>© {new Date().getFullYear()} Campus AI. All rights reserved.</p>
						<p>Feature availability depends on the status label shown and on your institute&apos;s setup.</p>
					</div>
				</div>
			</footer>
		</div>
	)
}
