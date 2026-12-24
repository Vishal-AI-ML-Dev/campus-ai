"use client"

// CA-06.18-.22: verified student portfolio + edits of the student's own
// records that are not verified yet. The "Verified" badge comes only from the
// server's verification status; a verified record is read-only here (the
// server refuses changes with 409). Editing a record a teacher already
// reviewed sends it back for review (the previous review is kept in the audit
// log). New records are still added on the existing Skills / Projects /
// Activities / Internships pages.

import { useState, type FormEvent } from "react"
import Link from "next/link"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { ErrorState, LoadingState } from "@/components/ui/states"
import { Card, Field, Notice, inputClass, primaryBtn, secondaryBtn, useAction } from "@/components/institute-admin/ui"
import { API, fmtDate, percent, safeHref, urlProblem, verificationLabel, verificationTone } from "./studentCore"
import type { Portfolio, PortfolioItem } from "./studentApi"
import { Stat, ToneBadge } from "./shared"

const GROUPS = [
	{ key: "skills", title: "Skills", path: "skills", add: "/dashboard/skills" },
	{ key: "projects", title: "Projects", path: "projects", add: "/dashboard/projects" },
	{ key: "activities", title: "Activities & achievements", path: "activities", add: "/dashboard/eca" },
	{ key: "internships", title: "Internships", path: "internships", add: "/dashboard/internships" },
] as const

const CHECK_LABELS: Record<string, string> = {
	contact_details: "Phone number in your profile",
	headline_or_bio: "Headline or bio",
	verified_skill: "At least one verified skill",
	verified_project: "At least one verified project",
	activity_or_internship: "A verified activity or internship",
	published_results: "Published results",
}

export default function PortfolioPanel() {
	const res = useApiResource<Portfolio>(`${API}/portfolio`)
	const [showUnverified, setShowUnverified] = useState(true)
	if (res.error) return <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} />
	if (!res.data) return <LoadingState />
	const p = res.data
	return (
		<div className="space-y-4">
			<div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
				<Stat label="Verified records" tone="green"
					value={Object.values(p.counts).reduce((n, c) => n + c.verified, 0)} />
				<Stat label="Pending review" tone="amber" value={Object.values(p.counts).reduce((n, c) => n + c.pending, 0)} />
				<Stat label="CGPA (published)" tone="indigo" value={p.academic.cgpa ?? "—"} />
				<Stat label="Attendance" value={percent(p.academic.attendance_percentage)} />
			</div>
			<Card title={`Profile checklist (${p.completion.done}/${p.completion.total})`}>
				<ul className="grid gap-1 text-sm sm:grid-cols-2">
					{Object.entries(p.completion.checks).map(([k, ok]) => (
						<li key={k} className={ok ? "text-emerald-700 dark:text-emerald-300" : "text-slate-500 dark:text-slate-400"}>
							{ok ? "✓" : "○"} {CHECK_LABELS[k] ?? k}
						</li>
					))}
				</ul>
			</Card>
			<label className="flex items-center gap-2 text-sm">
				<input type="checkbox" checked={showUnverified} onChange={(e) => setShowUnverified(e.target.checked)} />
				Show records that are not verified yet
			</label>
			{GROUPS.map((g) => {
				const items = p[g.key].filter((i) => showUnverified || i.verified)
				return (
					<Card key={g.key} title={g.title} actions={<Link href={g.add} className={secondaryBtn}>Add new</Link>}>
						{items.length === 0 ? (
							<p className="text-sm text-slate-500 dark:text-slate-400">Nothing here yet.</p>
						) : (
							<ul className="divide-y divide-slate-100 dark:divide-white/5">
								{items.map((item) => (
									<PortfolioRow key={`${item.kind}-${item.id}`} item={item} path={g.path} onSaved={res.reload} />
								))}
							</ul>
						)}
					</Card>
				)
			})}
		</div>
	)
}

function PortfolioRow({ item, path, onSaved }: { item: PortfolioItem; path: string; onSaved: () => void }) {
	const [editing, setEditing] = useState(false)
	const href = safeHref(item.evidence_url)
	return (
		<li className="py-3 text-sm">
			<div className="flex flex-wrap items-start justify-between gap-2">
				<div className="min-w-0">
					<p className="font-medium">{item.title}</p>
					{item.subtitle ? <p className="text-xs text-slate-500 dark:text-slate-400">{item.subtitle}</p> : null}
					{item.start_date || item.end_date ? (
						<p className="text-xs text-slate-500 dark:text-slate-400">
							{fmtDate(item.start_date)} – {item.end_date ? fmtDate(item.end_date) : "present"}
						</p>
					) : null}
				</div>
				<ToneBadge tone={verificationTone(item.status)}>
					{item.verified ? "✓ " : ""}
					{verificationLabel(item.status)}
				</ToneBadge>
			</div>
			{item.description ? <p className="mt-1 line-clamp-3 text-slate-600 dark:text-slate-300">{item.description}</p> : null}
			{href ? (
				<a href={href} target="_blank" rel="noopener noreferrer" className="mt-1 inline-block break-all text-xs text-indigo-600 underline dark:text-indigo-300">
					{href}
				</a>
			) : item.evidence_url ? (
				<p className="mt-1 break-all text-xs text-slate-500 dark:text-slate-400">{item.evidence_url}</p>
			) : null}
			{item.reviewed_at ? (
				<p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
					Reviewed {fmtDate(item.reviewed_at)}
					{item.reviewer_name ? ` by ${item.reviewer_name}` : ""}
					{item.review_note ? ` — “${item.review_note}”` : ""}
				</p>
			) : null}
			{item.editable ? (
				editing ? (
					<EditForm item={item} path={path} onDone={(saved) => { setEditing(false); if (saved) onSaved() }} />
				) : (
					<button type="button" className={`${secondaryBtn} mt-2`} onClick={() => setEditing(true)}>
						Edit
					</button>
				)
			) : item.verified ? (
				<p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Verified records are locked; ask your teacher if something needs to change.</p>
			) : null}
		</li>
	)
}

