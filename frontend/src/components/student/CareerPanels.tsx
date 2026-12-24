"use client"

// CA-06.23/.24 placement & offer tracking (read-only; responding to an offer
// and applying stay on the existing Offers / Placements pages) and
// CA-06.25/.26 résumé PDF + personal data export.

import { useState } from "react"
import Link from "next/link"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Card, primaryBtn, secondaryBtn } from "@/components/institute-admin/ui"
import { API, applicationTone, exportFilename, exportPath, fmtDate, fmtDateTime } from "./studentCore"
import type { ExportCategory, OfferBrief, PlacementTracker, ResumeCheck } from "./studentApi"
import { DownloadBlobButton, Stat, ToneBadge, Unavailable } from "./shared"

function OfferLine({ o }: { o: OfferBrief }) {
	return (
		<div className="rounded-xl border border-slate-200 p-3 text-sm dark:border-white/10">
			<div className="flex flex-wrap items-center justify-between gap-2">
				<span className="font-medium">
					{o.role_title} · {o.company_name}
				</span>
				<span className="flex gap-1">
					<ToneBadge tone={o.status === "accepted" ? "green" : o.status === "declined" ? "red" : "amber"}>{o.status}</ToneBadge>
					{o.expired ? <ToneBadge tone="red">response date passed</ToneBadge> : null}
				</span>
			</div>
			<p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
				{o.package_lpa !== null ? `${o.package_lpa} LPA · ` : ""}
				{o.location ? `${o.location} · ` : ""}
				{o.joining_date ? `joining ${fmtDate(o.joining_date)} · ` : ""}
				{o.expires_on ? `respond by ${fmtDate(o.expires_on)}` : "no response deadline"}
			</p>
			{o.responded_at ? <p className="mt-1 text-xs">You responded {fmtDateTime(o.responded_at)}{o.student_response_note ? `: “${o.student_response_note}”` : ""}</p> : null}
		</div>
	)
}

export function PlacementPanel() {
	const res = useApiResource<PlacementTracker>(`${API}/placement`)
	if (res.error) return <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} />
	if (!res.data) return <LoadingState />
	const t = res.data
	const open = t.offers.filter((o) => o.status === "extended")
	return (
		<div className="space-y-4">
			<div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
				<Stat label="Applications" value={t.applications.length} />
				<Stat label="Shortlisted" value={t.counts.shortlisted ?? 0} tone="indigo" />
				<Stat label="Open offers" value={open.length} tone="amber" />
				<Stat label="Placement status" value={t.final_placement ? "Placed" : t.placement_status ?? "—"} tone={t.final_placement ? "green" : "slate"} />
			</div>
			<div className="flex flex-wrap gap-2">
				<Link href="/dashboard/placements" className={secondaryBtn}>Browse eligible drives</Link>
				<Link href="/dashboard/offers" className={secondaryBtn}>Respond to offers</Link>
			</div>
			{t.final_placement ? (
				<Card title="Final placement">
					<OfferLine o={t.final_placement} />
				</Card>
			) : null}
			{t.offers.length > 0 ? (
				<Card title="Offers">
					<div className="space-y-2">
						{t.offers.map((o) => (
							<OfferLine key={o.id} o={o} />
						))}
					</div>
					<p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
						A passed response date is shown for information; offer expiry is not enforced automatically yet.
					</p>
				</Card>
			) : null}
			<Card title="Applications">
				<Unavailable>{t.interview_schedule_note}</Unavailable>
				{t.applications.length === 0 ? (
					<EmptyState title="No applications yet" description="Apply to eligible drives from the Placements page." />
				) : (
					<ul className="mt-2 divide-y divide-slate-100 dark:divide-white/5">
						{t.applications.map((a) => (
							<li key={a.id} className="py-3 text-sm">
								<div className="flex flex-wrap items-start justify-between gap-2">
									<div>
										<p className="font-medium">
											{a.role_title} · {a.company_name}
										</p>
										<p className="text-xs text-slate-500 dark:text-slate-400">
											Applied {fmtDateTime(a.applied_at)}
											{a.package_lpa !== null ? ` · ${a.package_lpa} LPA` : ""}
											{a.location ? ` · ${a.location}` : ""}
										</p>
									</div>
									<ToneBadge tone={applicationTone(a.status)}>{a.status}</ToneBadge>
								</div>
								{a.note ? <p className="mt-1 text-xs">Note: {a.note}</p> : null}
								{a.history.length > 0 ? (
									<ol className="mt-2 space-y-0.5 border-l border-slate-200 pl-3 text-xs text-slate-500 dark:border-white/10 dark:text-slate-400">
										{a.history.map((h, i) => (
											<li key={i}>
												{fmtDateTime(h.at)} · {h.from_status ? `${h.from_status} → ` : ""}
												{h.to_status}
												{h.note ? ` · ${h.note}` : ""}
											</li>
										))}
									</ol>
								) : null}
							</li>
						))}
					</ul>
				)}
			</Card>
		</div>
	)
}

