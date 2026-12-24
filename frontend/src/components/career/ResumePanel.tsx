"use client"

// CA-08 module G: résumé builder. Drafts start from the student's own records;
// the server re-checks every "verified" label on save. AI suggestions are never
// applied automatically: the student applies them, and suggestions that add new
// facts must be confirmed before they are printed.

import { useEffect, useState } from "react"
import { api, ApiError } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Card, ConfirmButton, Field, Notice, inputClass, primaryBtn, secondaryBtn, useAction } from "@/components/institute-admin/ui"
import { DownloadBlobButton } from "@/components/student/shared"
import {
	API,
	ASSISTABLE,
	SECTION_FIELDS,
	SOURCE_LABEL,
	TEMPLATES,
	blankItem,
	fmtDateTime,
	moveItem,
	printable,
} from "./careerCore"
import type { AssistResult, ConsentState, ResumeDraft, ResumeItem, ResumeSection, ResumeSummary } from "./careerApi"
import { AiLabel, ToneBadge } from "./shared"

function newId(): string {
	return Math.random().toString(36).slice(2, 12)
}

function CreateForm({ onCreated }: { onCreated: (d: ResumeDraft) => void }) {
	const [title, setTitle] = useState("My résumé")
	const [role, setRole] = useState("")
	const [template, setTemplate] = useState<ResumeDraft["template"]>("classic")
	const [unverified, setUnverified] = useState(false)
	const act = useAction()
	return (
		<Card title="New résumé">
			<p className="mb-3 text-sm text-slate-600 dark:text-slate-300">
				CampusAI fills the draft from your own records. Verified items are labelled; nothing is invented.
			</p>
			<div className="grid gap-3 sm:grid-cols-3">
				<Field label="Title"><input className={inputClass} maxLength={150} value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
				<Field label="Target role (optional)"><input className={inputClass} maxLength={120} value={role} onChange={(e) => setRole(e.target.value)} /></Field>
				<Field label="Template">
					<select className={inputClass} value={template} onChange={(e) => setTemplate(e.target.value as ResumeDraft["template"])}>
						{TEMPLATES.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
					</select>
				</Field>
			</div>
			<label className="mt-3 flex items-start gap-2 text-sm">
				<input type="checkbox" className="mt-1" checked={unverified} onChange={(e) => setUnverified(e.target.checked)} />
				<span>Also include my records that are not verified yet (they stay labelled as self-reported).</span>
			</label>
			<button type="button" className={`${primaryBtn} mt-3`} disabled={!title.trim() || act.busy !== null}
				onClick={() => act.run("create", async () => {
					onCreated(await api.post<ResumeDraft>(`${API}/resumes`, { title: title.trim(), target_role: role.trim() || null, template, include_unverified: unverified }))
				})}>
				{act.busy ? "Creating…" : "Create from my profile"}
			</button>
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
		</Card>
	)
}

function AssistBox({ draftId, section, item, onApply }: { draftId: number; section: string; item: ResumeItem; onApply: (text: string, field: string, confirmed: boolean) => void }) {
	const [result, setResult] = useState<AssistResult | null>(null)
	const [confirm, setConfirm] = useState(false)
	const [style, setStyle] = useState<"improve" | "concise" | "action_verbs">("improve")
	const act = useAction()
	return (
		<div className="mt-2 rounded-lg border border-violet-200 bg-violet-50/50 p-2 text-sm dark:border-violet-500/30 dark:bg-violet-500/5">
			<div className="flex flex-wrap items-center gap-2">
				<AiLabel>AI wording help</AiLabel>
				<select aria-label="Suggestion style" className="rounded border border-slate-200 bg-white px-2 py-1 text-xs dark:border-white/10 dark:bg-slate-900" value={style}
					onChange={(e) => setStyle(e.target.value as typeof style)}>
					<option value="improve">Clearer</option>
					<option value="concise">Shorter</option>
					<option value="action_verbs">Action verbs</option>
				</select>
				<button type="button" className={secondaryBtn} disabled={act.busy !== null}
					onClick={() => act.run("assist", async () => {
						setConfirm(false)
						setResult(await api.post<AssistResult>(`${API}/resumes/${draftId}/assist`, { section_key: section, item_id: item.id, style }))
					})}>
					{act.busy ? "Thinking…" : "Suggest wording"}
				</button>
			</div>
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			{result ? (
				<div className="mt-2 space-y-2">
					<p className="whitespace-pre-wrap rounded bg-white p-2 dark:bg-slate-900">{result.suggestion}</p>
					{result.requires_confirmation ? (
						<div className="rounded bg-amber-50 p-2 text-xs text-amber-900 dark:bg-amber-500/10 dark:text-amber-200">
							<p className="font-semibold">This suggestion adds details that are not in your entry:</p>
							<ul className="ml-4 list-disc">{result.new_claims.map((c) => <li key={`${c.kind}-${c.text}`}>{c.text} ({c.kind})</li>)}</ul>
							<label className="mt-1 flex items-start gap-2">
								<input type="checkbox" className="mt-0.5" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
								<span>I confirm these details are true. (Unconfirmed suggestions are left out of the PDF.)</span>
							</label>
						</div>
					) : <p className="text-xs text-emerald-700 dark:text-emerald-300">No new facts detected; please still read it before using it.</p>}
					<div className="flex gap-2">
						<button type="button" className={secondaryBtn} onClick={() => { onApply(result.suggestion, result.field, !result.requires_confirmation || confirm); setResult(null) }}>Use this text</button>
						<button type="button" className={secondaryBtn} onClick={() => setResult(null)}>Discard</button>
					</div>
				</div>
			) : null}
		</div>
	)
}

function Editor({ draft, consent, onSaved, onDeleted, onDuplicated }: {
	draft: ResumeDraft
	consent: ConsentState | null
	onSaved: (d: ResumeDraft) => void
	onDeleted: () => void
	onDuplicated: (d: ResumeDraft) => void
}) {
	const [title, setTitle] = useState(draft.title)
	const [role, setRole] = useState(draft.target_role ?? "")
	const [template, setTemplate] = useState(draft.template)
	const [sections, setSections] = useState<ResumeSection[]>(draft.sections)
	const [dirty, setDirty] = useState(false)
	const [preview, setPreview] = useState(false)
	const act = useAction()
	useEffect(() => {
		setTitle(draft.title)
		setRole(draft.target_role ?? "")
		setTemplate(draft.template)
		setSections(draft.sections)
		setDirty(false)
	}, [draft])

	const update = (next: ResumeSection[]) => {
		setSections(next)
		setDirty(true)
	}
	const setItem = (si: number, ii: number, patch: Partial<ResumeItem>) =>
		update(sections.map((s, i) => (i !== si ? s : { ...s, items: s.items.map((it, j) => (j !== ii ? it : { ...it, ...patch })) })))
	const save = () => act.run("save", async () => {
		const d = await api.put<ResumeDraft>(`${API}/resumes/${draft.id}`, { version: draft.version, title: title.trim(), target_role: role.trim() || null, template, sections })
		onSaved(d)
	}, "Saved.")
	const unconfirmed = sections.flatMap((s) => s.items).filter((i) => !printable(i)).length

	return (
		<Card title={`Editing: ${draft.title}`} actions={
			<span className="flex flex-wrap gap-2">
				<button type="button" className={secondaryBtn} onClick={() => setPreview(!preview)}>{preview ? "Edit" : "Preview"}</button>
				<DownloadBlobButton path={dirty ? null : `${API}/resumes/${draft.id}/pdf`} filename={`${draft.title.replace(/[^\w-]+/g, "-").toLowerCase() || "resume"}.pdf`} label={dirty ? "Save before export" : "Export PDF"} />
				<button type="button" className={secondaryBtn} disabled={act.busy !== null}
					onClick={() => act.run("dup", async () => onDuplicated(await api.post<ResumeDraft>(`${API}/resumes/${draft.id}/duplicate`)), "Copied as a new version.")}>Duplicate</button>
				<ConfirmButton label="Delete" prompt="Delete this résumé?" onConfirm={() => act.run("del", async () => { await api.delete(`${API}/resumes/${draft.id}`); onDeleted() })} />
			</span>
		}>
			<div className="grid gap-3 sm:grid-cols-3">
				<Field label="Title"><input className={inputClass} maxLength={150} value={title} onChange={(e) => { setTitle(e.target.value); setDirty(true) }} /></Field>
				<Field label="Target role"><input className={inputClass} maxLength={120} value={role} onChange={(e) => { setRole(e.target.value); setDirty(true) }} /></Field>
				<Field label="Template">
					<select className={inputClass} value={template} onChange={(e) => { setTemplate(e.target.value as ResumeDraft["template"]); setDirty(true) }}>
						{TEMPLATES.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
					</select>
				</Field>
			</div>
			{unconfirmed ? <Notice kind="error">{unconfirmed} AI suggestion(s) are not confirmed and will be left out of the PDF and ATS analysis.</Notice> : null}
			{preview ? (
				<div className="mt-4 rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-900 dark:border-white/10" aria-label="Résumé preview">
					{sections.filter((s) => s.visible).map((s) => {
						const items = s.items.filter((i) => printable(i) && Object.values(i.fields).some((v) => v))
						if (!items.length) return null
						if (s.key === "personal") {
							const f = items[0].fields
							return <div key={s.key}><p className="text-xl font-bold">{f.name}</p><p>{f.headline}</p><p className="text-xs text-slate-600">{[f.email, f.phone, f.location].filter(Boolean).join(" · ")}</p></div>
						}
						return (
							<div key={s.key} className="mt-3">
								<p className="border-b border-slate-300 font-semibold uppercase tracking-wide text-indigo-900">{s.title}</p>
								{s.key === "skills" ? <p>{items.map((i) => i.fields.name).join(", ")}</p> : items.map((i) => (
									<div key={i.id} className="mt-1">
										{SECTION_FIELDS[s.key].map((f) => i.fields[f.field] ? <p key={f.field} className={f.long ? "" : f === SECTION_FIELDS[s.key][0] ? "font-medium" : "text-xs text-slate-600"}>{i.fields[f.field]}</p> : null)}
									</div>
								))}
							</div>
						)
					})}
				</div>
			) : (
				<div className="mt-4 space-y-4">
					{sections.map((s, si) => (
						<div key={s.key} className="rounded-xl border border-slate-200 p-3 dark:border-white/10">
							<div className="flex flex-wrap items-center justify-between gap-2">
								<input aria-label={`Section title ${s.key}`} className="rounded border border-transparent bg-transparent text-sm font-semibold hover:border-slate-200 dark:hover:border-white/10" value={s.title} maxLength={80}
									onChange={(e) => update(sections.map((x, i) => (i === si ? { ...x, title: e.target.value } : x)))} />
								<span className="flex flex-wrap gap-1">
									<label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={s.visible} onChange={(e) => update(sections.map((x, i) => (i === si ? { ...x, visible: e.target.checked } : x)))} />Show</label>
									<button type="button" className={secondaryBtn} aria-label={`Move ${s.title} up`} disabled={si === 0} onClick={() => update(moveItem(sections, si, -1))}>↑</button>
									<button type="button" className={secondaryBtn} aria-label={`Move ${s.title} down`} disabled={si === sections.length - 1} onClick={() => update(moveItem(sections, si, 1))}>↓</button>
									{s.key !== "personal" ? <button type="button" className={secondaryBtn} onClick={() => update(sections.map((x, i) => (i === si ? { ...x, items: [...x.items, blankItem(s.key, newId())] } : x)))}>Add entry</button> : null}
								</span>
							</div>
							{s.items.length === 0 ? <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">No entries.</p> : null}
							{s.items.map((it, ii) => {
								const src = SOURCE_LABEL[it.source]
								return (
									<div key={it.id} className="mt-2 rounded-lg bg-slate-50 p-2 dark:bg-white/5">
										<div className="mb-1 flex flex-wrap items-center justify-between gap-2">
											<span className="flex flex-wrap items-center gap-2">
												<ToneBadge tone={src.tone}>{src.text}</ToneBadge>
												{it.source === "ai_suggestion" ? (
													<label className="flex items-center gap-1 text-xs">
														<input type="checkbox" checked={it.confirmed} onChange={(e) => setItem(si, ii, { confirmed: e.target.checked })} />
														I confirm this is accurate
													</label>
												) : null}
											</span>
											<span className="flex gap-1">
												<button type="button" className={secondaryBtn} aria-label="Move entry up" disabled={ii === 0}
													onClick={() => update(sections.map((x, i) => (i === si ? { ...x, items: moveItem(x.items, ii, -1) } : x)))}>↑</button>
												<button type="button" className={secondaryBtn} aria-label="Move entry down" disabled={ii === s.items.length - 1}
													onClick={() => update(sections.map((x, i) => (i === si ? { ...x, items: moveItem(x.items, ii, 1) } : x)))}>↓</button>
												{s.key !== "personal" ? <button type="button" className={secondaryBtn} onClick={() => update(sections.map((x, i) => (i === si ? { ...x, items: x.items.filter((_, j) => j !== ii) } : x)))}>Remove</button> : null}
											</span>
										</div>
										<div className="grid gap-2 sm:grid-cols-2">
											{SECTION_FIELDS[s.key].map((f) => (
												<label key={f.field} className={`text-xs text-slate-500 ${f.long ? "sm:col-span-2" : ""}`}>
													{f.label}
													{f.long ? (
														<textarea className={`${inputClass} min-h-[4rem]`} maxLength={1500} value={it.fields[f.field] ?? ""}
															onChange={(e) => setItem(si, ii, { fields: { ...it.fields, [f.field]: e.target.value }, ...(it.source === "profile_verified" || it.source === "profile_unverified" ? { source: "student" as const, record_ref: null } : {}) })} />
													) : (
														<input className={inputClass} maxLength={300} value={it.fields[f.field] ?? ""}
															onChange={(e) => setItem(si, ii, { fields: { ...it.fields, [f.field]: e.target.value }, ...(it.source === "profile_verified" || it.source === "profile_unverified" ? { source: "student" as const, record_ref: null } : {}) })} />
													)}
												</label>
											))}
										</div>
										{ASSISTABLE.has(s.key) && consent?.ai_processing ? (
											dirty ? <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Save your changes to get AI wording help for this entry.</p> :
											<AssistBox draftId={draft.id} section={s.key} item={it}
												onApply={(text, field, confirmed) => setItem(si, ii, { fields: { ...it.fields, [field]: text }, source: "ai_suggestion", confirmed, record_ref: null })} />
										) : null}
									</div>
								)
							})}
						</div>
					))}
				</div>
			)}
			<p className="mt-3 text-xs text-slate-500 dark:text-slate-400">Editing a verified entry turns it into text written by you (it is no longer labelled verified). Version {draft.version} · saved {fmtDateTime(draft.updated_at)}.</p>
			<div className="mt-3 flex items-center gap-3">
				<button type="button" className={primaryBtn} disabled={!dirty || !title.trim() || act.busy !== null} onClick={save}>{act.busy === "save" ? "Saving…" : "Save"}</button>
				{!consent?.ai_processing ? <span className="text-xs text-slate-500 dark:text-slate-400">AI wording help appears after you agree to the AI privacy notice.</span> : null}
			</div>
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			{act.success ? <Notice kind="success">{act.success}</Notice> : null}
		</Card>
	)
}

export default function ResumePanel({ consent }: { consent: ConsentState | null }) {
	const list = useApiResource<ResumeSummary[]>(`${API}/resumes`)
	const [selected, setSelected] = useState<ResumeDraft | null>(null)
	const [loadError, setLoadError] = useState<string | null>(null)
	const open = async (id: number) => {
		setLoadError(null)
		try {
			setSelected(await api.get<ResumeDraft>(`${API}/resumes/${id}`))
		} catch (e) {
			setLoadError(e instanceof ApiError ? e.message : "Could not open the résumé.")
		}
	}
	if (list.error) return <ErrorState message={list.error} requestId={list.requestId} onRetry={list.reload} />
	if (!list.data) return <LoadingState />
	return (
		<div className="space-y-4">
			<Card title="My résumés">
				{list.data.length === 0 ? <EmptyState title="No résumés yet" description="Create one from your CampusAI profile below." /> : (
					<ul className="divide-y divide-slate-100 dark:divide-white/5">
						{list.data.map((r) => (
							<li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
								<span>
									<span className="font-medium">{r.title}</span>
									<span className="ml-2 text-xs text-slate-500 dark:text-slate-400">{r.target_role ?? "no target role"} · {r.template} · {fmtDateTime(r.updated_at)}</span>
									{r.unconfirmed_ai_items ? <span className="ml-2"><ToneBadge tone="amber">{r.unconfirmed_ai_items} unconfirmed AI item(s)</ToneBadge></span> : null}
								</span>
								<button type="button" className={secondaryBtn} onClick={() => open(r.id)}>Open</button>
							</li>
						))}
					</ul>
				)}
				{loadError ? <Notice kind="error">{loadError}</Notice> : null}
			</Card>
			{selected ? (
				<Editor draft={selected} consent={consent}
					onSaved={(d) => { setSelected(d); list.reload() }}
					onDeleted={() => { setSelected(null); list.reload() }}
					onDuplicated={(d) => { setSelected(d); list.reload() }} />
			) : null}
			<CreateForm onCreated={(d) => { setSelected(d); list.reload() }} />
		</div>
	)
}
