"use client"

// CA-08 modules I, J, K: Proof Score (evidence per skill), skill gap,
// readiness indicators and the editable roadmap. All deterministic: no AI
// model decides any of it; nothing here is shown to staff.

import { useState } from "react"
import Link from "next/link"
import { api, ApiError } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Card, ConfirmButton, Notice, inputClass, primaryBtn, secondaryBtn, useAction } from "@/components/institute-admin/ui"
import {
	API,
	evidenceTone,
	fmtDateTime,
	gapTone,
	goalPayload,
	indicatorLabel,
	indicatorTone,
	strengthTone,
	type GoalChoice,
} from "./careerCore"
import type { ProofHistoryRow, ProofResult, Readiness, Roadmap, SkillGap } from "./careerApi"
import { Explain, GoalPicker, ToneBadge } from "./shared"

const DEFAULT_GOAL: GoalChoice = { goal_key: "backend", custom_title: "", custom_skills: [] }

export function ProofPanel() {
	const res = useApiResource<ProofResult>(`${API}/proof`)
	const hist = useApiResource<ProofHistoryRow[]>(`${API}/proof/history?limit=10`)
	const act = useAction()
	const [open, setOpen] = useState<string | null>(null)
	if (res.error) return <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} />
	if (!res.data) return <LoadingState />
	const p = res.data
	return (
		<div className="space-y-4">
			<Card title="Proof Score" actions={
				<button type="button" className={secondaryBtn} disabled={act.busy !== null || !p.changed_since_last_saved}
					onClick={() => act.run("save", async () => { await api.post(`${API}/proof/assess`); res.reload(); hist.reload() }, "Saved to your history.")}>
					{p.changed_since_last_saved ? "Save to history" : "History is up to date"}
				</button>
			}>
				<p className="text-sm text-slate-600 dark:text-slate-300">{p.methodology.summary}</p>
				<p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
					{p.summary.assessed} skills assessed · {p.summary.strong} strong · {p.summary.moderate} moderate · {p.summary.weak} weak.
					Visible only to you; never used for placement eligibility or ranking.
				</p>
				{act.error ? <Notice kind="error">{act.error}</Notice> : null}
				{act.success ? <Notice kind="success">{act.success}</Notice> : null}
				{p.skills.length === 0 ? (
					<div className="mt-3">
						<EmptyState title="No skills recorded yet" description="Claim skills and add projects in your portfolio; once staff verify them, they count as strong evidence." />
					</div>
				) : (
					<ul className="mt-3 divide-y divide-slate-100 dark:divide-white/5">
						{p.skills.map((s) => (
							<li key={s.skill} className="py-2">
								<button type="button" className="flex w-full flex-wrap items-center justify-between gap-2 text-left" aria-expanded={open === s.skill}
									onClick={() => setOpen(open === s.skill ? null : s.skill)}>
									<span className="font-medium">{s.skill}</span>
									<span className="flex flex-wrap items-center gap-2 text-xs">
										<span className="w-24 rounded-full bg-slate-100 dark:bg-white/10" aria-hidden="true">
											<span className="block h-2 rounded-full bg-indigo-500" style={{ width: `${s.score}%` }} />
										</span>
										<span>{s.score}/100</span>
										<ToneBadge tone={strengthTone(s.strength)}>{s.strength}</ToneBadge>
										<span className="text-slate-500 dark:text-slate-400">confidence {s.confidence}</span>
									</span>
								</button>
								{open === s.skill ? (
									<div className="mt-2 space-y-2 text-sm">
										<ul className="space-y-1">
											{s.evidence.map((e) => (
												<li key={e.ref} className="flex flex-wrap items-center gap-2">
													<ToneBadge tone={evidenceTone(e.level)}>{e.level}</ToneBadge>
													<span>{e.label}</span>
													<span className="text-xs text-slate-500 dark:text-slate-400">+{e.points} pts{e.note ? ` · ${e.note}` : ""}</span>
												</li>
											))}
										</ul>
										{s.suggestions.length ? (
											<ul className="ml-5 list-disc text-xs text-slate-600 dark:text-slate-300">
												{s.suggestions.map((x) => <li key={x}>{x}</li>)}
											</ul>
										) : null}
									</div>
								) : null}
							</li>
						))}
					</ul>
				)}
				<div className="mt-3 flex flex-wrap gap-2">
					<Link className={secondaryBtn} href="/dashboard/skills">Add or update skills</Link>
					<Link className={secondaryBtn} href="/dashboard/projects">Add a project</Link>
					<Link className={secondaryBtn} href="/dashboard/internships">Add an internship</Link>
				</div>
			</Card>
			<Explain title="How is the Proof Score calculated?">
				<ul className="ml-5 list-disc">
					{p.methodology.points.map((x) => <li key={x.evidence}>{x.evidence} - <b>{x.level}</b>, {x.points} points</li>)}
				</ul>
				<p>{p.methodology.score}</p>
				<p>{p.methodology.confidence}</p>
				<ul className="ml-5 list-disc">{p.methodology.limits.map((x) => <li key={x}>{x}</li>)}</ul>
			</Explain>
			{hist.data && hist.data.length ? (
				<Card title="History">
					<ul className="space-y-1 text-sm">
						{hist.data.map((h) => (
							<li key={h.id}>{fmtDateTime(h.created_at)} · {h.summary.assessed} skills · {h.summary.strong} strong · {h.summary.moderate} moderate</li>
						))}
					</ul>
				</Card>
			) : null}
		</div>
	)
}