export function ExportPanel() {
	const check = useApiResource<ResumeCheck>(`${API}/resume/check`)
	const cats = useApiResource<ExportCategory[]>(`${API}/export/categories`)
	const [includeUnverified, setIncludeUnverified] = useState(false)
	const [selected, setSelected] = useState<string[]>([])
	const [format, setFormat] = useState<"csv" | "xlsx">("csv")
	const path = exportPath(selected, format)
	return (
		<div className="grid gap-4 lg:grid-cols-2">
			<Card title="Résumé PDF">
				<p className="text-sm text-slate-600 dark:text-slate-300">
					A PDF built from your profile, published results and portfolio. Items your teachers verified are marked ✓ Verified.
				</p>
				{check.error ? (
					<ErrorState message={check.error} onRetry={check.reload} />
				) : !check.data ? (
					<LoadingState />
				) : (
					<>
						<p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
							Verified: {check.data.verified_counts.skills} skills, {check.data.verified_counts.projects} projects,{" "}
							{check.data.verified_counts.internships} internships, {check.data.verified_counts.activities} activities.
						</p>
						{check.data.warnings.length > 0 ? (
							<ul className="mt-2 list-disc space-y-0.5 pl-5 text-xs text-amber-700 dark:text-amber-300">
								{check.data.warnings.map((w) => (
									<li key={w}>{w}</li>
								))}
							</ul>
						) : null}
					</>
				)}
				<label className="mt-3 flex items-center gap-2 text-sm">
					<input type="checkbox" checked={includeUnverified} onChange={(e) => setIncludeUnverified(e.target.checked)} />
					Also list my unverified items (clearly labelled “self-reported, not verified”)
				</label>
				<div className="mt-3">
					<DownloadBlobButton
						path={`${API}/resume.pdf${includeUnverified ? "?include_unverified=true" : ""}`}
						filename="resume.pdf"
						label="Download résumé PDF"
						busyLabel="Generating…"
						className={primaryBtn}
					/>
				</div>
				<p className="mt-3 text-xs text-slate-500 dark:text-slate-400">
					For AI-written versions use the <Link href="/dashboard/resume" className="text-indigo-600 underline dark:text-indigo-300">Résumé builder</Link>.
				</p>
			</Card>

			<Card title="Download my data">
				{cats.error ? (
					<ErrorState message={cats.error} onRetry={cats.reload} />
				) : !cats.data ? (
					<LoadingState />
				) : (
					<fieldset>
						<legend className="text-sm text-slate-600 dark:text-slate-300">Choose what to include (only your own records):</legend>
						<div className="mt-2 flex gap-2">
							<button type="button" className={secondaryBtn} onClick={() => setSelected(cats.data!.map((c) => c.key))}>Select all</button>
							<button type="button" className={secondaryBtn} onClick={() => setSelected([])}>Clear</button>
						</div>
						<ul className="mt-2 space-y-1.5">
							{cats.data.map((c) => (
								<li key={c.key}>
									<label className="flex items-start gap-2 text-sm">
										<input
											type="checkbox"
											className="mt-1"
											checked={selected.includes(c.key)}
											onChange={(e) => setSelected(e.target.checked ? [...selected, c.key] : selected.filter((k) => k !== c.key))}
										/>
										<span>
											{c.label} <span className="text-xs text-slate-500 dark:text-slate-400">({c.available ? `${c.rows} rows` : "nothing recorded"})</span>
											{c.note ? <span className="block text-xs text-slate-500 dark:text-slate-400">{c.note}</span> : null}
										</span>
									</label>
								</li>
							))}
						</ul>
						<div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
							<label className="flex items-center gap-1">
								<input type="radio" name="fmt" checked={format === "csv"} onChange={() => setFormat("csv")} /> CSV
							</label>
							<label className="flex items-center gap-1">
								<input type="radio" name="fmt" checked={format === "xlsx"} onChange={() => setFormat("xlsx")} /> Excel (.xlsx)
							</label>
						</div>
						<div className="mt-3">
							<DownloadBlobButton path={path} filename={exportFilename(selected, format)}
								label={selected.length > 1 ? "Download ZIP" : "Download"} className={primaryBtn} />
						</div>
						<p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
							Several categories are bundled in one ZIP with a README. Passwords, login sessions, audit logs and other people’s data are never included.
						</p>
					</fieldset>
				)}
			</Card>
		</div>
	)
}
