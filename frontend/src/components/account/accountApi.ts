/**
 * CA-03 API helpers. Passwords go only in JSON request bodies - never in URLs,
 * logs or browser storage.
 *
 *   POST /auth/change-password              body { current_password, new_password } -> { access_token }
 *        (sets fresh auth cookies; 400 = wrong current password, 422 = policy)
 *   POST /admin/users/{id}/reset-password   -> { user, temporary_password, must_change_password, sessions_revoked }
 */

import { api } from "@/lib/api"

export type AdminPasswordReset = {
	user: { id: number; email: string; full_name: string }
	temporary_password: string
	must_change_password: boolean
	sessions_revoked: number
}

export function changePassword(currentPassword: string, newPassword: string): Promise<unknown> {
	return api.post("/auth/change-password", {
		current_password: currentPassword,
		new_password: newPassword,
	})
}

export function adminResetPassword(userId: number): Promise<AdminPasswordReset> {
	return api.post<AdminPasswordReset>(`/admin/users/${userId}/reset-password`)
}
