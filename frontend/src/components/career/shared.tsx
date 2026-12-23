"use client"

// Shared building blocks for the CA-08 Career Intelligence panels. Generic UI
// (Card, Badge, buttons, useAction, ConfirmButton) is the existing institute-admin
// vocabulary, re-used, not copied.

import { useState, type ReactNode } from "react"
import { useApiResource } from "@/lib/useApiResource"
import { Badge, Field, inputClass } from "@/components/institute-admin/ui"
import { API, citationLabel, groundingLabel, parseSkills, type GoalChoice, type Tone } from "./careerCore"
import type { Citation, GoalCatalogue } from "./careerApi"

export function ToneBadge({ tone, children }: { tone: Tone; children: ReactNode }) {
	return <Badge tone={tone}>{children}</Badge>
}

/** Visible label on everything an AI model produced. */
export function AiLabel({ children = "AI-generated" }: { children?: ReactNode }) {
	return (
		<span className="inline-flex items-center gap-1 rounded-full bg-violet-100 px-2 py-0.5 text-xs font-medium text-violet-700 dark:bg-violet-500/15 dark:text-violet-300">
			<span aria-hidden="true">✦</span>
			{children}
		</span>
	)
}

export function GroundingBadge({ grounding }: { grounding: string | null | undefined }) {
	const g = groundingLabel(grounding)
	return <ToneBadge tone={g.tone}>{g.text}</ToneBadge>
}

export function Citations({ citations }: { citations: Citation[] }) {
	const [open, setOpen] = useState<string | null>(null)
	if (citations.length === 0) return null
	return (
		<div className="mt-2 space-y-1">
			<p className="text-xs font-semibold text-slate-500 dark:text-slate-400">Sources (your institute&apos;s approved documents)</p>
			<ul className="space-y-1">
				{citations.map((c) => (
					<li key={c.ref} className="text-xs">
						<button
							type="button"
							className="text-left text-indigo-700 underline-offset-2 hover:underline dark:text-indigo-300"
							aria-expanded={open === c.ref}
							onClick={() => setOpen(open === c.ref ? null : c.ref)}
						>
							{citationLabel(c)}
						</button>
						{c.document_removed ? <span className="ml-2 text-slate-500 dark:text-slate-400">(document since removed by your institute)</span> : null}
							{c.document_updated ? <span className="ml-2 text-amber-700 dark:text-amber-300">(document updated since this answer - the passage may be outdated)</span> : null}
						{open === c.ref ? (
							<blockquote className="mt-1 whitespace-pre-wrap rounded-lg border-l-2 border-indigo-300 bg-slate-50 p-2 text-slate-600 dark:border-indigo-500/50 dark:bg-white/5 dark:text-slate-300">
								{c.snippet}
							</blockquote>
						) : null}
					</li>
				))}
			</ul>
		</div>
	)
}

export function Explain({ title, children }: { title: string; children: ReactNode }) {
	return (
		<details className="rounded-xl border border-slate-200 p-3 text-sm dark:border-white/10">
			<summary className="cursor-pointer font-medium">{title}</summary>
			<div className="mt-2 space-y-2 text-slate-600 dark:text-slate-300">{children}</div>
		</details>
	)
}

/** Pick a CampusAI reference goal or enter a custom goal with target skills. */
export function GoalPicker({ value, onChange }: { value: GoalChoice; onChange: (v: GoalChoice) => void }) {
	const cat = useApiResource<GoalCatalogue>(`${API}/goals`)
	const [skillsText, setSkillsText] = useState(value.custom_skills.join(", "))
	const goals = cat.data?.goals ?? []
	const custom = value.goal_key === null
	return (
		<div className="grid gap-3 sm:grid-cols-2">
			<Field label="Career goal" hint={cat.data ? cat.data.source_label : undefined}>
				<select
					className={inputClass}
					value={custom ? "__custom" : value.goal_key ?? ""}
					onChange={(e) => onChange({ ...value, goal_key: e.target.value === "__custom" ? null : e.target.value })}
				>
					{goals.map((g) => (
						<option key={g.key} value={g.key}>
							{g.title}
						</option>
					))}
					<option value="__custom">Other (my own goal)…</option>
				</select>
			</Field>
			{custom ? (
				<>
					<Field label="Your goal title">
						<input className={inputClass} maxLength={120} value={value.custom_title}
							onChange={(e) => onChange({ ...value, custom_title: e.target.value })} placeholder="e.g. Game developer" />
					</Field>
					<Field label="Target skills (comma separated)" hint="Up to 25 skills you want this goal to cover.">
						<input className={inputClass} value={skillsText}
							onChange={(e) => {
								setSkillsText(e.target.value)
								onChange({ ...value, custom_skills: parseSkills(e.target.value) })
							}} placeholder="C++, Unity, Linear algebra" />
					</Field>
				</>
			) : (
				<p className="self-end text-xs text-slate-500 dark:text-slate-400">
					{goals.find((g) => g.key === value.goal_key)?.summary}
				</p>
			)}
		</div>
	)
}
