"use client"

// CA-07: one probe (/recruitment/access) tells whether the feature is on for this
// institute (404 = off) and what the caller may open. No request at all while the
// build flag is off. The server re-checks every permission on every route.

import { useEffect, useState } from "react"
import { api, ApiError } from "@/lib/api"
import type { NavItem, Role } from "@/lib/auth"
import { API, RECRUITMENT_PATH, isAccess, placementRecruitmentEnabled, tabsFor, type Access } from "./recruitmentCore"

export const RECRUITMENT_BUILD_ENABLED = placementRecruitmentEnabled()

export const RECRUITMENT_NAV_ITEM: NavItem = { label: "Placements & Recruitment", href: RECRUITMENT_PATH, icon: "\u{1F4BC}" }

export type AccessState =
	| { state: "off" }
	| { state: "loading" }
	| { state: "disabled" }
	| { state: "error"; message: string; requestId?: string }
	| { state: "ready"; access: Access }

export function useRecruitmentAccess(role: Role | undefined, reloadKey = 0): AccessState {
	const ask = RECRUITMENT_BUILD_ENABLED && role !== undefined
	const [result, setResult] = useState<AccessState>({ state: "loading" })
	useEffect(() => {
		if (!ask) return
		let live = true
		api
			.get<Access>(`${API}/access`)
			.then((access) => {
				if (!live) return
				setResult(isAccess(access) ? { state: "ready", access } : { state: "error", message: "Unexpected response from the server." })
			})
			.catch((e) => {
				if (!live) return
				if (e instanceof ApiError && e.status === 404) setResult({ state: "disabled" })
				else setResult({ state: "error", message: e instanceof ApiError ? e.message : "Could not reach the server.", requestId: e instanceof ApiError ? e.requestId : undefined })
			})
		return () => {
			live = false
		}
	}, [ask, reloadKey])
	if (!RECRUITMENT_BUILD_ENABLED) return { state: "off" }
	if (role === undefined) return { state: "loading" }
	return result
}

/** Sidebar entry only when the server has the feature on and the role has a tab. */
export function useRecruitmentNavItem(role: Role | undefined): NavItem | null {
	const s = useRecruitmentAccess(role)
	return s.state === "ready" && tabsFor(s.access).length > 0 ? RECRUITMENT_NAV_ITEM : null
}
