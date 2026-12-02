// CA-09 M7 unit tests: a coding round that expired before it started says "expired";
// every other abandoned round keeps saying "cancelled". Run: npm run test:unit
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { describe, it } from "node:test"
import { fileURLToPath } from "node:url"
import { codingEnd } from "../../src/components/mock-interview/coding/codingFlow.ts"

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..")
const finished = readFileSync(join(ROOT, "src", "components", "mock-interview", "coding", "CodingFinished.tsx"), "utf8")

describe("CA-09 M7: coding round end state", () => {
	it("pending_expired abandoned rounds are expired", () => {
		assert.equal(codingEnd({ status: "abandoned", end_reason: "pending_expired" }), "expired")
	})
	it("other abandoned rounds stay cancelled (declined, cancelled, unknown reason)", () => {
		for (const end_reason of ["abandoned", "consent_declined", null, undefined])
			assert.equal(codingEnd({ status: "abandoned", end_reason }), "cancelled")
	})
	it("completed rounds are complete, whatever the reason (incl. time-out)", () => {
		assert.equal(codingEnd({ status: "completed", end_reason: "time_up" }), "complete")
		assert.equal(codingEnd({ status: "completed", end_reason: "pending_expired" }), "complete")
	})
	it("the finished screen uses the helper and shows the expired wording", () => {
		assert.match(finished, /codingEnd\(session\)/)
		assert.match(finished, /Coding round expired/)
		assert.match(finished, /not started within 30 minutes/)
		assert.match(finished, /Coding round cancelled/) // unchanged for real cancellations
		assert.match(finished, /Your code was saved but not run, so there is no score\./)
	})
})