type FieldDef = { name: string; label: string; kind?: "text" | "textarea" | "url" | "date" | "checkbox"; required?: boolean }

const FIELDS: Record<PortfolioItem["kind"], FieldDef[]> = {
	skill: [
		{ name: "name", label: "Skill", required: true },
		{ name: "evidence_url", label: "Evidence link", kind: "url" },
		{ name: "evidence_note", label: "Evidence note", kind: "textarea" },
	],
	project: [
		{ name: "title", label: "Title", required: true },
		{ name: "tech_stack", label: "Tech stack" },
		{ name: "description", label: "Description", kind: "textarea" },
		{ name: "repo_url", label: "Repository link", kind: "url" },
		{ name: "demo_url", label: "Demo link", kind: "url" },
	],
	activity: [
		{ name: "title", label: "Title", required: true },
		{ name: "organization", label: "Organization" },
		{ name: "description", label: "Description", kind: "textarea" },
		{ name: "evidence_url", label: "Evidence link", kind: "url" },
	],
	internship: [
		{ name: "organization", label: "Organization", required: true },
		{ name: "role_title", label: "Role", required: true },
		{ name: "location", label: "Location" },
		{ name: "start_date", label: "Start date", kind: "date" },
		{ name: "end_date", label: "End date", kind: "date" },
		{ name: "is_ongoing", label: "Still ongoing", kind: "checkbox" },
		{ name: "description", label: "Description", kind: "textarea" },
		{ name: "certificate_url", label: "Certificate link", kind: "url" },
	],
}

/** Form values from the server's raw editable fields (never parsed from display text). */
function initialValues(item: PortfolioItem): Record<string, string | boolean> {
	const v: Record<string, string | boolean> = {}
	for (const f of FIELDS[item.kind]) {
		const raw = item.fields[f.name]
		v[f.name] = f.kind === "checkbox" ? Boolean(raw) : typeof raw === "string" ? raw : ""
	}
	return v
}

function EditForm({ item, path, onDone }: { item: PortfolioItem; path: string; onDone: (saved: boolean) => void }) {
	const [values, setValues] = useState(() => initialValues(item))
	const [touched, setTouched] = useState<Set<string>>(new Set())
	const [problem, setProblem] = useState<string | null>(null)
	const action = useAction()
	const set = (name: string, value: string | boolean) => {
		setValues({ ...values, [name]: value })
		setTouched(new Set(touched).add(name))
	}

	async function submit(e: FormEvent) {
		e.preventDefault()
		setProblem(null)
		const body: Record<string, string | boolean | null> = {}
		for (const f of FIELDS[item.kind]) {
			if (!touched.has(f.name)) continue
			const v = values[f.name]
			if (typeof v === "boolean") {
				body[f.name] = v
				continue
			}
			const t = v.trim()
			if (f.required && !t) return setProblem(`${f.label} cannot be empty.`)
			if (f.kind === "url" && t) {
				const p = urlProblem(t)
				if (p) return setProblem(`${f.label}: ${p}`)
			}
			body[f.name] = t === "" ? null : t
		}
		if (Object.keys(body).length === 0) return onDone(false)
		const ok = await action.run("save", () => api.patch(`${API}/portfolio/${path}/${item.id}`, body))
		if (ok) onDone(true)
	}

	return (
		<form onSubmit={submit} noValidate className="mt-3 space-y-2 rounded-xl border border-slate-200 p-3 dark:border-white/10">
			{item.status !== "pending" || item.reviewed_at ? (
				<p className="text-xs text-amber-700 dark:text-amber-300">Saving sends this record back to your teacher for review.</p>
			) : null}
			{FIELDS[item.kind].map((f) =>
				f.kind === "checkbox" ? (
					<label key={f.name} className="flex items-center gap-2 text-sm">
						<input type="checkbox" checked={Boolean(values[f.name])} onChange={(e) => set(f.name, e.target.checked)} />
						{f.label}
					</label>
				) : (
					<Field key={f.name} label={f.label}>
						{f.kind === "textarea" ? (
							<textarea className={inputClass} rows={3} value={String(values[f.name])} onChange={(e) => set(f.name, e.target.value)} />
						) : (
							<input
								className={inputClass}
								type={f.kind === "date" ? "date" : f.kind === "url" ? "url" : "text"}
								required={f.required}
								value={String(values[f.name])}
								onChange={(e) => set(f.name, e.target.value)}
							/>
						)}
					</Field>
				),
			)}
			{problem ? <Notice kind="error">{problem}</Notice> : null}
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			<div className="flex gap-2">
				<button type="submit" className={primaryBtn} disabled={action.busy !== null}>
					{action.busy ? "Saving…" : "Save"}
				</button>
				<button type="button" className={secondaryBtn} onClick={() => onDone(false)}>
					Cancel
				</button>
			</div>
		</form>
	)
}
