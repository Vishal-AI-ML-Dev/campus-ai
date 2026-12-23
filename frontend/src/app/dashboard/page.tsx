/**
 * Campus AI - role-aware dashboard home (Overview).
 *
 * Place this file at: src/app/dashboard/page.tsx  (replaces the old placeholder)
 *
 * Greets the signed-in user and shows quick-link cards for their role's
 * features. For admins it also shows a live KPI strip (counts of users by
 * role, departments, sections and drives). The layout already guards the
 * route and renders the sidebar.
 */

"use client"

import Link from "next/link"
import { useCallback, useEffect, useState } from "react"
import { api } from "@/lib/api"
import { describeApiError, isRetryableStatus, type DescribedApiError } from "@/lib/apiErrors"
import { useCurrentUser, type Role } from "@/lib/auth"
import { useApiResource } from "@/lib/useApiResource"
import { useDashboardNav } from "@/components/AppShell"
import { ErrorState, LoadFailure } from "@/components/ui/states"
import HomePanel from "@/components/student/HomePanel"
import { studentExperienceEnabled } from "@/components/student/studentCore"

// Short blurb per quick-link, keyed by destination href.
const BLURBS: Record<string, string> = {
	"/dashboard/attendance": "Your attendance record and percentage.",
	"/dashboard/academics": "Results, CGPA and per-semester SGPA.",
	"/dashboard/skills": "Claim skills with proof and track verification.",
	"/dashboard/projects": "Your projects and verified contributions.",
	"/dashboard/eca": "Log extra-curriculars and track verification.",
	"/dashboard/internships": "Log internships & OJT and track verification.",
	"/dashboard/offers": "View placement offers and accept or decline them.",
	"/dashboard/mentor": "Ask the AI mentor, grounded on your verified profile.",
	"/dashboard/verify": "Review and verify student skill & project claims.",
	"/dashboard/student": "Your classes, work, results, portfolio and placement in one place.",
	"/dashboard/gradebook": "Manage subjects and enter student marks.",
	"/dashboard/drives": "Post placement drives and check eligibility.",
	"/dashboard/applications": "Review applicants and shortlist candidates.",
	"/dashboard/users": "Manage user accounts, roles and access.",
	"/dashboard/departments": "Manage departments and sections.",
	"/dashboard/recruiter-candidates":
		"Shortlisted candidates, decisions and offers.",
	"/dashboard/recruiter-offers": "Offers your company has extended.",
	"/dashboard/recruiters":
		"Onboard companies, link drives and reveal candidate contacts.",
	"/dashboard/timetable": "Weekly class timetable.",
	"/dashboard/assignments": "Assignments, submissions and grades.",
	"/dashboard/study-hub": "Course materials and study resources.",
	"/dashboard/doubts": "Course doubt forum.",
	"/dashboard/resume": "AI resume builder, ATS check and version history.",
	"/dashboard/placements": "Browse open drives, check eligibility and apply.",
	"/dashboard/leave": "Leave and on-duty requests.",
	"/dashboard/analytics": "Attendance and performance risk analytics.",
	"/dashboard/face-enroll": "Enrol student faces for attendance.",
	"/dashboard/face-attendance": "Mark attendance from a class photo.",
	"/dashboard/placement-analytics": "Placement funnel, rate, drive and company stats.",
	"/dashboard/institute": "Institute-wide KPI snapshot.",
	"/dashboard/announcements": "Post announcements to everyone or one role.",
	"/dashboard/calendar": "Holidays, exams, events and deadlines.",
	"/dashboard/audit": "Timeline of sensitive admin actions.",
	"/dashboard/placement-hub": "Placement drives, campaigns and preparation.",
	"/dashboard/mock-interview": "Practise HR and technical interviews and get a feedback report.",
	"/dashboard/interview-operations": "Mock interview usage, latency and AI service health.",
	"/dashboard/interview-company-profiles": "Company profiles that focus practice interviews.",
}

const STUDENT_HUB_UI = studentExperienceEnabled()

const ROLE_TAGLINE: Record<Role, string> = {
	student: "Build a verified profile and stay placement-ready.",
	teacher: "Verify student claims and manage your classes.",
	tpo: "Run drives and place verified, ranked candidates.",
	admin: "Set up the institute and manage users.",
	recruiter: "Review shortlisted candidates and extend offers.",
}

export default function DashboardHome() {
	const { user } = useCurrentUser()
	// Same items as the sidebar (incl. enabled feature-flagged features).
	const nav = useDashboardNav()
	if (!user) return null

	// All role links except the Overview card itself.
	const cards = nav.filter((item) => item.href !== "/dashboard")

	return (
		<div>
			<h1 className="text-3xl font-bold">Welcome, {user.full_name}</h1>
			<p className="mt-2 text-slate-500 dark:text-slate-400">{ROLE_TAGLINE[user.role]}</p>

			{user.role === "admin" && <AdminStats />}

			{/* CA-06: the student's own summary (build flag on; hidden if the server has it off). */}
			{user.role === "student" && STUDENT_HUB_UI ? (
				<div className="mt-6">
					<HomePanel hideWhenOff />
				</div>
			) : null}

			{/* Internal college feeds are hidden from external recruiters. */}
			{user.role !== "recruiter" && (
				<>
					<AnnouncementsFeed />
					<UpcomingEvents />
				</>
			)}

			<div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
				{cards.map((item) => (
					<Link
						key={item.href}
						href={item.href}
						className="rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-5 transition hover:border-slate-300 dark:hover:border-white/20 hover:bg-slate-100 dark:hover:bg-white/10"
					>
						<div className="text-2xl">{item.icon}</div>
						<div className="mt-3 text-lg font-semibold">{item.label}</div>
						<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
							{BLURBS[item.href] ?? ""}
						</p>
					</Link>
				))}
			</div>
		</div>
	)
}

