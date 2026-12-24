"use client"

// Student panel: read-only weekly timetable for the student's own section.
import { useCallback, useEffect, useState } from "react"

import { describeApiError, type DescribedApiError } from "@/lib/apiErrors"
import { LoadFailure } from "@/components/ui/states"
import { DAYS, TimetableEntry, formatTime, myTimetable } from "./timetableApi"

export default function TimetableStudentPanel() {
  const [entries, setEntries] = useState<TimetableEntry[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<DescribedApiError | null>(null)

  const load = useCallback(() => {
    setLoading(true)
    setError(null)
    myTimetable()
      .then(setEntries)
      .catch((e) =>
        setError(describeApiError(e, "We couldn't load your timetable."))
      )
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    load()
  }, [load])

  if (loading) return <p className="text-sm text-gray-500 dark:text-slate-400">Loading...</p>
  if (error) return <LoadFailure failure={error} onRetry={load} />
  if (entries.length === 0) {
    return (
      <p className="text-sm text-gray-500 dark:text-slate-400">
        No classes scheduled yet. If you have not been assigned to a section,
        ask your admin.
      </p>
    )
  }

  return (
    <div className="space-y-4">
      {DAYS.map((dayName, idx) => {
        const dayEntries = entries
          .filter((e) => e.day_of_week === idx)
          .sort((a, b) => a.start_time.localeCompare(b.start_time))
        if (dayEntries.length === 0) return null
        return (
          <div key={idx}>
            <h2 className="mb-2 text-xs font-bold uppercase tracking-wide text-gray-500 dark:text-slate-400">
              {dayName}
            </h2>
            <ul className="space-y-2">
              {dayEntries.map((e) => (
                <li
                  key={e.id}
                  className="rounded border border-gray-200 dark:border-white/10 px-3 py-2"
                >
                  <span className="font-medium text-gray-800 dark:text-slate-200">
                    {formatTime(e.start_time)} - {formatTime(e.end_time)}
                  </span>
                  {e.subject_name && (
                    <span className="ml-2 text-gray-700 dark:text-slate-300">{e.subject_name}</span>
                  )}
                  <span className="ml-2 text-sm text-gray-500 dark:text-slate-400">
                    {e.room ? `Room: ${e.room}` : ""}
                    {e.teacher_name ? ` - ${e.teacher_name}` : ""}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )
      })}
    </div>
  )
}
