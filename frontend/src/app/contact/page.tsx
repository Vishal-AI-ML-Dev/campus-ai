/**
 * Campus AI - public Contact page.
 *
 * Place this file at: src/app/contact/page.tsx
 *
 * Server component (SEO) wrapping the client <ContactForm/>.
 */

import type { Metadata } from "next"
import MarketingShell from "@/components/MarketingShell"
import ContactForm from "@/components/ContactForm"

export const metadata: Metadata = {
	title: "Contact — Campus AI",
	description:
		"Send the Campus AI team a message about your institute.",
}

export default function ContactPage() {
	return (
		<MarketingShell>
			<section className="mx-auto max-w-4xl px-6 py-20">
				<div className="grid gap-10 md:grid-cols-2">
					<div>
						<h1 className="text-4xl font-bold sm:text-5xl">Let's talk</h1>
						<p className="mt-4 text-lg text-slate-600 dark:text-slate-300">
							Tell us a little about your institute and what you would like to
							know. Messages are stored for the Campus AI team to review.
						</p>
						<ul className="mt-8 space-y-3 text-sm text-slate-600 dark:text-slate-300">
							<li className="flex gap-2">
								<span aria-hidden="true" className="text-indigo-600 dark:text-indigo-300">→</span>
								Which modules fit your institute
							</li>
							<li className="flex gap-2">
								<span aria-hidden="true" className="text-indigo-600 dark:text-indigo-300">→</span>
								How Pilot modules are switched on
							</li>
							<li className="flex gap-2">
								<span aria-hidden="true" className="text-indigo-600 dark:text-indigo-300">→</span>
								How accounts are set up for staff and students
							</li>
						</ul>
					</div>
					<ContactForm />
				</div>
			</section>
		</MarketingShell>
	)
}