/* ------------------------------- Admin KPIs ------------------------------- */

type UserLite = { id: number; role: Role }
type DepartmentLite = { id: number }
type SectionLite = { id: number }
type DriveLite = { id: number; is_open?: boolean }

type Stats = {
	users: number
	students: number
	teachers: number
	tpos: number
	admins: number
	departments: number
	/** null = could not be loaded (shown as a dash, never as 0). */
	sections: number | null
	drives: { open: number; total: number } | null
}

function AdminStats() {
	const [stats, setStats] = useState<Stats | null>(null)
	const [loading, setLoading] = useState(true)
	const [failure, setFailure] = useState<DescribedApiError | null>(null)

	const load = useCallback(async () => {
		setLoading(true)
		setFailure(null)
		try {
			const [users, departments] = await Promise.all([
				api.get<UserLite[]>("/admin/users"),
				api.get<DepartmentLite[]>("/admin/departments"),
			])

			// Secondary counts: a failure here must not hide the rest.
			const [sections, drives] = await Promise.all([
				Promise.all(departments.map((d) => api.get<SectionLite[]>(`/admin/departments/${d.id}/sections`)))
					.then((lists) => lists.reduce((sum, list) => sum + list.length, 0))
					.catch(() => null),
				api
					.get<DriveLite[]>("/drives")
					.then((list) => ({ open: list.filter((d) => d.is_open).length, total: list.length }))
					.catch(() => null),
			])

			const next: Stats = {
				users: users.length,
				students: users.filter((u) => u.role === "student").length,
				teachers: users.filter((u) => u.role === "teacher").length,
				tpos: users.filter((u) => u.role === "tpo").length,
				admins: users.filter((u) => u.role === "admin").length,
				departments: departments.length,
				sections,
				drives,
			}
			setStats(next)
		} catch (err) {
			setStats(null)
			setFailure(describeApiError(err, "We couldn't load the institute stats."))
		} finally {
			setLoading(false)
		}
	}, [])

	useEffect(() => {
		load()
	}, [load])

	if (loading) {
		return (
			<p className="mt-6 text-sm text-slate-500 dark:text-slate-400">Loading institute stats...</p>
		)
	}
	if (failure)
		return (
			<div className="mt-6">
				<LoadFailure failure={failure} onRetry={load} />
			</div>
		)
	if (!stats) return null

	const items: { label: string; value: string; accent: string }[] = [
		{ label: "Total users", value: String(stats.users), accent: "text-slate-900 dark:text-slate-100" },
		{
			label: "Students",
			value: String(stats.students),
			accent: "text-emerald-700 dark:text-emerald-300",
		},
		{
			label: "Teachers",
			value: String(stats.teachers),
			accent: "text-indigo-600 dark:text-indigo-300",
		},
		{ label: "TPOs", value: String(stats.tpos), accent: "text-violet-600 dark:text-violet-300" },
		{
			label: "Departments",
			value: String(stats.departments),
			accent: "text-amber-700 dark:text-amber-300",
		},
		{
			label: "Sections",
			value: stats.sections === null ? "—" : String(stats.sections),
			accent: "text-sky-700 dark:text-sky-300",
		},
		{
			label: "Drives (open/total)",
			value: stats.drives ? `${stats.drives.open}/${stats.drives.total}` : "—",
			accent: "text-pink-700 dark:text-pink-300",
		},
	]

	return (
		<div className="mt-8 grid gap-4 grid-cols-2 sm:grid-cols-3 lg:grid-cols-7">
			{items.map((it) => (
				<div
					key={it.label}
					className="rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-4"
				>
					<div className={`text-2xl font-bold ${it.accent}`}>{it.value}</div>
					<div className="mt-1 text-xs text-slate-500 dark:text-slate-400">{it.label}</div>
				</div>
			))}
		</div>
	)
}


/* --------------------------- Announcements feed -------------------------- */

type FeedAudience = "all" | "student" | "teacher" | "tpo"

type FeedAnnouncement = {
	id: number
	title: string
	body: string
	audience: FeedAudience
	author_id: number | null
	created_at: string
}

const FEED_AUDIENCE_LABEL: Record<FeedAudience, string> = {
	all: "Everyone",
	student: "Students",
	teacher: "Teachers",
	tpo: "TPOs",
}

