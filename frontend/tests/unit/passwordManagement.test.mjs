// CA-03 unit tests: password policy, forced-change redirect, and static guards on
// the password UI (no browser storage, no logging, flag-gated). Run: npm run test:unit
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { describe, it } from "node:test"
import { fileURLToPath } from "node:url"
import {
	ACCOUNT_PASSWORD_PATH,
	PASSWORD_CHANGE_REQUIRED,
	PASSWORD_MAX_BYTES,
	PASSWORD_MIN_CHARS,
	changePasswordFormProblem,
	forcedChangeRedirect,
	newPasswordProblem,
	passwordManagementEnabled,
	utf8ByteLength,
} from "../../src/components/account/passwordPolicy.ts"

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..")
const read = (...p) => readFileSync(join(ROOT, ...p), "utf8")

describe("password policy (mirrors the backend)", () => {
	it("uses the approved limits", () => {
		assert.equal(PASSWORD_MIN_CHARS, 12)
		assert.equal(PASSWORD_MAX_BYTES, 72)
		assert.equal(PASSWORD_CHANGE_REQUIRED, "password_change_required")
	})
	it("enforces 12 characters minimum", () => {
		assert.ok(newPasswordProblem("a".repeat(11)))
		assert.equal(newPasswordProblem("a".repeat(12)), null)
	})
	it("enforces 72 UTF-8 bytes maximum (not UTF-16 length)", () => {
		assert.equal(newPasswordProblem("a".repeat(72)), null)
		assert.ok(newPasswordProblem("a".repeat(73)))
		const accented = "é".repeat(37) // 37 chars, 74 bytes
		assert.equal(utf8ByteLength(accented), 74)
		assert.ok(newPasswordProblem(accented))
	})
	it("never trims: spaces count", () => {
		assert.equal(newPasswordProblem("   twelve   "), null)
	})
	it("validates the change form", () => {
		const ok = { current: "old-password", next: "correct-horse-battery", confirm: "correct-horse-battery" }
		assert.equal(changePasswordFormProblem(ok), null)
		assert.ok(changePasswordFormProblem({ ...ok, current: "" }))
		assert.ok(changePasswordFormProblem({ ...ok, confirm: "different-value!!" }))
		assert.ok(changePasswordFormProblem({ ...ok, next: "short", confirm: "short" }))
		assert.ok(
			changePasswordFormProblem({ current: "same-password-1", next: "same-password-1", confirm: "same-password-1" }),
		)
	})
})

describe("feature flag", () => {
	it("is on only for the exact string true", () => {
		assert.equal(passwordManagementEnabled(undefined), false)
		assert.equal(passwordManagementEnabled(""), false)
		assert.equal(passwordManagementEnabled("1"), false)
		assert.equal(passwordManagementEnabled("TRUE"), false)
		assert.equal(passwordManagementEnabled("true"), true)
	})
})

describe("forced-change redirect", () => {
	it("redirects only when enabled and required", () => {
		assert.equal(forcedChangeRedirect("/dashboard", true, true), ACCOUNT_PASSWORD_PATH)
		assert.equal(forcedChangeRedirect("/dashboard/users", true, true), ACCOUNT_PASSWORD_PATH)
		assert.equal(forcedChangeRedirect("/dashboard", true, false), null) // flag off: never
		assert.equal(forcedChangeRedirect("/dashboard", false, true), null)
		assert.equal(forcedChangeRedirect("/dashboard", undefined, true), null)
	})
	it("never loops on the password page", () => {
		assert.equal(forcedChangeRedirect(ACCOUNT_PASSWORD_PATH, true, true), null)
	})
	it("is wired into the AuthProvider", () => {
		const auth = read("src", "lib", "auth.tsx")
		assert.match(auth, /forcedChangeRedirect\(/)
		assert.match(auth, /must_change_password/)
	})
})

describe("password UI guards", () => {
	const files = [
		["src", "components", "account", "ChangePasswordPanel.tsx"],
		["src", "components", "account", "accountApi.ts"],
		["src", "components", "admin", "ResetPasswordDialog.tsx"],
		["src", "app", "dashboard", "users", "page.tsx"],
	]
	for (const f of files) {
		it(`${f.at(-1)} never stores or logs passwords`, () => {
			const src = read(...f)
			assert.doesNotMatch(src, /localStorage|sessionStorage|indexedDB|console\./)
		})
	}
	it("reset action and nav entry are flag-gated", () => {
		assert.match(read("src", "app", "dashboard", "users", "page.tsx"), /PASSWORD_MANAGEMENT_UI && !isSelf && !u\.approval_pending/)
		assert.match(read("src", "components", "AppShell.tsx"), /PASSWORD_MANAGEMENT_UI\s*\?/)
	})
	it("password page uses the expected route", () => {
		assert.equal(ACCOUNT_PASSWORD_PATH, "/dashboard/account/password")
		read("src", "app", "dashboard", "account", "password", "page.tsx")
	})
})
