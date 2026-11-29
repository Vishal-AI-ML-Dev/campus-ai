/**
 * Campus AI - Account: change password (CA-03.1 / CA-03.3).
 *
 * Every role. Shown only in builds with NEXT_PUBLIC_PASSWORD_MANAGEMENT_ENABLED;
 * the backend (PASSWORD_MANAGEMENT_ENABLED) answers 404 while its flag is off.
 *
 * Backend endpoint:
 *   POST /auth/change-password   body { current_password, new_password }
 */

"use client"

import { ChangePasswordPanel } from "@/components/account/ChangePasswordPanel"
import { passwordManagementEnabled } from "@/components/account/passwordPolicy"
import { EmptyState } from "@/components/ui/states"

const ENABLED = passwordManagementEnabled()

export default function AccountPasswordPage() {
	if (!ENABLED) {
		return (
			<EmptyState
				title="Password management is not available"
				description="Ask your institute administrator if you need to change your password."
			/>
		)
	}
	return <ChangePasswordPanel />
}
