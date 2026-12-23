"use client"

// CA-08 module A: grounded AI Career Mentor with citations, conversation
// history (own only), continue / new / delete. Needs AI consent.

import { useEffect, useRef, useState } from "react"
import { api, ApiError } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Card, ConfirmButton, Notice, inputClass, primaryBtn, secondaryBtn } from "@/components/institute-admin/ui"
import { API, fmtDateTime, splitCitations } from "./careerCore"
import type { ConsentState, ConversationDetail, ConversationMessage, ConversationSummary, MentorAnswer } from "./careerApi"
import { AiLabel, Citations, GroundingBadge } from "./shared"

const SUGGESTIONS = [
	"What skills am I missing for a backend role?",
	"What does my institute require to register for placement drives?",
	"Which project should I build next?",
	"How can I make my résumé stronger?",
]

function Answer({ m }: { m: ConversationMessage }) {
	const refs = m.citations.map((c) => c.ref)
	return (
		<div className="space-y-2">
			<div className="flex flex-wrap items-center gap-2">
				<AiLabel />
				<GroundingBadge grounding={m.grounding} />
				{m.used_profile_context ? <span className="text-xs text-slate-500 dark:text-slate-400">used your profile context</span> : null}
			</div>
			<p className="whitespace-pre-wrap text-sm leading-relaxed">
				{splitCitations(m.content, refs).map((part, i) =>
					part.ref ? (
						<sup key={i} className="mx-0.5 font-semibold text-indigo-600 dark:text-indigo-300">{part.text}</sup>
					) : (
						<span key={i}>{part.text}</span>
					),
				)}
			</p>
			{m.notes.length ? (
				<ul className="space-y-1 rounded-lg bg-amber-50 p-2 text-xs text-amber-800 dark:bg-amber-500/10 dark:text-amber-200">
					{m.notes.map((n) => (
						<li key={n}>{n}</li>
					))}
				</ul>
			) : null}
			<Citations citations={m.citations} />
		</div>
	)
}

