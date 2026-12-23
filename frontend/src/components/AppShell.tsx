/**
 * Campus AI - authenticated app shell (sidebar + topbar layout).
 *
 * Place this file at: src/components/AppShell.tsx
 *
 * Renders a role-aware sidebar (links from NAV_BY_ROLE), a topbar with the
 * signed-in user + logout, and the page content. Must be used inside
 * <AuthProvider> (it reads the user from useCurrentUser).
 *
 * Phase 9 closure (L8): from 768 px (`md`) the sidebar is the same static
 * column as before. Below 768 px it is an off-canvas drawer, hidden (and not
 * focusable) until the header menu button opens it; Escape, the backdrop,
 * the close button or a navigation closes it and focus returns to the menu
 * button. While open, focus stays inside it and the page behind is inert.
 */

"use client"

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react"
import Link from "next/link"
import { usePathname, useRouter } from "next/navigation"
import { api, clearToken } from "@/lib/api"
import { useCurrentUser, NAV_BY_ROLE, type NavItem } from "@/lib/auth"
import { canAccessRoute } from "@/lib/routeAccess"
import ThemeToggle from "@/components/ThemeToggle"
import NotificationBell from "@/components/notifications/NotificationBell"
import { useMockInterviewNavItem } from "@/components/mock-interview/mockInterviewFlags"
import { useInterviewOpsNavItem } from "@/components/interview-operations/opsApi"
import { useCompanyProfilesNavItem } from "@/components/interview-company-profiles/companyProfilesApi"
import { usePlacementHubNavItem } from "@/components/placement-hub/placementApi"
import { useRecruitmentNavItem } from "@/components/placement-recruitment/useRecruitmentAccess"
import { LoadFailure, Skeleton } from "@/components/ui/states"
import { FACE_ENABLED } from "@/components/face/FaceUnavailableNotice"
import { ACCOUNT_PASSWORD_PATH, passwordManagementEnabled } from "@/components/account/passwordPolicy"
import { INSTITUTE_ADMIN_PATH, instituteAdminEnabled } from "@/components/institute-admin/instituteAdminCore"
import { CLASSROOM_PATH, classroomEnabled } from "@/components/classroom/classroomCore"
import { STUDENT_PATH, studentExperienceEnabled } from "@/components/student/studentCore"
import { useCareerNavItems } from "@/components/career/useCareerAccess"
import { useOversightNav } from "@/components/oversight/useOversightAccess"
import { filterLegacyNav } from "@/components/oversight/oversightCore"

// CA-03 build flag (NEXT_PUBLIC_PASSWORD_MANAGEMENT_ENABLED, default off).
const PASSWORD_MANAGEMENT_UI = passwordManagementEnabled()
// CA-04 build flag (NEXT_PUBLIC_INSTITUTE_ADMIN_ENABLED, default off).
const INSTITUTE_ADMIN_UI = instituteAdminEnabled()
// CA-05 build flag (NEXT_PUBLIC_TEACHING_CLASSROOM_ENABLED, default off).
const CLASSROOM_UI = classroomEnabled()
// CA-06 build flag (NEXT_PUBLIC_STUDENT_EXPERIENCE_ENABLED, default off).
const STUDENT_HUB_UI = studentExperienceEnabled()

const FACE_NAV_HREFS = new Set(["/dashboard/face-enroll", "/dashboard/face-attendance"])

/** Display names for roles ("tpo" is an acronym, so CSS capitalize gives "Tpo"). */
const ROLE_LABEL: Record<string, string> = {
	student: "Student",
	teacher: "Teacher",
	tpo: "TPO",
	admin: "Admin",
	recruiter: "Recruiter",
}

/**
 * The signed-in user's full navigation (static role items + the flag-gated
 * feature items that the server has confirmed), as rendered in the sidebar.
 * Shared so the Overview quick-links never drift from the sidebar and the
 * feature status requests are made once (here), not per consumer.
 */
const DashboardNavContext = createContext<NavItem[]>([])

export function useDashboardNav(): NavItem[] {
	return useContext(DashboardNavContext)
}

/** True when `pathname` is `href` or a sub-route of it (segment boundary, so
 * /dashboard/face never lights up for /dashboard/face-enroll). */
export function isNavItemActive(href: string, pathname: string): boolean {
	if (href === "/dashboard") return pathname === "/dashboard"
	return pathname === href || pathname.startsWith(`${href}/`)
}

