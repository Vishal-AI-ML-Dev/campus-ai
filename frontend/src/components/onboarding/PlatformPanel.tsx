"use client"

// CampusAI operators: review institute applications and (de)activate institutes.
// Everyone else gets a 404 from the server and sees "not available".

import { useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Badge, Card, ConfirmButton, Field, Notice, inputClass, primaryBtn, secondaryBtn, useAction } from "@/components/institute-admin/ui"

const API = "/institute-applications"
const PAGE = 50

type Application = {
	id: number
	institution_name: string
	slug: string
	contact_name: string
	contact_email: string
	contact_phone: string | null
	website: string | null
	message: string | null
	status: "pending_review" | "more_info_requested" | "approved" | "rejected"
	created_at: string
}
type Detail = {
	application: Application
	events: { action: string; actor_id: number | null; note: string | null; created_at: string }[]
	invite_status: string | null
	accept_path: string | null
}
type Institute = { id: number; name: string; slug: string; is_active: boolean; deactivated_at: string | null }

const LABEL = { pending_review: "Pending review", more_info_requested: "Waiting for applicant", approved: "Approved", rejected: "Rejected" }
const TONE = { pending_review: "amber", more_info_requested: "indigo", approved: "green", rejected: "red" } as const
const when = (iso: string) => new Date(iso).toLocaleString()

function Review({ id }: { id: number }) {
	const res = useApiResource<Detail>(`${API}/${id}`)
	const act = useAction()
	const [note, setNote] = useState("")
	const [slug, setSlug] = useState("")
	const [link, setLink] = useState<string | null>(null)
	if (res.error) return <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} />
	if (!res.data) return <LoadingState />
	const { application: a, events, invite_status } = res.data
	const open = a.status === "pending_review" || a.status === "more_info_requested"

	const send = async (path: string, body: Record<string, string>, done: string) => {
		const ok = await act.run(path, async () => {
			const d = await api.post<Detail>(`${API}/${id}/${path}`, body)
			setLink(d.accept_path ? `${window.location.origin}${d.accept_path}` : null)
		}, done)
		if (ok) {
			setNote("")
			res.reload()
		}
	}
	return (
		<div className="space-y-3 text-sm">
			<dl className="grid gap-1 sm:grid-cols-2">
				<div><dt className="inline font-medium">Code: </dt><dd className="inline">{a.slug}</dd></div>
				<div><dt className="inline font-medium">Contact: </dt><dd className="inline">{a.contact_name}, {a.contact_email}{a.contact_phone ? `, ${a.contact_phone}` : ""}</dd></div>
				<div><dt className="inline font-medium">Website: </dt><dd className="inline">{a.website ? <a href={a.website} target="_blank" rel="noopener noreferrer nofollow" className="text-indigo-600 underline dark:text-indigo-300">{a.website}</a> : "-"}</dd></div>
				<div><dt className="inline font-medium">First-admin invitation: </dt><dd className="inline">{invite_status ?? "none"}</dd></div>
			</dl>
			{a.message ? <p className="whitespace-pre-wrap">{a.message}</p> : null}
			<ol className="list-decimal pl-5 text-slate-600 dark:text-slate-300">
				{events.map((e, i) => <li key={i}>{when(e.created_at)}: {e.action.replaceAll("_", " ")}{e.actor_id === null ? " (applicant)" : ""}{e.note ? `: ${e.note}` : ""}</li>)}
			</ol>
			{open ? (
				<>
					<Field label="Message to the applicant" hint="Needed to reject or to ask for information.">
						<textarea rows={2} maxLength={1000} className={inputClass} value={note} onChange={(e) => setNote(e.target.value)} />
					</Field>
					<Field label="Different institution code (only if the requested one is taken)">
						<input className={inputClass} maxLength={63} value={slug} onChange={(e) => setSlug(e.target.value)} />
					</Field>
					<div className="flex flex-wrap gap-2">
						<ConfirmButton danger={false} label="Approve" prompt="Create this institute and its first-admin invitation?" confirmLabel="Yes, approve" disabled={act.busy !== null} onConfirm={() => send("approve", slug.trim() ? { slug: slug.trim() } : {}, "Approved.")} />
						<button type="button" className={secondaryBtn} disabled={act.busy !== null || note.trim().length < 3} onClick={() => send("request-info", { note }, "The applicant can now answer.")}>Ask for information</button>
						<ConfirmButton label="Reject" prompt="Reject this application?" confirmLabel="Yes, reject" disabled={act.busy !== null || note.trim().length < 3} onConfirm={() => send("reject", { note }, "Rejected.")} />
					</div>
				</>
			) : null}
			{a.status === "approved" && invite_status !== "accepted" ? (
				<ConfirmButton danger={false} label="Create a new invitation link" prompt="The previous link stops working." confirmLabel="Create link" disabled={act.busy !== null} onConfirm={() => send("reissue-invite", {}, "New link created.")} />
			) : null}
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			{act.success ? <Notice kind="success">{act.success}</Notice> : null}
			{link ? (
				<div className="rounded-lg border border-amber-400/50 bg-amber-50 p-3 dark:bg-amber-500/10">
					<p className="font-medium">Send this link privately to {a.contact_email}. It is shown once, works once, and expires in 7 days.</p>
					<p className="mt-1 break-all font-mono text-xs">{link}</p>
				</div>
			) : null}
		</div>
	)
}

