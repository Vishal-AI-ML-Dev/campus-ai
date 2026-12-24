"use client"

// Route: /dashboard/timetable
// Role-aware: teachers/admins manage a section's schedule; students view
// their own weekly timetable (read-only).
import { useCurrentUser } from "@/lib/auth"
import TimetableManagerPanel from "@/components/timetable/TimetableManagerPanel"
import TimetableStudentPanel from "@/components/timetable/TimetableStudentPanel"
import LectureAdjustments from "@/components/timetable/LectureAdjustments"

const ICON = "\u{1F4C5}"

export default function TimetablePage() {
  const { user: me } = useCurrentUser()

  const isManager = me?.role === "teacher" || me?.role === "admin"

  return (
    <div className="mx-auto max-w-3xl p-6">
      <h1 className="mb-1 text-2xl font-bold text-gray-900 dark:text-slate-100">{ICON} Timetable</h1>
      <p className="mb-6 text-sm text-gray-500 dark:text-slate-400">
        {isManager
          ? "Manage the weekly class schedule for a section."
          : "Your weekly class schedule."}
      </p>
      {me && me.role !== "recruiter" ? <LectureAdjustments role={me.role} /> : null}
      {!me ? (
        <p className="text-sm text-gray-500 dark:text-slate-400">Loading...</p>
      ) : isManager ? (
        <TimetableManagerPanel role={me.role} />
      ) : (
        <TimetableStudentPanel />
      )}
    </div>
  )
}
