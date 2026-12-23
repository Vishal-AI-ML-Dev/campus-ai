/**
 * Campus AI - public Pricing page.
 *
 * Owner decision (Milestone 2): "Contact us only". No tiers, prices, limits,
 * support levels or other commitments are published here.
 */

import Link from "next/link"
import type { Metadata } from "next"
import MarketingShell from "@/components/MarketingShell"

export const metadata: Metadata = {
	title: "Pricing — Campus AI",
	description: "Contact the Campus AI team about pricing for your institute.",
}

export default function PricingPage() {
	return (
		<MarketingShell>
			<section className="mx-auto max-w-2xl px-6 py-20 text-center sm:py-28">
				<h1 className="text-4xl font-semibold tracking-tight text-balance sm:text-5xl">Contact us for pricing</h1>
				<p className="mt-4 text-lg text-slate-600 text-pretty dark:text-slate-300">
					We don&apos;t publish prices. Tell us about your institute and the modules you are interested in.
				</p>
				<div className="mt-8 flex flex-col justify-center gap-3 sm:flex-row">
					<Link
						href="/contact"
						className="inline-flex items-center justify-center rounded-xl bg-indigo-600 px-6 py-3 text-sm font-semibold text-white transition hover:bg-indigo-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 dark:focus-visible:ring-offset-slate-950"
					>
						Contact us
					</Link>
					<Link
						href="/#features"
						className="inline-flex items-center justify-center rounded-xl border border-slate-300 px-6 py-3 text-sm font-semibold transition hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:border-white/15 dark:hover:bg-white/10"
					>
						See the features
					</Link>
				</div>
			</section>
		</MarketingShell>
	)
}
