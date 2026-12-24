"use client"

// Route: /dashboard/career-knowledge  (CA-08 knowledge base - institute admin / TPO)
// Shown only in builds with NEXT_PUBLIC_AI_CAREER_INTELLIGENCE_ENABLED=true; the
// backend serves /career/knowledge only when CA-08 is on for the institute and
// only to the institute's admin / TPO (403 otherwise).

import { useCurrentUser } from "@/lib/auth"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { careerIntelligenceEnabled } from "@/components/career/careerCore"
import { useCareerAccess } from "@/components/career/useCareerAccess"
import KnowledgePanel from "@/components/career/KnowledgePanel"

const ENABLED = careerIntelligenceEnabled()

export default function CareerKnowledgePage() {
	const { user, loading } = useCurrentUser()
	const access = useCareerAccess(user?.role)
	if (!ENABLED) {
		return <EmptyState pageTitle title="Career Intelligence is not enabled" description="This build does not include Career Intelligence." />
	}
	if (loading || !user || access.state === "loading") return <LoadingState />
	if (access.state === "disabled" || access.state === "off") {
		return <EmptyState pageTitle title="Career Intelligence is switched off for your institute" description="It has not been enabled yet." />
	}
	if (access.state === "error")
		return (
			<div className="space-y-4">
				<h1 className="text-2xl font-bold">Career Knowledge Base</h1>
				<ErrorState message={access.message} requestId={access.requestId} />
			</div>
		)
	if (!access.access.knowledge_management) {
		return <EmptyState pageTitle title="Not available for your role" description="The career knowledge base is managed by the institute admin and the TPO." />
	}
	return (
		<div className="mx-auto max-w-6xl">
			<h1 className="text-2xl font-bold">Career Knowledge Base</h1>
			<p className="mt-1 mb-6 text-sm text-slate-500 dark:text-slate-400">
				Approved documents the AI Career Mentor may cite for your institute&apos;s students. Other institutes never see them.
			</p>
			<KnowledgePanel />
		</div>
	)
}