// UI audit H5: chip text uses -700 on the light tints (WCAG AA 4.5:1 for the
// 12 px labels; the -600 shades measured 2.85-3.16:1); dark mode is unchanged.
const FEED_AUDIENCE_STYLE: Record<FeedAudience, string> = {
	all: "bg-indigo-500/15 text-indigo-700 dark:text-indigo-300",
	student: "bg-emerald-500/15 text-emerald-800 dark:text-emerald-300",
	teacher: "bg-sky-500/15 text-sky-700 dark:text-sky-300",
	tpo: "bg-violet-500/15 text-violet-700 dark:text-violet-300",
}

function feedWhen(iso: string): string {
	const d = new Date(iso)
	if (Number.isNaN(d.getTime())) return iso
	return d.toLocaleString()
}

// Shown to every role on the Overview. The backend already returns only the
// announcements meant for the caller (audience "all" or their own role), so
// this is a simple read-only feed of the latest few.
function AnnouncementsFeed() {
	const feed = useApiResource<FeedAnnouncement[]>("/announcements", {
		fallbackMessage: "We couldn't load the latest announcements.",
		friendlyErrors: true,
	})
	if (feed.error)
		return (
			<div className="mt-8">
				<ErrorState
					message={feed.error}
					requestId={feed.requestId}
					onRetry={isRetryableStatus(feed.status) ? feed.reload : undefined}
				/>
			</div>
		)
	const items = feed.data ?? []
	if (items.length === 0) return null

	const top = items.slice(0, 5)

	return (
		<div className="mt-8">
			<h2 className="text-lg font-semibold">📣 Latest announcements</h2>
			<div className="mt-3 space-y-3">
				{top.map((a) => (
					<div
						key={a.id}
						className="rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-4"
					>
						<div className="flex items-center gap-2">
							<span className="font-medium">{a.title}</span>
							<span
								className={`rounded-full px-2 py-0.5 text-xs ${FEED_AUDIENCE_STYLE[a.audience]}`}
							>
								{FEED_AUDIENCE_LABEL[a.audience]}
							</span>
						</div>
						<p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{feedWhen(a.created_at)}</p>
						<p className="mt-2 whitespace-pre-wrap text-sm text-slate-600 dark:text-slate-300">
							{a.body}
						</p>
					</div>
				))}
			</div>
		</div>
	)
}


/* ---------------------------- Upcoming events ---------------------------- */

type EventCategory = "holiday" | "exam" | "event" | "deadline"

type UpcomingEvent = {
	id: number
	title: string
	event_date: string
	end_date: string | null
	category: EventCategory
}

const EVENT_CATEGORY_LABEL: Record<EventCategory, string> = {
	holiday: "Holiday",
	exam: "Exam",
	event: "Event",
	deadline: "Deadline",
}

// UI audit H5: "Holiday" was text-rose-300 in both themes (1.53:1 in light).
// Light-mode text is -700 (-800 for amber, the lightest hue) on the -500/15 tints.
const EVENT_CATEGORY_STYLE: Record<EventCategory, string> = {
	holiday: "bg-rose-500/15 text-rose-700 dark:text-rose-300",
	exam: "bg-amber-500/15 text-amber-800 dark:text-amber-300", // amber-700 measured 4.48:1 on this tint
	event: "bg-indigo-500/15 text-indigo-700 dark:text-indigo-300",
	deadline: "bg-pink-500/15 text-pink-700 dark:text-pink-300",
}

function eventDay(iso: string): string {
	const d = new Date(`${iso}T00:00:00`)
	if (Number.isNaN(d.getTime())) return iso
	return d.toLocaleDateString(undefined, { day: "numeric", month: "short" })
}

// Shown to every role on the Overview. The backend returns only the entries
// meant for the caller; ?upcoming=true hides anything already in the past.
function UpcomingEvents() {
	const feed = useApiResource<UpcomingEvent[]>("/calendar?upcoming=true", {
		fallbackMessage: "We couldn't load the upcoming events.",
		friendlyErrors: true,
	})
	if (feed.error)
		return (
			<div className="mt-8">
				<ErrorState
					message={feed.error}
					requestId={feed.requestId}
					onRetry={isRetryableStatus(feed.status) ? feed.reload : undefined}
				/>
			</div>
		)
	const items = feed.data ?? []
	if (items.length === 0) return null

	const top = items.slice(0, 6)

	return (
		<div className="mt-8">
			<h2 className="text-lg font-semibold">🗓️ Upcoming events</h2>
			<div className="mt-3 space-y-2">
				{top.map((ev) => (
					<div
						key={ev.id}
						className="flex items-center justify-between gap-3 rounded-xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-4 py-3"
					>
						<div className="flex items-center gap-3">
							<span className="text-sm font-medium text-slate-700 dark:text-slate-200">
								{eventDay(ev.event_date)}
							</span>
							<span className="text-sm">{ev.title}</span>
						</div>
						<span
							className={`rounded-full px-2 py-0.5 text-xs ${EVENT_CATEGORY_STYLE[ev.category]}`}
						>
							{EVENT_CATEGORY_LABEL[ev.category]}
						</span>
					</div>
				))}
			</div>
		</div>
	)
}
