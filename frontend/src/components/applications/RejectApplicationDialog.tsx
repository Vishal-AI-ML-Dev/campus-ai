"use client"

// Asks before an application is rejected on the legacy applications page.
// Nothing is sent until "Yes, reject". A failure keeps the dialog open with the
// reason. The backend (PATCH /drives/applications/{id}/status, TPO only) still
// decides whether the change is allowed.

import { useRef, useState } from "react"
import { dangerBtn, secondaryBtn } from "@/components/institute-admin/ui"
import { useModalFocus } from "@/components/ui/useModalFocus"
import { describeApiError } from "@/lib/apiErrors"

export default function RejectApplicationDialog({
	applicant,
	driveName,
	onReject,
	onClose,
}: {
	applicant: { application_id: number; full_name: string; status: string }
	driveName: string
	/** Sends the rejection; throws when it was not saved. */
	onReject: () => Promise<void>
	onClose: () => void
}) {
	const [saving, setSaving] = useState(false)
	const [error, setError] = useState<string | null>(null)
	// A ref, not state: two clicks in the same tick must send one request.
	const sending = useRef(false)
	const panelRef = useRef<HTMLDivElement>(null)
	const cancelRef = useRef<HTMLButtonElement>(null)

	function close() {
		if (!sending.current) onClose()
	}
	useModalFocus(panelRef, close, cancelRef)

	async function confirm() {
		if (sending.current) return
		sending.current = true
		setSaving(true)
		setError(null)
		try {
			await onReject()
		} catch (err) {
			setError(describeApiError(err, `We couldn't reject the application of ${applicant.full_name}.`).message)
		} finally {
			sending.current = false
			setSaving(false)
		}
	}

	return (
		<div className="fixed inset-0 z-50 grid place-items-center overflow-y-auto bg-slate-900/50 p-4">
			<div
				ref={panelRef}
				role="dialog"
				aria-modal="true"
				aria-labelledby="reject-title"
				aria-describedby="reject-text"
				className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-xl dark:border-white/10 dark:bg-slate-900"
			>
				<h2 id="reject-title" className="break-words text-lg font-semibold">
					Reject the application of {applicant.full_name}?
				</h2>
				<div id="reject-text" className="mt-2 space-y-2 break-words text-sm text-slate-600 dark:text-slate-300">
					<p>
						{driveName} (application no. {applicant.application_id})
					</p>
					<p>
						The status changes from <span className="capitalize">{applicant.status}</span> to Rejected, and the
						student is notified right away. The notification cannot be taken back.
					</p>
				</div>
				{error && (
					<p role="alert" className="mt-4 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300">
						{error}
					</p>
				)}
				{/* aria-disabled, not disabled: focus stays inside while the request runs. */}
				<div className="mt-6 flex flex-wrap justify-end gap-2">
					<button ref={cancelRef} type="button" className={secondaryBtn} aria-disabled={saving} onClick={close}>
						Cancel
					</button>
					<button type="button" className={dangerBtn} aria-disabled={saving} onClick={confirm}>
						{saving ? "Rejecting..." : "Yes, reject"}
					</button>
				</div>
			</div>
		</div>
	)
}
