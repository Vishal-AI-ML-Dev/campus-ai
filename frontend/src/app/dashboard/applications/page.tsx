/**
 * Campus AI - TPO applications inbox (cross-drive).
 *
 * Place this file at: src/app/dashboard/applications/page.tsx
 *
 * Pick a drive, see its applicants (with a verified-data snapshot), filter by
 * status, and shortlist / select / reject (reject asks first). This is the dedicated workspace
 * version of the applicants tab on a single drive.
 *
 * Backend endpoints:
 *   GET   /drives                                     (drive list)
 *   GET   /drives/{id}/applications?status_filter=    (applicants)
 *   PATCH /drives/applications/{application_id}/status  body: { status, note? }
 */

"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import Link from "next/link"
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
	is_open: boolean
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

export default function ApplicationsPage() {
	const [drives, setDrives] = useState<Drive[]>([])
	const [selectedDriveId, setSelectedDriveId] = useState<number | null>(null)
	const [statusFilter, setStatusFilter] = useState<"" | AppStatus>("")
	const [applicants, setApplicants] = useState<Applicant[]>([])
	const [loading, setLoading] = useState(true)
	const [loadingApps, setLoadingApps] = useState(false)
	const [drivesError, setDrivesError] = useState<DescribedApiError | null>(null)
	const [appsError, setAppsError] = useState<DescribedApiError | null>(null)
	const [error, setError] = useState<string | null>(null)
	const [rejecting, setRejecting] = useState<Applicant | null>(null)
	const [notice, setNotice] = useState("")
	const noticeRef = useRef<HTMLParagraphElement>(null)

	// Load the drive list once; default-select the first drive.
	const loadDrives = useCallback(async () => {
		setLoading(true)
		setDrivesError(null)
		try {
			const rows = await api.get<Drive[]>("/drives")
			setDrives(rows)
			if (rows.length > 0) setSelectedDriveId(rows[0].id)
		} catch (err) {
			setDrivesError(describeApiError(err, "We couldn't load the drives."))
		} finally {
			setLoading(false)
		}
	}, [])

	useEffect(() => {
		loadDrives()
	}, [loadDrives])

	const loadApplicants = useCallback(async () => {
		if (selectedDriveId == null) {
			setApplicants([])
			return
		}
		setLoadingApps(true)
		setAppsError(null)
		try {
			const qs = statusFilter ? `?status_filter=${statusFilter}` : ""
			setApplicants(
				await api.get<Applicant[]>(
					`/drives/${selectedDriveId}/applications${qs}`,
				),
			)
		} catch (err) {
			setAppsError(describeApiError(err, "We couldn't load the applicants."))
		} finally {
			setLoadingApps(false)
		}
	}, [selectedDriveId, statusFilter])

	useEffect(() => {
		loadApplicants()
	}, [loadApplicants])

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

	// The Reject button is now disabled or gone, so focus moves to the result.
	useEffect(() => {
		if (notice) noticeRef.current?.focus()
	}, [notice])

	const drive = drives.find((d) => d.id === selectedDriveId)

	const selectClass =
		"rounded-lg border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-3 py-2 text-sm outline-none focus:border-indigo-400"

	return (
		<div>
			<h1 className="text-2xl font-bold">Applications</h1>
			<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
				Review applicants per drive and decide who moves forward.
			</p>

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

			{drivesError ? (
				<div className="mt-6">
					<LoadFailure failure={drivesError} onRetry={loadDrives} />
				</div>
			) : loading ? (
				<p className="mt-6 text-slate-500 dark:text-slate-400">Loading drives...</p>
			) : drives.length === 0 ? (
				<p className="mt-6 text-slate-500 dark:text-slate-400">
					No drives yet. Create one on the{" "}
					<Link href="/dashboard/drives" className="text-indigo-600 dark:text-indigo-300 underline">
						Drives
					</Link>{" "}
					page first.
				</p>
			) : (
				<>
					{/* Controls */}
					<div className="mt-6 flex flex-wrap items-center gap-3">
						<select
							aria-label="Drive"
							value={selectedDriveId ?? ""}
							onChange={(e) => setSelectedDriveId(Number(e.target.value))}
							className={selectClass}
						>
							{drives.map((drive) => (
								<option key={drive.id} value={drive.id}>
									{drive.company_name} — {drive.role_title}
									{drive.is_open ? "" : " (closed)"}
								</option>
							))}
						</select>

						<select
							aria-label="Filter by status"
							value={statusFilter}
							onChange={(e) =>
								setStatusFilter(e.target.value as "" | AppStatus)
							}
							className={selectClass}
						>
							<option value="">All statuses</option>
							<option value="applied">Applied</option>
							<option value="shortlisted">Shortlisted</option>
							<option value="selected">Selected</option>
							<option value="rejected">Rejected</option>
							<option value="withdrawn">Withdrawn</option>
						</select>

						{selectedDriveId != null && (
							<Link
								href={`/dashboard/drives/${selectedDriveId}`}
								className="text-sm text-slate-500 dark:text-slate-400 transition hover:text-slate-900 dark:hover:text-white"
							>
								Open drive detail →
							</Link>
						)}
					</div>

					{/* Applicants */}
					<div className="mt-6">
						{appsError ? (
							<LoadFailure failure={appsError} onRetry={loadApplicants} />
						) : loadingApps ? (
							<p className="text-slate-500 dark:text-slate-400">Loading applicants...</p>
						) : applicants.length === 0 ? (
							<p className="text-slate-500 dark:text-slate-400">
								No applications for this drive yet.
							</p>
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
				</>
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
