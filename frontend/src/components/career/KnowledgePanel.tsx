"use client"

// CA-08 modules B/C/D/N (staff): institute knowledge documents - upload,
// processing status, retry / re-index / delete, retrieval check, vector-store
// health and content-free AI usage. Institute admin and TPO only (server-enforced).

import { useEffect, useRef, useState } from "react"
import { api, ApiError } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { ErrorState, LoadingState } from "@/components/ui/states"
import { Card, ConfirmButton, Field, Notice, Table, inputClass, primaryBtn, secondaryBtn, useAction } from "@/components/institute-admin/ui"
import { usePaged, Pager } from "@/components/classroom/shared"
import { API, CATEGORY_LABEL, PAGE_SIZE, docStatusTone, fmtBytes, fmtDateTime, query, uploadProblem } from "./careerCore"
import type { KnowledgeDoc, KnowledgeStatus, Usage } from "./careerApi"
import { ToneBadge } from "./shared"

function UploadForm({ status, onDone }: { status: KnowledgeStatus; onDone: () => void }) {
	const [file, setFile] = useState<File | null>(null)
	const [title, setTitle] = useState("")
	const [category, setCategory] = useState("career_guidance")
	const [description, setDescription] = useState("")
	const inputRef = useRef<HTMLInputElement>(null)
	const act = useAction()
	const problem = file ? uploadProblem(file.name, file.size, status.settings.max_upload_mb) : null
	return (
		<Card title="Upload an approved document">
			<p className="mb-3 text-sm text-slate-600 dark:text-slate-300">
				Only upload material your institute has approved for students. Text is extracted, split into passages and indexed for
				your institute only. Scanned images without text cannot be read.
			</p>
			<div className="grid gap-3 sm:grid-cols-2">
				<Field label={`File (${status.settings.allowed_types.join(", ").toUpperCase()}, max ${status.settings.max_upload_mb} MB)`}>
					<input ref={inputRef} type="file" className={inputClass} accept=".pdf,.docx,.pptx,.txt,.md"
						onChange={(e) => { const f = e.target.files?.[0] ?? null; setFile(f); if (f && !title) setTitle(f.name.replace(/\.[^.]+$/, "")) }} />
				</Field>
				<Field label="Title"><input className={inputClass} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
				<Field label="Category">
					<select className={inputClass} value={category} onChange={(e) => setCategory(e.target.value)}>
						{status.settings.categories.map((c) => <option key={c} value={c}>{CATEGORY_LABEL[c] ?? c}</option>)}
					</select>
				</Field>
				<Field label="Description (optional)"><input className={inputClass} maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
			</div>
			{problem ? <Notice kind="error">{problem}</Notice> : null}
			<button type="button" className={`${primaryBtn} mt-3`} disabled={!file || !!problem || !title.trim() || act.busy !== null}
				onClick={() => act.run("up", async () => {
					const fd = new FormData()
					fd.append("file", file!)
					fd.append("title", title.trim())
					fd.append("category", category)
					if (description.trim()) fd.append("description", description.trim())
					const d = await api.postFile<KnowledgeDoc>(`${API}/knowledge/documents`, fd)
					setFile(null)
					setTitle("")
					setDescription("")
					if (inputRef.current) inputRef.current.value = ""
					onDone()
					if (d.status === "failed") throw new ApiError(422, d.error_message ?? "The document could not be processed.")
				}, "Uploaded. Indexing runs in the background - the status updates below.")}>
				{act.busy ? "Uploading…" : "Upload"}
			</button>
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			{act.success ? <Notice kind="success">{act.success}</Notice> : null}
		</Card>
	)
}

function DocDetail({ id, onClose }: { id: number; onClose: () => void }) {
	const res = useApiResource<KnowledgeDoc>(`${API}/knowledge/documents/${id}`)
	if (res.error) return <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} />
	if (!res.data) return <LoadingState />
	const d = res.data
	return (
		<Card title={d.title} actions={<button type="button" className={secondaryBtn} onClick={onClose}>Close</button>}>
			<dl className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
				<div><dt className="text-xs text-slate-500 dark:text-slate-400">File</dt><dd>{d.filename} ({fmtBytes(d.size_bytes)})</dd></div>
				<div><dt className="text-xs text-slate-500 dark:text-slate-400">Pages / passages</dt><dd>{d.page_count ?? "—"} / {d.chunk_count}</dd></div>
				<div><dt className="text-xs text-slate-500 dark:text-slate-400">Embedding model</dt><dd>{d.embed_model ?? "—"}</dd></div>
				<div><dt className="text-xs text-slate-500 dark:text-slate-400">Version / attempts</dt><dd>{d.processing_version} / {d.attempts}</dd></div>
				<div><dt className="text-xs text-slate-500 dark:text-slate-400">Uploaded</dt><dd>{fmtDateTime(d.created_at)}</dd></div>
				<div><dt className="text-xs text-slate-500 dark:text-slate-400">Indexed</dt><dd>{fmtDateTime(d.indexed_at)}</dd></div>
				<div><dt className="text-xs text-slate-500 dark:text-slate-400">Original file kept</dt><dd>{d.original_stored ? "yes (private storage)" : "no"}</dd></div>
			</dl>
			{d.error_message ? <Notice kind="error">{d.error_message}</Notice> : null}
			{d.preview?.length ? (
				<div className="mt-3 space-y-2">
					<p className="text-sm font-semibold">First passages</p>
					{d.preview.map((p) => (
						<blockquote key={p.chunk_index} className="rounded-lg bg-slate-50 p-2 text-xs dark:bg-white/5">
							<span className="font-medium">#{p.chunk_index}{p.page ? ` · p. ${p.page}` : ""}{p.section ? ` · ${p.section}` : ""}</span>
							<span className="mt-1 block whitespace-pre-wrap">{p.text}</span>
						</blockquote>
					))}
				</div>
			) : null}
		</Card>
	)
}

