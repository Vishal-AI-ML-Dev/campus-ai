import assert from "node:assert/strict"
import { test } from "node:test"
import { lectureLabel, localToday, smartTimetableEnabled, weekdayOf } from "../../src/components/timetable/adjustmentCore.ts"

test("smart timetable is off unless the build flag is exactly true", () => {
	for (const v of [undefined, "", "false", "1", "TRUE"]) assert.equal(smartTimetableEnabled(v), false)
	assert.equal(smartTimetableEnabled("true"), true)
})

test("weekday numbers match the backend (0 = Monday)", () => {
	assert.equal(weekdayOf("2026-12-21"), 0)
	assert.equal(weekdayOf("2026-12-27"), 6)
	assert.equal(weekdayOf(""), null)
})

test("labels skip what is not set, and today uses the local date", () => {
	const l = { teacher_name: "T", section_name: "A", subject_name: "DBMS", room: null, date: "2026-12-21", start_time: "09:00", end_time: "10:00" }
	assert.equal(lectureLabel(l), "09:00 - 10:00 · DBMS · A")
	assert.equal(localToday(new Date(2026, 0, 5, 23, 59)), "2026-01-05")
})