export default function MentorPanel({ consent, onNeedConsent }: { consent: ConsentState | null; onNeedConsent: () => void }) {
	const list = useApiResource<ConversationSummary[]>(`${API}/mentor/conversations?limit=50`)
	const [active, setActive] = useState<number | null>(null)
	const [thread, setThread] = useState<ConversationDetail | null>(null)
	const [threadError, setThreadError] = useState<string | null>(null)
	const [question, setQuestion] = useState("")
	const [busy, setBusy] = useState(false)
	const [error, setError] = useState<string | null>(null)
	const bottom = useRef<HTMLDivElement>(null)

	useEffect(() => {
		if (active === null) {
			setThread(null)
			return
		}
		let live = true
		setThreadError(null)
		api.get<ConversationDetail>(`${API}/mentor/conversations/${active}`)
			.then((d) => live && setThread(d))
			.catch((e) => live && setThreadError(e instanceof ApiError ? e.message : "Could not load the conversation."))
		return () => {
			live = false
		}
	}, [active])

	useEffect(() => {
		bottom.current?.scrollIntoView?.({ block: "end" })
	}, [thread?.messages.length])

	if (!consent?.ai_processing) {
		return (
			<Card title="AI Career Mentor">
				<EmptyState title="AI consent needed" description="The mentor sends your question to an external AI provider, so it is off until you agree to the AI privacy notice." />
				<div className="mt-3 text-center">
					<button type="button" className={primaryBtn} onClick={onNeedConsent}>Review the AI privacy notice</button>
				</div>
			</Card>
		)
	}

	async function ask(q: string) {
		const text = q.trim()
		if (!text || busy) return
		setBusy(true)
		setError(null)
		try {
			const r = await api.post<MentorAnswer>(`${API}/mentor/ask`, { question: text, conversation_id: active })
			const now = new Date().toISOString()
			const userMsg: ConversationMessage = { id: -r.message_id, role: "user", content: text, created_at: now, grounding: null, citations: [], notes: [], used_profile_context: null }
			const aiMsg: ConversationMessage = { id: r.message_id, role: "assistant", content: r.answer, created_at: now, grounding: r.grounding, citations: r.citations, notes: r.notes, used_profile_context: r.used_profile_context }
			setThread((t) => (t && t.id === r.conversation_id ? { ...t, messages: [...t.messages, userMsg, aiMsg] } : { id: r.conversation_id, title: text, created_at: now, updated_at: now, messages: [userMsg, aiMsg] }))
			setActive(r.conversation_id)
			setQuestion("")
			list.reload()
		} catch (e) {
			setError(e instanceof ApiError ? e.message : "The mentor could not answer. Please try again.")
		} finally {
			setBusy(false)
		}
	}

	return (
		<div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
			<Card title="Conversations" actions={<button type="button" className={secondaryBtn} onClick={() => setActive(null)}>New</button>}>
				{list.error ? <ErrorState message={list.error} requestId={list.requestId} onRetry={list.reload} /> : null}
				{!list.data && !list.error ? <LoadingState /> : null}
				{list.data && list.data.length === 0 ? <p className="text-sm text-slate-500 dark:text-slate-400">No conversations yet.</p> : null}
				<ul className="space-y-1">
					{(list.data ?? []).map((c) => (
						<li key={c.id}>
							<button type="button" onClick={() => setActive(c.id)}
								className={`w-full rounded-lg px-2 py-1.5 text-left text-sm ${active === c.id ? "bg-indigo-50 font-medium text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-200" : "hover:bg-slate-100 dark:hover:bg-white/5"}`}>
								<span className="line-clamp-2">{c.title}</span>
								<span className="block text-xs text-slate-500 dark:text-slate-400">{fmtDateTime(c.updated_at)}</span>
							</button>
						</li>
					))}
				</ul>
			</Card>
			<Card title={thread ? thread.title : "New conversation"} actions={thread ? (
				<ConfirmButton label="Delete" prompt="Delete this conversation?" onConfirm={async () => {
					try {
						await api.delete(`${API}/mentor/conversations/${thread.id}`)
						setActive(null)
						list.reload()
					} catch (e) {
						setError(e instanceof ApiError ? e.message : "Could not delete the conversation.")
					}
				}} />
			) : null}>
				<p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
					Answers come from an AI model. Facts from your institute&apos;s documents are cited; everything else is general
					guidance. The mentor never guarantees jobs, salaries or placements.
				</p>
				{threadError ? <Notice kind="error">{threadError}</Notice> : null}
				<div className="max-h-[32rem] space-y-4 overflow-y-auto" aria-live="polite">
					{!thread ? (
						<div className="flex flex-wrap gap-2">
							{SUGGESTIONS.map((s) => (
								<button key={s} type="button" className={secondaryBtn} onClick={() => ask(s)} disabled={busy}>{s}</button>
							))}
						</div>
					) : (
						thread.messages.map((m) =>
							m.role === "user" ? (
								<div key={m.id} className="ml-auto max-w-[85%] rounded-2xl bg-indigo-600 px-3 py-2 text-sm text-white">{m.content}</div>
							) : (
								<div key={m.id} className="max-w-[95%] rounded-2xl border border-slate-200 p-3 dark:border-white/10"><Answer m={m} /></div>
							),
						)
					)}
					{busy ? <p className="text-sm text-slate-500 dark:text-slate-400" role="status">The mentor is thinking…</p> : null}
					<div ref={bottom} />
				</div>
				<form className="mt-4 flex flex-col gap-2 sm:flex-row" onSubmit={(e) => { e.preventDefault(); void ask(question) }}>
					<label className="sr-only" htmlFor="career-question">Your question</label>
					<textarea id="career-question" className={`${inputClass} min-h-[3rem] flex-1`} maxLength={2000} value={question}
						onChange={(e) => setQuestion(e.target.value)} placeholder="Ask about careers, skills, projects or your institute's placement rules…" />
					<button type="submit" className={primaryBtn} disabled={busy || !question.trim()}>{busy ? "Asking…" : "Ask"}</button>
				</form>
				{error ? <Notice kind="error">{error}</Notice> : null}
			</Card>
		</div>
	)
}