function Institutes() {
	const res = useApiResource<Institute[]>(`${API}/institutes?limit=200`)
	const act = useAction()
	const [reason, setReason] = useState("")
	const change = async (i: Institute) => {
		const path = i.is_active ? "deactivate" : "reactivate"
		if (await act.run(`${i.id}`, () => api.post(`${API}/institutes/${i.id}/${path}`, { note: reason }), `${i.name}: ${path}d.`)) {
			setReason("")
			res.reload()
		}
	}
	return (
		<Card title="Institutes">
			<p className="mb-3 text-sm text-slate-600 dark:text-slate-300">
				Deactivating stops new sign-ins at once. People who are already signed in lose access after 30 minutes.
			</p>
			<Field label="Reason (recorded)"><input className={inputClass} maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			{act.success ? <Notice kind="success">{act.success}</Notice> : null}
			{res.error ? <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} /> : null}
			<ul className="mt-3 divide-y divide-slate-200 text-sm dark:divide-white/10">
				{res.data?.map((i) => (
					<li key={i.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
						<span>{i.name} <span className="text-slate-500 dark:text-slate-400">({i.slug})</span></span>
						<span className="flex items-center gap-2">
							<Badge tone={i.is_active ? "green" : "red"}>{i.is_active ? "Active" : "Inactive"}</Badge>
							<ConfirmButton danger={i.is_active} label={i.is_active ? "Deactivate" : "Reactivate"} ariaLabel={`${i.is_active ? "Deactivate" : "Reactivate"} ${i.name}`} prompt={i.is_active ? "Stop access for this institute?" : "Restore access?"} disabled={reason.trim().length < 3 || act.busy !== null} onConfirm={() => change(i)} />
						</span>
					</li>
				))}
			</ul>
		</Card>
	)
}

type Message = { id: number; name: string; email: string; institute: string | null; role: string | null; message: string; created_at: string }

function Messages() {
	const res = useApiResource<Message[]>(`${API}/messages?limit=${PAGE}`)
	const act = useAction()
	const done = async (m: Message) => {
		if (await act.run(`${m.id}`, () => api.post(`${API}/messages/${m.id}/handled`, {}), "Marked as handled.")) res.reload()
	}
	return (
		<Card title="Website messages">
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			{act.success ? <Notice kind="success">{act.success}</Notice> : null}
			{res.error ? <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} /> : null}
			{res.data?.length === 0 ? <EmptyState title="No open messages" /> : null}
			<ul className="divide-y divide-slate-200 text-sm dark:divide-white/10">
				{res.data?.map((m) => (
					<li key={m.id} className="space-y-1 py-3">
						<p className="font-medium">{m.name}, {m.email} <span className="font-normal text-slate-500 dark:text-slate-400">({[m.role, m.institute, when(m.created_at)].filter(Boolean).join(", ")})</span></p>
						<p className="whitespace-pre-wrap break-words">{m.message}</p>
						<button type="button" className={secondaryBtn} disabled={act.busy !== null} aria-label={`Mark message from ${m.name} as handled`} onClick={() => done(m)}>Mark as handled</button>
					</li>
				))}
			</ul>
		</Card>
	)
}

export default function PlatformPanel() {
	const [state, setState] = useState("pending_review")
	const [offset, setOffset] = useState(0)
	const [openId, setOpenId] = useState<number | null>(null)
	const res = useApiResource<Application[]>(`${API}?limit=${PAGE}&offset=${offset}${state ? `&state=${state}` : ""}`)
	if (res.status === 404) return <EmptyState pageTitle title="This page isn't available" description="It is only for CampusAI operators." />
	return (
		<div className="space-y-6">
			<h1 className="text-2xl font-bold">Platform operations</h1>
			<Card title="Institute applications">
				<Field label="Show">
					<select className={inputClass} value={state} onChange={(e) => { setState(e.target.value); setOffset(0); setOpenId(null) }}>
						{Object.entries(LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
						<option value="">All</option>
					</select>
				</Field>
				<div className="mt-3">
					{res.error ? <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} /> : null}
					{res.loading && !res.data ? <LoadingState /> : null}
					{res.data?.length === 0 ? <EmptyState title="No applications here" /> : null}
					<ul className="space-y-3">
						{res.data?.map((a) => (
							<li key={a.id} className="rounded-lg border border-slate-200 p-3 dark:border-white/10">
								<div className="flex flex-wrap items-center justify-between gap-2 text-sm">
									<span className="font-medium">{a.institution_name} <span className="font-normal text-slate-500 dark:text-slate-400">({when(a.created_at)})</span></span>
									<span className="flex items-center gap-2">
										<Badge tone={TONE[a.status]}>{LABEL[a.status]}</Badge>
										<button type="button" className={openId === a.id ? secondaryBtn : primaryBtn} aria-expanded={openId === a.id} aria-label={`${openId === a.id ? "Close" : "Review"} ${a.institution_name}`} onClick={() => setOpenId(openId === a.id ? null : a.id)}>{openId === a.id ? "Close" : "Review"}</button>
									</span>
								</div>
								{openId === a.id ? <div className="mt-3"><Review id={a.id} /></div> : null}
							</li>
						))}
					</ul>
					<div className="mt-3 flex gap-2">
						<button type="button" className={secondaryBtn} disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Newer</button>
						<button type="button" className={secondaryBtn} disabled={(res.data?.length ?? 0) < PAGE} onClick={() => setOffset(offset + PAGE)}>Older</button>
						<button type="button" className={secondaryBtn} onClick={res.reload}>Refresh</button>
					</div>
				</div>
			</Card>
			<Messages />
			<Institutes />
		</div>
	)
}
