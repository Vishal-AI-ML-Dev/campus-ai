"use client"

// AI consent for the AI mentor, resume builder, ATS check and proof scoring.
// Shown open while consent is missing and collapsed afterwards, so the choice can
// always be reviewed or withdrawn. The server enforces it; this only asks.

import { useApiResource } from "@/lib/useApiResource"
import { ConsentForm } from "@/components/career/PrivacyPanel"
import type { ConsentState } from "@/components/career/careerApi"
import { consentStatus } from "./aiConsentCore"

type Props = {
	/** What stays off without consent, e.g. "The AI mentor". */
	feature: string
	/** The feature only works on the person's own profile (resume builder). */
	needsProfile?: boolean
}

export default function AiConsentCard({ feature, needsProfile = false }: Props) {
	const res = useApiResource<ConsentState & { required: boolean }>("/ai-consent")
	// Nothing to ask when it is not required. If this request fails, the server
	// still refuses AI calls without consent and the page shows that message.
	if (!res.data || !res.data.required) return null
	const status = consentStatus(res.data, needsProfile)
	return (
		<details
			key={status.missing ? "ask" : "given"}
			open={status.missing}
			className="mb-4 rounded-2xl border border-slate-200 bg-white p-4 dark:border-white/10 dark:bg-slate-900"
		>
			<summary className="cursor-pointer text-sm font-semibold">{status.title}</summary>
			<div className="mt-3 space-y-3">
				{status.missing ? (
					<p className="text-sm text-slate-600 dark:text-slate-300">
						{feature} {needsProfile && res.data.ai_processing ? "needs your permission to share your profile with the AI." : "is off until you allow it."}
					</p>
				) : null}
				<ConsentForm state={res.data} endpoint="/ai-consent" onSaved={res.reload} />
			</div>
		</details>
	)
}
