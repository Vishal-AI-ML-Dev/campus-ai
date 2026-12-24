"use client"

/**
 * CA-09 M5 (owner decision 2026-12-02): before ANY interview type starts, the
 * student reads what this session sends to the AI and actively chooses.
 *
 * - The checkbox is never pre-ticked; selecting a résumé is not consent, and the
 *   CA-08 Career Intelligence consent is not reused.
 * - "Allow and continue" records `granted` for this session only; then the normal
 *   start screen (text/voice instructions, video lobby or coding round) appears.
 * - "Don't allow" records `declined`: the server cancels the session with no AI
 *   processing, and we explain that.
 * The server enforces the choice on every AI step; this screen only asks.
 */
import { useId, useState, type ReactNode } from "react"
import { useApiResource } from "@/lib/useApiResource"
import { ErrorState, LoadingState, Spinner } from "@/components/ui/states"
import {
	describeError,
	mockInterviewApi,
	type InterviewConsent,
	type InterviewSession,
} from "./mockInterviewApi"

export default function InterviewConsentGate({
	session,
	onNew,
	children,
}: {
	session: InterviewSession
	onNew: () => void
	children: ReactNode
}) {
	const notice = useApiResource<InterviewConsent>(mockInterviewApi.consentPath(session.id), {
		fallbackMessage: "Could not load the AI-processing notice.",
	})
	const [recorded, setRecorded] = useState<InterviewConsent | null>(null)
	const [agreed, setAgreed] = useState(false)
	const [busy, setBusy] = useState<"granted" | "declined" | null>(null)
	const [error, setError] = useState<string | null>(null)
	const checkboxId = useId()

	const current = recorded ?? notice.data
	if (current?.decision === "granted") return <>{children}</>

	if (!current && notice.loading) return <LoadingState message="Loading the AI-processing notice…" />
	if (!current)
		return (
			<ErrorState
				message={notice.error ?? "Could not load the AI-processing notice."}
				onRetry={notice.reload}
				requestId={notice.requestId}
			/>
		)

	if (current.decision === "declined")
		return (
			<section
				aria-labelledby="mi-consent-declined-title"
				className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 sm:p-6 dark:border-white/10 dark:bg-slate-900"
			>
				<h2 id="mi-consent-declined-title" className="text-lg font-semibold">
					AI processing not allowed
				</h2>
				<p role="status" className="text-sm text-slate-700 dark:text-slate-200">
					{current.message ??
						"You chose not to allow AI processing, so this practice interview was cancelled. Nothing from it was sent to the AI."}
				</p>
				<button
					type="button"
					onClick={onNew}
					className="rounded-lg bg-gradient-to-r from-indigo-500 to-violet-500 px-5 py-2 text-sm font-medium text-white"
				>
					Set up a new interview
				</button>
			</section>
		)

	async function decide(decision: "granted" | "declined") {
		if (busy || !current) return
		setBusy(decision)
		setError(null)
		try {
			setRecorded(await mockInterviewApi.recordConsent(session.id, decision, current.notice_version))
		} catch (err) {
			setError(describeError(err, "Could not save your choice. Please try again."))
			notice.reload() // the choice may have been made in another tab, or the notice changed
		} finally {
			setBusy(null)
		}
	}

	return (
		<section
			aria-labelledby="mi-consent-title"
			className="space-y-4 rounded-2xl border border-slate-200 bg-white p-4 sm:p-6 dark:border-white/10 dark:bg-slate-900"
		>
			<div>
				<h2 id="mi-consent-title" className="text-lg font-semibold">
					Before you start: AI processing for this interview
				</h2>
				<p className="mt-2 text-sm text-slate-700 dark:text-slate-200">{current.purpose}</p>
				<p className="mt-1 text-sm text-slate-700 dark:text-slate-200">{current.processor}</p>
			</div>
			<div>
				<h3 className="text-sm font-semibold">What is sent to the AI for this interview</h3>
				<ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-700 dark:text-slate-200">
					{current.data_sent.map((item) => (
						<li key={item}>{item}</li>
					))}
				</ul>
			</div>
			<ul className="list-disc space-y-1 pl-5 text-xs text-slate-500 dark:text-slate-400">
				{current.limits.map((item) => (
					<li key={item}>{item}</li>
				))}
			</ul>
			<label htmlFor={checkboxId} className="flex items-start gap-2 text-sm">
				<input
					id={checkboxId}
					type="checkbox"
					checked={agreed}
					disabled={busy !== null || !current.can_decide}
					onChange={(e) => setAgreed(e.target.checked)}
					className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 dark:text-indigo-300 focus:ring-indigo-500"
				/>
				<span>
					I agree that the information listed above is sent to CampusAI&apos;s AI service and its AI
					provider for this practice interview only.
				</span>
			</label>
			{!current.can_decide ? (
				<div role="status" className="space-y-2 text-sm text-amber-700 dark:text-amber-300">
					<p>{current.message ?? "This interview can no longer be started. Set up a new interview to continue."}</p>
					<button
						type="button"
						onClick={onNew}
						className="rounded-lg bg-gradient-to-r from-indigo-500 to-violet-500 px-4 py-2 text-sm font-medium text-white"
					>
						Set up a new interview
					</button>
				</div>
			) : null}
			{error ? (
				<p role="alert" className="rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300">
					{error}
				</p>
			) : null}
			<div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
				<button
					type="button"
					onClick={() => decide("declined")}
					disabled={busy !== null || !current.can_decide}
					className="rounded-lg border border-slate-200 px-4 py-2 text-sm text-slate-600 hover:border-red-300 hover:text-red-600 disabled:opacity-50 dark:border-white/10 dark:text-slate-300"
				>
					{busy === "declined" ? "Saving…" : "Don't allow"}
				</button>
				<button
					type="button"
					onClick={() => decide("granted")}
					disabled={!agreed || busy !== null || !current.can_decide}
					aria-describedby={agreed ? undefined : `${checkboxId}-hint`}
					className="inline-flex items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-indigo-500 to-violet-500 px-5 py-2 text-sm font-medium text-white disabled:opacity-50"
				>
					{busy === "granted" ? <Spinner /> : null}
					Allow and continue
				</button>
			</div>
			{!agreed && current.can_decide ? (
				<p id={`${checkboxId}-hint`} className="text-right text-xs text-slate-500 dark:text-slate-400">
					Tick the box to allow AI processing, or choose &quot;Don&apos;t allow&quot;.
				</p>
			) : null}
		</section>
	)
}

/** Kept small so the page stays readable: wraps the start screen of a session still in setup. */
export function needsConsentStep(session: InterviewSession): boolean {
	return session.status === "setup"
}

export type { InterviewConsent }
