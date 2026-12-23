import type { Metadata } from "next"
import Link from "next/link"

export const metadata: Metadata = { title: "Page not found · Campus AI" }

export default function NotFound() {
	return (
		<main className="mx-auto flex w-full max-w-lg flex-1 flex-col items-center justify-center px-6 py-24 text-center">
			<h1 className="text-2xl font-bold">Page not found</h1>
			<p className="mt-2 text-sm text-slate-600 dark:text-slate-300">
				This page doesn&apos;t exist or has moved. Check the address and try again.
			</p>
			<Link
				href="/"
				className="mt-6 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium transition hover:bg-slate-100 dark:border-white/15 dark:hover:bg-white/10"
			>
				Go to the home page
			</Link>
		</main>
	)
}
