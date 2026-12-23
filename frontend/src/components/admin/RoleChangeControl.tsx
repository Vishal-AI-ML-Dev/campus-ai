"use client"

// Change a user's role in two steps: pick the role, then confirm. A role decides
// what the person can see and do, so picking one must never save it by itself
// (on Windows, arrow keys on a closed <select> already change its value).
//
// Focus stays on the select while roles are browsed; the question follows it in
// the tab order and is announced through a live region. The backend
// (PATCH /admin/users/{id}/role, admins only) still decides whether the change
// is allowed.

import { useEffect, useRef, useState, type KeyboardEvent } from "react"
import { dangerBtn, secondaryBtn } from "@/components/institute-admin/ui"
import type { Role } from "@/lib/auth"

const ROLE_NAMES: Record<Role, string> = {
	student: "Student",
	teacher: "Teacher",
	tpo: "TPO (placement office)",
	admin: "Admin",
	recruiter: "Recruiter",
}

export function roleName(role: Role): string {
	return ROLE_NAMES[role] ?? role
}

export function RoleChangeControl({
	user,
	roles,
	disabled = false,
	className,
	onChange,
}: {
	user: { id: number; full_name: string; email: string; role: Role }
	roles: readonly Role[]
	disabled?: boolean
	className?: string
	/** Sends the change. Resolves when it is finished, whether it worked or not. */
	onChange: (role: Role) => Promise<void>
}) {
	const [picked, setPicked] = useState<Role | null>(null)
	const [saving, setSaving] = useState(false)
	// A ref, not state: two clicks in the same tick must send one request.
	const sending = useRef(false)
	const selectRef = useRef<HTMLSelectElement>(null)
	const refocus = useRef(false)

	// Back to the select once the question is gone and it can take focus again.
	useEffect(() => {
		if (!refocus.current || saving || picked !== null) return
		refocus.current = false
		selectRef.current?.focus()
	}, [picked, saving])

	const next = picked !== null && picked !== user.role ? picked : null
	const question = next
		? `Change ${user.full_name} (${user.email}) from ${roleName(user.role)} to ${roleName(next)}?`
		: ""

	function cancel() {
		if (sending.current) return
		refocus.current = true
		setPicked(null)
	}

	async function confirm() {
		if (next === null || sending.current) return
		sending.current = true
		setSaving(true)
		try {
			await onChange(next)
		} finally {
			sending.current = false
			refocus.current = true
			setSaving(false)
			setPicked(null)
		}
	}

	function onKeyDown(e: KeyboardEvent) {
		if (e.key !== "Escape" || next === null) return
		e.stopPropagation()
		cancel()
	}

	return (
		<div className="flex flex-wrap items-center gap-2" onKeyDown={onKeyDown}>
			<select
				ref={selectRef}
				aria-label={`Role for ${user.full_name}`}
				value={next ?? user.role}
				onChange={(e) => setPicked(e.target.value as Role)}
				disabled={disabled || saving}
				className={className}
			>
				{/* A role that cannot be assigned here (recruiter) is still shown as it is. */}
				{(roles.includes(user.role) ? roles : [user.role, ...roles]).map((r) => (
					<option key={r} value={r} disabled={!roles.includes(r)}>
						{r}
					</option>
				))}
			</select>
			<span role="status" className="sr-only">
				{next ? `${question} Not saved yet: confirm or cancel.` : ""}
			</span>
			{next ? (
				<div
					role="group"
					aria-label={question}
					className="flex max-w-md flex-wrap items-center gap-2 rounded-lg border border-amber-400/50 bg-amber-50 p-3 text-xs text-slate-700 dark:bg-amber-500/10 dark:text-slate-200"
				>
					<p className="w-full">
						<span className="font-medium">{question}</span> Their permissions change right away: they lose access to{" "}
						{roleName(user.role)} pages and actions and get those of {roleName(next)}.
					</p>
					<button type="button" className={dangerBtn} aria-disabled={saving} onClick={confirm}>
						{saving ? "Changing role..." : "Yes, change role"}
					</button>
					<button type="button" className={secondaryBtn} disabled={saving} onClick={cancel}>
						Cancel
					</button>
				</div>
			) : null}
		</div>
	)
}
