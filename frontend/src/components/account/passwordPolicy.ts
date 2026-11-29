/**
 * CA-03 Account & Password Management - pure helpers (no React, no aliases, so
 * `npm run test:unit` can import this file directly).
 *
 * Build flag NEXT_PUBLIC_PASSWORD_MANAGEMENT_ENABLED (default OFF). The backend
 * flag PASSWORD_MANAGEMENT_ENABLED decides what is enforced; this one only
 * decides whether the UI is shown. Off = no nav entry, no reset action, no
 * forced redirect.
 *
 * New-password policy (mirrors backend/app/core/security.py): at least 12
 * characters and at most 72 UTF-8 bytes. Values are never trimmed.
 */

export const PASSWORD_MIN_CHARS = 12
export const PASSWORD_MAX_BYTES = 72
export const ACCOUNT_PASSWORD_PATH = "/dashboard/account/password"
/** Backend 403 detail while a forced password change is pending. */
export const PASSWORD_CHANGE_REQUIRED = "password_change_required"

/** True only when the build flag is exactly "true". */
export function passwordManagementEnabled(
	value: string | undefined = process.env.NEXT_PUBLIC_PASSWORD_MANAGEMENT_ENABLED,
): boolean {
	return value === "true"
}

/** UTF-8 byte length (what bcrypt limits), not the JS UTF-16 length. */
export function utf8ByteLength(value: string): number {
	return new TextEncoder().encode(value).length
}

/** Character count by code point (an emoji counts as one character). */
export function charLength(value: string): number {
	return Array.from(value).length
}

/** Why `password` breaks the policy, or null. */
export function newPasswordProblem(password: string): string | null {
	if (charLength(password) < PASSWORD_MIN_CHARS) {
		return `Use at least ${PASSWORD_MIN_CHARS} characters.`
	}
	if (utf8ByteLength(password) > PASSWORD_MAX_BYTES) {
		return `Use at most ${PASSWORD_MAX_BYTES} bytes (fewer characters if you use accented letters or emoji).`
	}
	return null
}

export type ChangePasswordForm = { current: string; next: string; confirm: string }

/** First problem with the change-password form, or null when it may be submitted. */
export function changePasswordFormProblem(form: ChangePasswordForm): string | null {
	if (!form.current) return "Enter your current password."
	const policy = newPasswordProblem(form.next)
	if (policy) return `New password: ${policy}`
	if (form.next !== form.confirm) return "The new passwords do not match."
	if (form.next === form.current) return "The new password must be different from the current one."
	return null
}

/**
 * Where the dashboard must send the user, or null to stay. Only redirects when
 * the feature is on AND the backend says a change is required AND the user is
 * not already on the password page (so it can never loop).
 */
export function forcedChangeRedirect(
	pathname: string,
	mustChangePassword: boolean | undefined,
	enabled: boolean,
): string | null {
	if (!enabled || !mustChangePassword) return null
	if (pathname === ACCOUNT_PASSWORD_PATH || pathname.startsWith(`${ACCOUNT_PASSWORD_PATH}/`)) return null
	return ACCOUNT_PASSWORD_PATH
}
