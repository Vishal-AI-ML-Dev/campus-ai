/**
 * Campus AI - TPO drive detail page (eligibility engine + applicants).
 *
 * Place this file at: src/app/dashboard/drives/[id]/page.tsx
 *
 * Two tabs:
 *   - Eligibility: runs the verified-data engine across all students and shows
 *     each verdict with explainable per-criterion reasons.
 *   - Applicants: lists who applied (with a verified snapshot) and lets the TPO
 *     shortlist / select / reject (reject asks first).
 *
 * Backend endpoints:
 *   GET   /drives/{id}
 *   GET   /drives/{id}/eligibility?eligible_only=<bool>
 *   GET   /drives/{id}/applications
 *   PATCH /drives/applications/{application_id}/status   body: { status, note? }
 */

"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import Link from "next/link"
import { useParams } from "next/navigation"
import { api, ApiError } from "@/lib/api"
import { describeApiError, type DescribedApiError } from "@/lib/apiErrors"
import { LoadFailure } from "@/components/ui/states"
import LegacyDecisionButtons from "@/components/applications/LegacyDecisionButtons"
import RejectApplicationDialog from "@/components/applications/RejectApplicationDialog"
import { isWithdrawn } from "@/lib/legacyApplicationActions"

type Drive = {
	id: number
	company_name: string
	role_title: string
	location: string | null
	package_lpa: number | null
	min_cgpa: number
	min_attendance: number
	min_verified_projects: number
	required_skills: string | null
	is_open: boolean
	deadline: string | null
}

type Reason = { criterion: string; passed: boolean; detail: string }

type Eligibility = {
	student_id: number
	full_name: string
	eligible: boolean
	cgpa: number
	attendance: number
	verified_skills: number
	verified_projects: number
	reasons: Reason[]
}

type AppStatus = "applied" | "shortlisted" | "selected" | "rejected" | "withdrawn"

type Applicant = {
	application_id: number
	student_id: number
	full_name: string
	status: AppStatus
	eligible: boolean
	cgpa: number
	attendance: number
	verified_skills: number
	verified_projects: number
	note: string | null
}

const STATUS_STYLES: Record<AppStatus, string> = {
	applied: "bg-slate-500/15 text-slate-600 dark:text-slate-300",
	shortlisted: "bg-amber-500/15 text-amber-800 dark:text-amber-300",
	selected: "bg-emerald-500/15 text-emerald-800 dark:text-emerald-300",
	rejected: "bg-red-500/15 text-red-700 dark:text-red-300",
	// Phase 9.2: only set by a student withdrawal (placement management).
	withdrawn: "bg-slate-500/10 text-slate-600 dark:text-slate-400",
}