export function GapPanel() {
	const [goal, setGoal] = useState<GoalChoice>(DEFAULT_GOAL)
	const [gap, setGap] = useState<SkillGap | null>(null)
	const [ready, setReady] = useState<Readiness | null>(null)
	const act = useAction()
	const body = goalPayload(goal)
	return (
		<div className="space-y-4">
			<Card title="Choose a goal">
				<GoalPicker value={goal} onChange={setGoal} />
				<button type="button" className={`${primaryBtn} mt-3`} disabled={!body || act.busy !== null}
					onClick={() => act.run("go", async () => {
						const [g, r] = await Promise.all([api.post<SkillGap>(`${API}/skill-gap`, body!), api.post<Readiness>(`${API}/readiness`, body!)])
						setGap(g)
						setReady(r)
					})}>
					{act.busy ? "Checking…" : "Check my skill gap and readiness"}
				</button>
				{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			</Card>
			{gap ? (
				<Card title={`Skill gap - ${gap.goal.title}`}>
					<p className="text-xs text-slate-500 dark:text-slate-400">{gap.goal.source}. {gap.explanation}</p>
					<p className="mt-2 text-sm">{gap.summary.core_evidenced} of {gap.summary.core_total} core skills evidenced · {gap.summary.core_claimed_only} claimed only · {gap.summary.core_not_recorded} not recorded.</p>
					{[["Core skills", gap.core], ["Supporting skills", gap.supporting]].map(([label, rows]) =>
						(rows as SkillGap["core"]).length ? (
							<div key={label as string} className="mt-3">
								<p className="text-sm font-semibold">{label as string}</p>
								<ul className="mt-1 flex flex-wrap gap-2">
									{(rows as SkillGap["core"]).map((x) => (
										<li key={x.skill}><ToneBadge tone={gapTone(x.state)}>{x.skill}: {x.state.replace("_", " ")}</ToneBadge></li>
									))}
								</ul>
							</div>
						) : null,
					)}
				</Card>
			) : null}
			{ready ? (
				<Card title={`Career readiness - ${ready.summary}`}>
					<ul className="divide-y divide-slate-100 dark:divide-white/5">
						{ready.indicators.map((i) => (
							<li key={i.key} className="py-2 text-sm">
								<div className="flex flex-wrap items-center justify-between gap-2">
									<span className="font-medium">{i.label}</span>
									<ToneBadge tone={indicatorTone(i.status)}>{indicatorLabel(i.status)}</ToneBadge>
								</div>
								<p className="text-slate-600 dark:text-slate-300">{i.detail}</p>
								{i.next_step ? <p className="text-xs text-indigo-700 dark:text-indigo-300">Next: {i.next_step}</p> : null}
							</li>
						))}
					</ul>
					<Explain title="Limitations of this view">
						<ul className="ml-5 list-disc">{ready.limitations.map((x) => <li key={x}>{x}</li>)}</ul>
					</Explain>
				</Card>
			) : null}
		</div>
	)
}

export function RoadmapPanel() {
	const list = useApiResource<Roadmap[]>(`${API}/roadmaps`)
	const [goal, setGoal] = useState<GoalChoice>(DEFAULT_GOAL)
	const [newTask, setNewTask] = useState("")
	const act = useAction()
	if (list.error) return <ErrorState message={list.error} requestId={list.requestId} onRetry={list.reload} />
	if (!list.data) return <LoadingState />
	const active = list.data.find((r) => r.status === "active") ?? null
	const archived = list.data.filter((r) => r.status === "archived")
	const body = goalPayload(goal)
	const mutate = (key: string, fn: () => Promise<unknown>, ok?: string) =>
		act.run(key, async () => {
			try {
				await fn()
			} finally {
				list.reload()
			}
		}, ok)
	return (
		<div className="space-y-4">
			<Card title={active ? "Change goal" : "Create your roadmap"}>
				<GoalPicker value={goal} onChange={setGoal} />
				<button type="button" className={`${primaryBtn} mt-3`} disabled={!body || act.busy !== null}
					onClick={() => mutate("create", () => api.post(`${API}/roadmaps`, body!), active ? "New roadmap created; the previous one is archived." : "Roadmap created.")}>
					{active ? "Create a roadmap for this goal" : "Create roadmap"}
				</button>
				{act.error ? <Notice kind="error">{act.error}</Notice> : null}
				{act.success ? <Notice kind="success">{act.success}</Notice> : null}
			</Card>
			{active ? (
				<Card title={`${active.goal_title} - ${active.progress.done}/${active.progress.total} tasks (${active.progress.percent}%)`} actions={
					<span className="flex flex-wrap gap-2">
						<button type="button" className={secondaryBtn} disabled={act.busy !== null}
							onClick={() => mutate("revise", () => api.post(`${API}/roadmaps/${active.id}/revise`, { version: active.version }), "Roadmap updated from your latest evidence; completed tasks kept.")}>
							Revise from my latest evidence
						</button>
						<button type="button" className={secondaryBtn} disabled={act.busy !== null}
							onClick={() => mutate("archive", () => api.patch(`${API}/roadmaps/${active.id}`, { status: "archived", version: active.version }))}>
							Archive
						</button>
					</span>
				}>
					<p className="text-xs text-slate-500 dark:text-slate-400">
						Estimated {active.plan.estimate_weeks} weeks - {active.plan.estimate_note} {active.plan.resources_note}
					</p>
					<div className="mt-3 space-y-4">
						{active.plan.milestones.map((m) => (
							<div key={m.key}>
								<p className="text-sm font-semibold">{m.title}</p>
								<ul className="mt-1 space-y-1">
									{m.tasks.map((t) => (
										<li key={t.key} className="flex items-start gap-2 text-sm">
											<input type="checkbox" className="mt-1" checked={t.done} aria-label={`Mark ${t.title} as ${t.done ? "not done" : "done"}`}
												disabled={act.busy !== null}
												onChange={(e) => mutate(`t-${t.key}`, () => api.patch(`${API}/roadmaps/${active.id}/tasks/${encodeURIComponent(t.key)}`, { done: e.target.checked, version: active.version }))} />
											<span className="flex-1">
												<span className={t.done ? "line-through opacity-70" : ""}>{t.title}</span>
												{t.estimate_weeks ? <span className="ml-2 text-xs text-slate-500 dark:text-slate-400">~{t.estimate_weeks} wk (estimate)</span> : null}
												{t.source === "student" ? <span className="ml-2 text-xs text-slate-500 dark:text-slate-400">your task</span> : null}
												<span className="block text-xs text-slate-500 dark:text-slate-400">{t.detail}</span>
											</span>
											{t.source === "student" ? (
												<ConfirmButton label="Remove" prompt="Remove this task?"
													onConfirm={() => mutate(`rm-${t.key}`, () => api.delete(`${API}/roadmaps/${active.id}/tasks/${encodeURIComponent(t.key)}?version=${active.version}`))} />
											) : null}
										</li>
									))}
								</ul>
							</div>
						))}
					</div>
					<form className="mt-4 flex flex-col gap-2 sm:flex-row" onSubmit={(e) => {
						e.preventDefault()
						const title = newTask.trim()
						if (!title) return
						void mutate("add", () => api.post(`${API}/roadmaps/${active.id}/tasks`, { title, version: active.version })).then((ok) => ok && setNewTask(""))
					}}>
						<label className="sr-only" htmlFor="new-task">New task</label>
						<input id="new-task" className={`${inputClass} flex-1`} maxLength={150} value={newTask} onChange={(e) => setNewTask(e.target.value)} placeholder="Add your own task" />
						<button type="submit" className={secondaryBtn} disabled={!newTask.trim() || act.busy !== null}>Add task</button>
					</form>
				</Card>
			) : (
				<EmptyState title="No active roadmap" description="Pick a goal above to get a personalised learning plan." />
			)}
			{archived.length ? (
				<Card title="Archived roadmaps">
					<ul className="space-y-2 text-sm">
						{archived.map((r) => (
							<li key={r.id} className="flex flex-wrap items-center justify-between gap-2">
								<span>{r.goal_title} · {r.progress.done}/{r.progress.total} done · {fmtDateTime(r.updated_at)}</span>
								<span className="flex gap-2">
									<button type="button" className={secondaryBtn} onClick={() => mutate(`re-${r.id}`, () => api.patch(`${API}/roadmaps/${r.id}`, { status: "active", version: r.version }))}>Make active</button>
									<ConfirmButton label="Delete" prompt="Delete this roadmap?" onConfirm={() => mutate(`d-${r.id}`, () => api.delete(`${API}/roadmaps/${r.id}`))} />
								</span>
							</li>
						))}
					</ul>
				</Card>
			) : null}
		</div>
	)
}

export function apiMessage(e: unknown): string {
	return e instanceof ApiError ? e.message : "Something went wrong. Please try again."
}
