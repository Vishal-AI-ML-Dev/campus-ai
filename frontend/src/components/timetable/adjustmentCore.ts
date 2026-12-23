// Pure logic of the lecture-adjustment panels (unit tested).

export type Lecture = {
	teacher_name: string | null
	section_name: string | null
	subject_name: string | null
	room: string | null
	date: string
	start_time: string
	end_time: string
}

export type DayLecture = Lecture & { adjusted: boolean; original_teacher_name: string | null; mine: boolean }

export type Adjustment = {
	id: number
	status: "pending" | "accepted" | "declined" | "cancelled" | "closed"
	reason: string
	lecture: Lecture
	substitute_name: string | null
	requested_by_me: boolean
	my_offer: "offered" | "accepted" | "rejected" | "unavailable" | "withdrawn" | null
}

export const STATUS_LABEL: Record<Adjustment["status"], string> = {
	pending: "Waiting for an answer",
	accepted: "Substitute confirmed",
	declined: "Nobody accepted",
	cancelled: "Cancelled",
	closed: "Closed without a substitute",
}

/** Build flag NEXT_PUBLIC_SMART_TIMETABLE_ENABLED (default off). */
export function smartTimetableEnabled(value = process.env.NEXT_PUBLIC_SMART_TIMETABLE_ENABLED): boolean {
	return value === "true"
}

/** 0 = Monday .. 6 = Sunday, like the backend; null for an unusable date. */
export function weekdayOf(isoDate: string): number | null {
	const d = new Date(`${isoDate}T00:00:00Z`)
	return Number.isNaN(d.getTime()) ? null : (d.getUTCDay() + 6) % 7
}

export function lectureLabel(l: Lecture): string {
	return [`${l.start_time} - ${l.end_time}`, l.subject_name, l.section_name, l.room ? `Room ${l.room}` : null].filter(Boolean).join(" · ")
}

/** Today's date in the browser's own time zone, as YYYY-MM-DD. */
export function localToday(now = new Date()): string {
	const pad = (n: number) => String(n).padStart(2, "0")
	return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}