/** Shell-shaped placeholder while the session loads (instead of a blank page). */
function ShellSkeleton() {
	return (
		<div
			className="flex min-h-screen bg-slate-50 dark:bg-slate-950"
			role="status"
			aria-label="Loading your dashboard"
		>
			<div className="hidden w-60 shrink-0 flex-col gap-3 border-r border-slate-200 bg-white p-5 dark:border-white/10 dark:bg-slate-900 md:flex">
				<Skeleton className="h-8 w-32" />
				{[...Array(8).keys()].map((i) => (
					<Skeleton key={i} className="h-6 w-full" />
				))}
			</div>
			<div className="flex min-w-0 flex-1 flex-col">
				<div className="border-b border-slate-200 px-4 py-4 dark:border-white/10 md:px-8">
					<Skeleton className="h-6 w-48" />
				</div>
				<div className="space-y-4 px-4 py-6 md:px-8 md:py-8">
					<Skeleton className="h-8 w-64" />
					<Skeleton className="h-4 w-96 max-w-full" />
					<div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
						{[...Array(3).keys()].map((i) => (
							<Skeleton key={i} className="h-28 w-full" />
						))}
					</div>
				</div>
			</div>
		</div>
	)
}

/** Shown instead of a page that is not for the signed-in role (H6). */
function NotForYourRole({ roleLabel }: { roleLabel: string }) {
	return (
		<div>
			<h1 className="text-2xl font-bold">This page isn&apos;t available for your role</h1>
			<p className="mt-2 text-sm text-slate-600 dark:text-slate-300">
				You are signed in as {roleLabel}. Use the menu to open the pages for your role. If you think you should have
				access, ask your institute admin.
			</p>
			<Link
				href="/dashboard"
				className="mt-4 inline-block rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium transition hover:bg-slate-100 dark:border-white/15 dark:hover:bg-white/10"
			>
				Go to your dashboard
			</Link>
		</div>
	)
}

