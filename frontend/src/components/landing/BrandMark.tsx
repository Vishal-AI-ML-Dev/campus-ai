import Link from "next/link"

/** Campus AI logo + wordmark (links home). */
export default function BrandMark({ className = "" }: { className?: string }) {
	return (
		<Link
			href="/"
			className={`inline-flex items-center gap-2.5 rounded-lg font-semibold tracking-tight focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 ${className}`}
		>
			<span
				aria-hidden="true"
				className="grid h-8 w-8 place-items-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 text-sm font-bold text-white shadow-sm shadow-indigo-500/30"
			>
				C
			</span>
			<span className="text-[17px] text-slate-900 dark:text-white">Campus AI</span>
		</Link>
	)
}
