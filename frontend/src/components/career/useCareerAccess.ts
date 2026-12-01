"use client"

// CA-08: one probe (/career/access) tells whether Career Intelligence is on for
// this institute (404 = off) and what the caller may open. No request at all
// while the build flag is off. The server re-checks every permission.

import { useEffect, useState } from "react"
import { api, ApiError } from "@/lib/api"
import type { NavItem, Role } from "@/lib/auth"
import { API, CAREER_PATH, KNOWLEDGE_PATH, careerIntelligenceEnabled, isAccess, type Access } from "./careerCore"

export const CAREER_BUILD_ENABLED = careerIntelligenceEnabled()

export type AccessState =
	| { state: "off" }
	| { state: "loading" }
	| { state: "disabled" }
	| { state: "error"; message: string; requestId?: string }
	| { state: "ready"; access: Access }

export function useCareerAccess(role: Role | undefined, reloadKey = 0): AccessState {
	const ask = CAREER_BUILD_ENABLED && role !== undefined
	const [result, setResult] = useState<AccessState>({ state: "loading" })
	useEffect(() => {
		if (!ask) return
		let live = true
		api
			.get<Access>(`${API}/access`)
			.then((access) => {
				if (live) setResult(isAccess(access) ? { state: "ready", access } : { state: "error", message: "Unexpected response from the server." })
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
	if (!CAREER_BUILD_ENABLED) return { state: "off" }
	if (role === undefined) return { state: "loading" }
	return result
}

/** Sidebar entries only when the server has the feature on for the caller. */
export function useCareerNavItems(role: Role | undefined): NavItem[] {
	const s = useCareerAccess(role)
	if (s.state !== "ready") return []
	const items: NavItem[] = []
	if (s.access.student_tools) items.push({ label: "Career Intelligence", href: CAREER_PATH, icon: "\u{1F9ED}" })
	if (s.access.knowledge_management) items.push({ label: "Career Knowledge Base", href: KNOWLEDGE_PATH, icon: "\u{1F4DA}" })
	return items
}