export default function AppShell({ children }: { children: React.ReactNode }) {
	const router = useRouter()
	const pathname = usePathname()
	const { user, loading, failure, retry } = useCurrentUser()
	// AI Mock Interview nav entry: null (and no request) unless its build flag is on.
	const mockInterviewNavItem = useMockInterviewNavItem(user?.role)
	// Phase 7.8: Interview Ops for admins/TPOs; null (no request) unless its build flag is on.
	const interviewOpsNavItem = useInterviewOpsNavItem(user?.role)
	// Phase 8.4: Company Profiles for admins/TPOs; only when the server has them on.
	const companyProfilesNavItem = useCompanyProfilesNavItem(user?.role)
	// Phase 9.2: Placement Hub; null (no request) unless its build flag is on.
	const placementHubNavItem = usePlacementHubNavItem(user?.role)
	// CA-07: Placements & Recruitment; null (no request) unless its build flag is on.
	const recruitmentNavItem = useRecruitmentNavItem(user?.role)
	// CA-08: Career Intelligence (students) / Knowledge Base (admin, TPO); no request unless its build flag is on.
	const careerNavItems = useCareerNavItems(user?.role)
	// CA-10: Oversight & Reports (admins, HODs, principals) + legacy-nav cleanup;
	// no request unless its build flag is on.
	const oversightNav = useOversightNav(user?.role)

	// L8: mobile navigation drawer (only reachable below the `md` breakpoint).
	const [navOpen, setNavOpen] = useState(false)
	const menuButtonRef = useRef<HTMLButtonElement>(null)
	const drawerRef = useRef<HTMLElement>(null)
	const closeButtonRef = useRef<HTMLButtonElement>(null)
	// Focus is restored AFTER the close commits: until then the page behind the
	// drawer is still `inert`, and focusing the menu button would be ignored.
	const restoreFocusRef = useRef(false)
	const closeNav = useCallback((restoreFocus: boolean) => {
		restoreFocusRef.current = restoreFocus
		setNavOpen(false)
	}, [])
	useEffect(() => {
		if (!navOpen && restoreFocusRef.current) {
			restoreFocusRef.current = false
			menuButtonRef.current?.focus()
		}
	}, [navOpen])

	// Navigating (pathname change) closes the drawer.
	const [navPath, setNavPath] = useState(pathname)
	if (navPath !== pathname) {
		setNavPath(pathname)
		setNavOpen(false)
	}

	useEffect(() => {
		if (!navOpen) return
		closeButtonRef.current?.focus()
		const desktop = window.matchMedia("(min-width: 768px)")
		const onResize = () => {
			if (desktop.matches) setNavOpen(false)
		}
		const onKey = (event: KeyboardEvent) => {
			if (event.key === "Escape") {
				event.preventDefault()
				closeNav(true)
				return
			}
			if (event.key !== "Tab" || !drawerRef.current) return
			const items = drawerRef.current.querySelectorAll<HTMLElement>("a[href], button:not([disabled])")
			if (items.length === 0) return
			const first = items[0]
			const last = items[items.length - 1]
			if (event.shiftKey && document.activeElement === first) {
				event.preventDefault()
				last.focus()
			} else if (!event.shiftKey && document.activeElement === last) {
				event.preventDefault()
				first.focus()
			}
		}
		desktop.addEventListener("change", onResize)
		document.addEventListener("keydown", onKey)
		return () => {
			desktop.removeEventListener("change", onResize)
			document.removeEventListener("keydown", onKey)
		}
	}, [navOpen, closeNav])

	// The session could not be checked (server down / offline): offer a retry
	// instead of signing the user out.
	if (failure && !user) {
		return (
			<main className="mx-auto w-full max-w-lg px-6 py-24">
				<h1 className="mb-4 text-2xl font-bold">Campus AI is not reachable right now</h1>
				<LoadFailure failure={failure} onRetry={retry} />
			</main>
		)
	}

	// While the provider is loading (or redirecting), show the shell's outline.
	if (loading || !user) return <ShellSkeleton />

	// Face pages only show an "unavailable" notice while the face build flag is
	// off, so they are not advertised in the navigation (direct URLs still work).
	// CA-10 (owner decision Q2): with CA-10 on for the institute, a legacy page
	// whose replacement the server has confirmed for this user is hidden from the
	// sidebar (still reachable by URL; nothing is deleted).
	const baseNav = filterLegacyNav(
		(NAV_BY_ROLE[user.role] ?? []).filter((item) => FACE_ENABLED || !FACE_NAV_HREFS.has(item.href)),
		{ cleanup: oversightNav.cleanup, placementHub: placementHubNavItem !== null },
	)
	// CA-03: "Change password" for every role, only in builds with the flag on.
	// While a forced change is pending it is the ONLY entry (the backend refuses
	// every other API with 403 until the password is changed).
	const passwordNavItem: NavItem | null = PASSWORD_MANAGEMENT_UI
		? { label: "Change password", href: ACCOUNT_PASSWORD_PATH, icon: "\u{1F511}" }
		: null
	// CA-04: Institute Control Center for admins, only in builds with the flag on.
	const instituteAdminNavItem: NavItem | null =
		INSTITUTE_ADMIN_UI && user.role === "admin"
			? { label: "Institute Control Center", href: INSTITUTE_ADMIN_PATH, icon: "\u{1F3DB}️" }
			: null
	// CA-05: teacher workspace for teachers (and admins), only with the flag on.
	const classroomNavItem: NavItem | null =
		CLASSROOM_UI && (user.role === "teacher" || user.role === "admin")
			? { label: "Classroom", href: CLASSROOM_PATH, icon: "\u{1F4DA}" }
			: null
	// CA-06: the student hub for students, only with the flag on.
	const studentHubNavItem: NavItem | null =
		STUDENT_HUB_UI && user.role === "student"
			? { label: "My Student Hub", href: STUDENT_PATH, icon: "\u{1F393}" }
			: null
	const nav = (
		passwordNavItem && user.must_change_password
			? [passwordNavItem]
			: [...baseNav, studentHubNavItem, classroomNavItem, instituteAdminNavItem, placementHubNavItem, recruitmentNavItem, oversightNav.item, ...careerNavItems, mockInterviewNavItem, interviewOpsNavItem, companyProfilesNavItem, passwordNavItem]
	).filter((item): item is NonNullable<typeof item> => item !== null)

	const isActive = (href: string) => isNavItemActive(href, pathname)

	async function handleLogout() {
		// Revoke the refresh-token family + clear the cookies on the backend, then
		// purge any legacy localStorage token and bounce to login.
		try {
			await api.logout()
		} catch {
			// Ignore network/expiry errors; we log out locally regardless.
		}
		clearToken()
		router.replace("/login")
	}

	return (
		<div className="flex min-h-screen bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100">
			{/* Mobile backdrop (below md only, while the drawer is open) */}
			{navOpen && (
				<div
					aria-hidden="true"
					data-testid="nav-backdrop"
					onClick={() => closeNav(true)}
					className="fixed inset-0 z-30 bg-slate-900/50 md:hidden"
				/>
			)}

			{/* Sidebar: static column from md; off-canvas drawer below md */}
			<aside
				id="app-sidebar"
				ref={drawerRef}
				aria-label="Main navigation"
				className={`${
					navOpen ? "fixed inset-y-0 left-0 z-40 flex shadow-xl" : "hidden"
				} w-60 shrink-0 flex-col overflow-y-auto border-r border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 md:sticky md:top-0 md:z-auto md:flex md:h-screen md:shadow-none`}
			>
				<div className="flex items-center gap-2 px-5 py-5 font-semibold">
					<span className="grid h-8 w-8 place-items-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-500 text-sm font-bold">
						C
					</span>
					<span>Campus AI</span>
					<button
						ref={closeButtonRef}
						type="button"
						onClick={() => closeNav(true)}
						aria-label="Close navigation"
						className="ml-auto rounded-lg px-2 py-1 text-lg leading-none text-slate-600 dark:text-slate-400 transition hover:bg-slate-100 dark:hover:bg-white/10 md:hidden"
					>
						<span aria-hidden="true">×</span>
					</button>
				</div>

				<nav className="flex-1 space-y-1 px-3 py-2">
					{nav.map((item) => (
						<Link
							key={item.href}
							href={item.href}
							onClick={() => setNavOpen(false)}
							aria-current={isActive(item.href) ? "page" : undefined}
							className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition ${
								isActive(item.href)
									? "bg-indigo-50 dark:bg-indigo-500/15 text-indigo-700 dark:text-indigo-200"
								: "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-white/10 hover:text-slate-900 dark:hover:text-white"
							}`}
						>
							<span className="text-base">{item.icon}</span>
							{item.label}
						</Link>
					))}
				</nav>

				<div className="border-t border-slate-200 dark:border-white/10 p-3">
					<div className="truncate px-2 text-sm font-medium">{user.full_name}</div>
					<div className="truncate px-2 text-xs text-slate-500 dark:text-slate-400">{user.email}</div>
					<button
						onClick={handleLogout}
						className="mt-3 w-full rounded-lg border border-slate-300 dark:border-white/15 px-3 py-2 text-sm transition hover:bg-slate-100 dark:hover:bg-white/10"
					>
						Logout
					</button>
				</div>
			</aside>

			{/* Main column (inert behind the open mobile drawer) */}
			<div className="flex min-w-0 flex-1 flex-col" inert={navOpen}>
				<header className="flex items-center justify-between gap-2 border-b border-slate-200 dark:border-white/10 px-4 py-4 md:px-8">
					<div className="flex min-w-0 items-center gap-2">
						<button
							ref={menuButtonRef}
							type="button"
							onClick={() => setNavOpen(true)}
							aria-label="Open navigation"
							aria-expanded={navOpen}
							aria-controls="app-sidebar"
							className="shrink-0 rounded-lg border border-slate-300 dark:border-white/15 px-2.5 py-1.5 text-base leading-none transition hover:bg-slate-100 dark:hover:bg-white/10 md:hidden"
						>
							<span aria-hidden="true">☰</span>
						</button>
						{/* Not a heading: every page renders its own h1 (UI audit H4). */}
						<p className="truncate text-lg font-semibold">{ROLE_LABEL[user.role] ?? user.role} Dashboard</p>
					</div>
					<div className="flex shrink-0 items-center gap-2 sm:gap-3">
						{/* CA-03: no notification polling while a forced change is pending (it would 403). */}
						{!(passwordNavItem && user.must_change_password) && <NotificationBell />}
						<ThemeToggle />
						<span className="hidden rounded-full border border-slate-300 dark:border-white/15 bg-white dark:bg-slate-900 px-3 py-1 text-xs text-slate-600 dark:text-slate-300 sm:inline">
							{ROLE_LABEL[user.role] ?? user.role}
						</span>
					</div>
				</header>
				<main className="min-w-0 flex-1 px-4 py-6 md:px-8 md:py-8">
					<DashboardNavContext.Provider value={nav}>
						{canAccessRoute(pathname, user.role) ? children : <NotForYourRole roleLabel={ROLE_LABEL[user.role] ?? user.role} />}
					</DashboardNavContext.Provider>
				</main>
			</div>
		</div>
	)
}
