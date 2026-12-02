"use client"

// CA-10: one probe (/oversight/access) tells whether the feature is on for this
// institute (404 = off) and what the caller may open (role "none" for students,
// TPOs, recruiters and teachers without a grant). No request at all while the
// build flag is off. AppShell calls it once and shares the result.

import { useEffect, useState } from "react"
import { api, ApiError } from "@/lib/api"
import type { NavItem, Role } from "@/lib/auth"
import { API, OVERSIGHT_PATH, isAccess, oversightEnabled, tabsFor, type Access } from "./oversightCore"

export const OVERSIGHT_BUILD_ENABLED = oversightEnabled()

export const OVERSIGHT_NAV_ITEM: NavItem = { label: "Oversight & Reports", href: OVERSIGHT_PATH, icon: "\u{1F4CB}" }

export type AccessState =
	| { state: "off" }
	| { state: "loading" }
	| { state: "disabled" }
	| { state: "error"; message: string; requestId?: string }
	| { state: "ready"; access: Access }

export function useOversightAccess(role: Role | undefined): AccessState {
	const ask = OVERSIGHT_BUILD_ENABLED && role !== undefined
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
	}, [ask])
	if (!OVERSIGHT_BUILD_ENABLED) return { state: "off" }
	if (role === undefined) return { state: "loading" }
	return result
}

/** Sidebar entry (only when the server has the feature on and grants a tab)
 * and whether the CA-10 legacy-navigation cleanup applies (feature on for the
 * institute; each replacement is still confirmed separately). */
export function useOversightNav(role: Role | undefined): { item: NavItem | null; cleanup: boolean } {
	const s = useOversightAccess(role)
	if (s.state !== "ready") return { item: null, cleanup: false }
	return { item: tabsFor(s.access).length > 0 ? OVERSIGHT_NAV_ITEM : null, cleanup: true }
}