export default function DriveDetailPage() {
	const params = useParams<{ id: string }>()
	const driveId = params.id

	const [drive, setDrive] = useState<Drive | null>(null)
	const [tab, setTab] = useState<"eligibility" | "applicants">("eligibility")
	const [eligibility, setEligibility] = useState<Eligibility[]>([])
	const [eligibleOnly, setEligibleOnly] = useState(false)
	const [applicants, setApplicants] = useState<Applicant[]>([])
	const [loading, setLoading] = useState(true)
	const [driveError, setDriveError] = useState<DescribedApiError | null>(null)
	const [listError, setListError] = useState<DescribedApiError | null>(null)
	const [error, setError] = useState<string | null>(null)
	const [rejecting, setRejecting] = useState<Applicant | null>(null)
	const [notice, setNotice] = useState("")
	const noticeRef = useRef<HTMLParagraphElement>(null)

	const loadDrive = useCallback(async () => {
		setDriveError(null)
		try {
			setDrive(await api.get<Drive>(`/drives/${driveId}`))
		} catch (err) {
			setDriveError(describeApiError(err, "We couldn't load this drive."))
		}
	}, [driveId])

	const loadEligibility = useCallback(async () => {
		setLoading(true)
		setListError(null)
		try {
			const rows = await api.get<Eligibility[]>(
				`/drives/${driveId}/eligibility?eligible_only=${eligibleOnly}`,
			)
			setEligibility(rows)
		} catch (err) {
			setListError(describeApiError(err, "We couldn't check who is eligible."))
		} finally {
			setLoading(false)
		}
	}, [driveId, eligibleOnly])

	const loadApplicants = useCallback(async () => {
		setLoading(true)
		setListError(null)
		try {
			setApplicants(
				await api.get<Applicant[]>(`/drives/${driveId}/applications`),
			)
		} catch (err) {
			setListError(describeApiError(err, "We couldn't load the applicants."))
		} finally {
			setLoading(false)
		}
	}, [driveId])

	useEffect(() => {
		loadDrive()
	}, [loadDrive])

	useEffect(() => {
		if (tab === "eligibility") loadEligibility()
		else loadApplicants()
	}, [tab, loadEligibility, loadApplicants])

	async function decide(applicant: Applicant, status: AppStatus) {
		// L2: a withdrawal is final; never send a staff decision for it.
		if (isWithdrawn(applicant.status)) return
		setError(null)
		setNotice("")
		try {
			await api.patch(
				`/drives/applications/${applicant.application_id}/status`,
				{ status },
			)
			await loadApplicants()
		} catch (err) {
			setError(
				err instanceof ApiError ? err.message : "Could not update applicant.",
			)
		}
	}

	// Reject is confirmed in a dialog first; a failure is shown there.
	async function reject(applicant: Applicant) {
		await api.patch(
			`/drives/applications/${applicant.application_id}/status`,
			{ status: "rejected" },
		)
		await loadApplicants()
		setRejecting(null)
		setNotice(`The application of ${applicant.full_name} was rejected.`)
	}

	// The Reject button is now disabled, so focus moves to the result.
	useEffect(() => {
		if (notice) noticeRef.current?.focus()
	}, [notice])

	const tabClass = (active: boolean) =>
		`rounded-lg px-4 py-2 text-sm transition ${
			active ? "bg-indigo-50 dark:bg-indigo-500/15 text-indigo-700 dark:text-indigo-200" : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-white/10"
		}`

	return (
		<div>
			<Link
				href="/dashboard/drives"
				className="text-sm text-slate-500 dark:text-slate-400 transition hover:text-slate-900 dark:hover:text-white"
			>
				← Back to drives
			</Link>

			{/* Drive header */}
			<div className="mt-3 flex flex-wrap items-center gap-3">
				<h1 className="text-2xl font-bold">
					{drive ? drive.company_name : "Drive"}
				</h1>
				{drive && (
					<span
						className={`rounded-full px-2 py-0.5 text-xs ${
							drive.is_open
								? "bg-emerald-500/15 text-emerald-800 dark:text-emerald-300"
								: "bg-slate-500/15 text-slate-600 dark:text-slate-400"
						}`}
					>
						{drive.is_open ? "Open" : "Closed"}
					</span>
				)}
			</div>
			{drive && (
				<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
					{drive.role_title}
					{drive.package_lpa != null ? ` · ${drive.package_lpa} LPA` : ""} · Min
					CGPA {drive.min_cgpa} · Min attendance {drive.min_attendance}% · Min
					projects {drive.min_verified_projects}
					{drive.required_skills ? ` · Skills: ${drive.required_skills}` : ""}
				</p>
			)}

			{driveError && (
				<div className="mt-4">
					<LoadFailure failure={driveError} onRetry={loadDrive} />
				</div>
			)}

			{/* Tabs */}
			<div className="mt-6 flex gap-2">
				<button
					aria-pressed={tab === "eligibility"}
					onClick={() => setTab("eligibility")}
					className={tabClass(tab === "eligibility")}
				>
					Eligibility
				</button>
				<button
					aria-pressed={tab === "applicants"}
					onClick={() => setTab("applicants")}
					className={tabClass(tab === "applicants")}
				>
					Applicants
				</button>
			</div>

			<p
				ref={noticeRef}
				role="status"
				tabIndex={-1}
				className={notice ? "mt-4 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-800 dark:text-emerald-300" : "sr-only"}
			>
				{notice}
			</p>

			{error && (
				<p role="alert" className="mt-4 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300">
					{error}
				</p>
			)}

			{/* Eligibility tab */}
			{tab === "eligibility" && (
				<div className="mt-5">
					<label className="flex items-center gap-2 text-sm text-slate-600 dark:text-slate-300">
						<input
							type="checkbox"
							checked={eligibleOnly}
							onChange={(e) => setEligibleOnly(e.target.checked)}
						/>
						Show eligible students only
					</label>

					{listError ? (
						<div className="mt-4">
							<LoadFailure failure={listError} onRetry={loadEligibility} />
						</div>
					) : loading ? (
						<p className="mt-4 text-slate-500 dark:text-slate-400">Running eligibility engine...</p>
					) : eligibility.length === 0 ? (
						<p className="mt-4 text-slate-500 dark:text-slate-400">No students to evaluate.</p>
					) : (
						<div className="mt-4 space-y-3">
							{eligibility.map((row) => (
								<div
									key={row.student_id}
								className="rounded-xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-4"
								>
									<div className="flex flex-wrap items-center justify-between gap-2">
										<div className="font-medium">{row.full_name}</div>
										<span
											className={`rounded-full px-2 py-0.5 text-xs ${
												row.eligible
													? "bg-emerald-500/15 text-emerald-800 dark:text-emerald-300"
													: "bg-red-500/15 text-red-700 dark:text-red-300"
											}`}
										>
											{row.eligible ? "Eligible" : "Not eligible"}
										</span>
									</div>
									<div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
										CGPA {row.cgpa} · Attendance {row.attendance}% · Verified
										skills {row.verified_skills} · Verified projects{" "}
										{row.verified_projects}
									</div>
									<div className="mt-3 flex flex-wrap gap-2">
										{row.reasons.map((reason) => (
											<span
												key={reason.criterion}
												className={`rounded-md px-2 py-1 text-xs ${
													reason.passed
														? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
														: "bg-red-500/10 text-red-700 dark:text-red-300"
												}`}
											>
												{reason.passed ? "✓" : "✗"} {reason.criterion}:{" "}
												{reason.detail}
											</span>
										))}
									</div>
								</div>
							))}
						</div>
					)}
				</div>
			)}

			{/* Applicants tab */}
			{tab === "applicants" && (
				<div className="mt-5">
					{listError ? (
						<LoadFailure failure={listError} onRetry={loadApplicants} />
					) : loading ? (
						<p className="text-slate-500 dark:text-slate-400">Loading applicants...</p>
					) : applicants.length === 0 ? (
						<p className="text-slate-500 dark:text-slate-400">No applications yet.</p>
					) : (
						<div className="space-y-3">
							{applicants.map((applicant) => (
								<div
									key={applicant.application_id}
									className="rounded-xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-4"
								>
									<div className="flex flex-wrap items-center justify-between gap-2">
										<div className="font-medium">{applicant.full_name}</div>
										<span
											className={`rounded-full px-2 py-0.5 text-xs capitalize ${STATUS_STYLES[applicant.status]}`}
										>
											{applicant.status}
										</span>
									</div>
									<div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
										CGPA {applicant.cgpa} · Attendance {applicant.attendance}% ·
										Verified skills {applicant.verified_skills} · Verified
										projects {applicant.verified_projects}
										{applicant.eligible ? "" : " · (no longer eligible)"}
									</div>
									<LegacyDecisionButtons
										applicationId={applicant.application_id}
										status={applicant.status}
										onDecide={(target) => {
											if (target !== "rejected") return void decide(applicant, target)
											setError(null)
											setNotice("")
											setRejecting(applicant)
										}}
									/>
								</div>
							))}
						</div>
					)}
				</div>
			)}

			{rejecting && (
				<RejectApplicationDialog
					applicant={rejecting}
					driveName={drive ? `${drive.company_name} — ${drive.role_title}` : "This drive"}
					onReject={() => reject(rejecting)}
					onClose={() => setRejecting(null)}
				/>
			)}
		</div>
	)
}
