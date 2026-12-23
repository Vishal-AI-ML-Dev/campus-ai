import assert from "node:assert/strict"
import { test } from "node:test"
import { consentStatus } from "../../src/components/ai-consent/aiConsentCore.ts"

const given = { ai_processing: true, profile_context: true, needs_review: false }

test("AI consent card asks whenever something is missing", () => {
	assert.equal(consentStatus({ ...given, ai_processing: false, profile_context: false }, false).missing, true)
	assert.equal(consentStatus({ ...given, needs_review: true }, false).missing, true)
	assert.equal(consentStatus({ ...given, profile_context: false }, true).missing, true)
})

test("AI consent card is collapsed once the needed consent exists", () => {
	assert.equal(consentStatus(given, true).missing, false)
	assert.equal(consentStatus({ ...given, profile_context: false }, false).missing, false)
})
