import { STATUS_HELP, STATUS_LABEL, type FeatureStatus } from "@/components/landing/landingContent"

const TONE: Record<FeatureStatus, string> = {
	available:
		"border-emerald-600/25 bg-emerald-50 text-emerald-800 dark:border-emerald-400/30 dark:bg-emerald-400/10 dark:text-emerald-300",
	pilot:
		"border-amber-600/25 bg-amber-50 text-amber-800 dark:border-amber-400/30 dark:bg-amber-400/10 dark:text-amber-300",
	"in-testing":
		"border-sky-600/25 bg-sky-50 text-sky-800 dark:border-sky-400/30 dark:bg-sky-400/10 dark:text-sky-300",
	planned:
		"border-slate-400/40 bg-slate-100 text-slate-700 dark:border-white/15 dark:bg-white/5 dark:text-slate-300",
}

const DOT: Record<FeatureStatus, string> = {
	available: "bg-emerald-500",
	pilot: "bg-amber-500",
	"in-testing": "bg-sky-500",
	planned: "bg-slate-400",
}

/** Feature-status pill. The label is text (never colour alone). */
export default function StatusBadge({ status, className = "" }: { status: FeatureStatus; className?: string }) {
	return (
		<span
			title={STATUS_HELP[status]}
			className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-medium ${TONE[status]} ${className}`}
		>
			<span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${DOT[status]}`} />
			{STATUS_LABEL[status]}
		</span>
	)
}