export default function KnowledgePanel() {
	const status = useApiResource<KnowledgeStatus>(`${API}/knowledge/status`)
	const usage = useApiResource<Usage>(`${API}/knowledge/usage?days=30`)
	const [statusFilter, setStatusFilter] = useState("")
	const [category, setCategory] = useState("")
	const [q, setQ] = useState("")
	const [term, setTerm] = useState("")
	const docs = usePaged<KnowledgeDoc>(`${API}/knowledge/documents${query({ status: statusFilter, category, q: term })}`, PAGE_SIZE)
	const [detail, setDetail] = useState<number | null>(null)
	const [probe, setProbe] = useState("")
	const [hits, setHits] = useState<{ passages: { ref: string; title: string; page: number | null; section: string | null; score: number; snippet: string }[]; flags: string[] } | null>(null)
	const act = useAction()
	const pending = docs.rows.some((d) => d.status === "uploaded" || d.status === "processing")
	const reloadDocs = docs.reload
	const reloadStatus = status.reload
	useEffect(() => {
		if (!pending) return
		const t = setTimeout(() => { reloadDocs(); reloadStatus() }, 4000)
		return () => clearTimeout(t)
	}, [pending, reloadDocs, reloadStatus, docs.rows])
	if (status.error) return <ErrorState message={status.error} requestId={status.requestId} onRetry={status.reload} />
	if (!status.data) return <LoadingState />
	const s = status.data
	const refresh = () => { docs.reload(); status.reload() }
	return (
		<div className="space-y-4">
			<div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
				{(["indexed", "processing", "uploaded", "failed"] as const).map((k) => (
					<div key={k} className="rounded-2xl border border-slate-200 bg-white p-3 dark:border-white/10 dark:bg-slate-900">
						<div className="text-2xl font-bold">{s.documents[k] ?? 0}</div>
						<div className="text-xs capitalize text-slate-500 dark:text-slate-400">{k}</div>
					</div>
				))}
				<div className="rounded-2xl border border-slate-200 bg-white p-3 dark:border-white/10 dark:bg-slate-900">
					<div className="text-sm font-semibold">{s.vector_store.ready ? "Vector store ready" : "Vector store unavailable"}</div>
					<div className="text-xs text-slate-500 dark:text-slate-400">{s.vector_store.ready ? `${s.vector_store.points ?? 0} passages · ${s.vector_store.embed_model} (${s.vector_store.dim} dims)` : "Uploads can be retried later."}</div>
				</div>
			</div>
			<UploadForm status={s} onDone={refresh} />
			<Card title="Documents" actions={
				<ConfirmButton label="Re-index all" danger={false} prompt="Re-embed every document (e.g. after an embedding-model change)?"
					onConfirm={() => act.run("ri", async () => { await api.post(`${API}/knowledge/reindex`); refresh() }, "Re-indexing queued.")} />
			}>
				<form className="mb-3 grid gap-2 sm:grid-cols-4" onSubmit={(e) => { e.preventDefault(); setTerm(q.trim()) }}>
					<label className="sr-only" htmlFor="kb-q">Search</label>
					<input id="kb-q" className={inputClass} placeholder="Search title or file" maxLength={100} value={q} onChange={(e) => setQ(e.target.value)} />
					<select aria-label="Status" className={inputClass} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
						<option value="">All statuses</option>
						{["indexed", "processing", "uploaded", "failed"].map((x) => <option key={x} value={x}>{x}</option>)}
					</select>
					<select aria-label="Category" className={inputClass} value={category} onChange={(e) => setCategory(e.target.value)}>
						<option value="">All categories</option>
						{s.settings.categories.map((c) => <option key={c} value={c}>{CATEGORY_LABEL[c] ?? c}</option>)}
					</select>
					<button type="submit" className={secondaryBtn}>Search</button>
				</form>
				{act.error ? <Notice kind="error">{act.error}</Notice> : null}
				{act.success ? <Notice kind="success">{act.success}</Notice> : null}
				{docs.error ? <ErrorState message={docs.error} onRetry={docs.reload} /> : null}
				{docs.rows.length === 0 && !docs.loading ? <p className="text-sm text-slate-500 dark:text-slate-400">No documents match.</p> : (
					<Table head={["Title", "Category", "Status", "Passages", "Updated", "Actions"]}>
						{docs.rows.map((d) => (
							<tr key={d.id} className="border-t border-slate-100 dark:border-white/5">
								<td className="py-2 pr-3"><button type="button" className="text-left text-indigo-700 hover:underline dark:text-indigo-300" onClick={() => setDetail(d.id)}>{d.title}</button><span className="block text-xs text-slate-500 dark:text-slate-400">{d.filename}</span></td>
								<td className="py-2 pr-3">{CATEGORY_LABEL[d.category] ?? d.category}</td>
								<td className="py-2 pr-3"><ToneBadge tone={docStatusTone(d.status)}>{d.status}</ToneBadge>{d.error_message ? <span className="block max-w-[16rem] text-xs text-red-600 dark:text-red-300">{d.error_message}</span> : null}</td>
								<td className="py-2 pr-3">{d.chunk_count}</td>
								<td className="py-2 pr-3 text-xs">{fmtDateTime(d.updated_at)}</td>
								<td className="py-2">
									<span className="flex flex-wrap gap-1">
										{d.can_retry ? <button type="button" className={secondaryBtn} disabled={act.busy !== null} onClick={() => act.run(`r-${d.id}`, async () => { await api.post(`${API}/knowledge/documents/${d.id}/retry`); refresh() }, "Retry queued.")}>Retry</button> : null}
										{d.status === "indexed" ? <button type="button" className={secondaryBtn} disabled={act.busy !== null} onClick={() => act.run(`p-${d.id}`, async () => { await api.post(`${API}/knowledge/documents/${d.id}/reprocess`); refresh() }, "Re-indexing queued.")}>Re-index</button> : null}
										<ConfirmButton label="Delete" prompt="Delete this document and its search index?" onConfirm={() => act.run(`d-${d.id}`, async () => { await api.delete(`${API}/knowledge/documents/${d.id}`); if (detail === d.id) setDetail(null); refresh() }, "Deleted.")} />
									</span>
								</td>
							</tr>
						))}
					</Table>
				)}
				<Pager paged={docs} limit={PAGE_SIZE} />
			</Card>
			{detail !== null ? <DocDetail id={detail} onClose={() => setDetail(null)} /> : null}
			<Card title="Check what students would retrieve">
				<form className="flex flex-col gap-2 sm:flex-row" onSubmit={(e) => { e.preventDefault(); if (probe.trim()) void act.run("probe", async () => setHits(await api.post(`${API}/knowledge/search`, { query: probe.trim() }))) }}>
					<label className="sr-only" htmlFor="kb-probe">Test question</label>
					<input id="kb-probe" className={`${inputClass} flex-1`} maxLength={500} value={probe} onChange={(e) => setProbe(e.target.value)} placeholder="e.g. What attendance is needed for placements?" />
					<button type="submit" className={secondaryBtn} disabled={!probe.trim()}>Search</button>
				</form>
				{hits ? (
					hits.passages.length ? (
						<ul className="mt-3 space-y-2 text-sm">
							{hits.passages.map((p) => (
								<li key={p.ref} className="rounded-lg bg-slate-50 p-2 dark:bg-white/5">
									<span className="font-medium">{p.title}</span>{p.page ? ` · p. ${p.page}` : ""}{p.section ? ` · ${p.section}` : ""} <span className="text-xs text-slate-500 dark:text-slate-400">relevance {p.score}</span>
									<span className="mt-1 block whitespace-pre-wrap text-xs">{p.snippet}</span>
								</li>
							))}
						</ul>
					) : <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">No passage is relevant enough (threshold {s.settings.min_score}). {hits.flags.includes("knowledge_base_unavailable") ? "The vector store is unavailable." : ""}</p>
				) : null}
			</Card>
			<Card title="AI usage (last 30 days, content-free)">
				{usage.error ? <ErrorState message={usage.error} onRetry={usage.reload} /> : null}
				{usage.data ? (
					usage.data.rows.length ? (
						<Table head={["Feature", "Step", "Outcome", "Calls", "Avg latency", "Tokens in / out", "Cost"]}>
							{usage.data.rows.map((r) => (
								<tr key={`${r.feature}-${r.step}-${r.outcome}`} className="border-t border-slate-100 dark:border-white/5">
									<td className="py-1 pr-3">{r.feature}</td><td className="py-1 pr-3">{r.step}</td><td className="py-1 pr-3">{r.outcome}</td>
									<td className="py-1 pr-3">{r.calls}</td><td className="py-1 pr-3">{r.avg_latency_ms} ms</td>
									<td className="py-1 pr-3">{r.input_tokens} / {r.output_tokens}</td>
									<td className="py-1">{r.cost === null ? "price not configured" : `${r.cost} ${r.currency ?? ""}`}</td>
								</tr>
							))}
						</Table>
					) : <p className="text-sm text-slate-500 dark:text-slate-400">{usage.data.note ?? "No AI calls in this period."}</p>
				) : null}
			</Card>
		</div>
	)
}
