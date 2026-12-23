// Pure logic of the AI consent card (unit tested).

type Choice = { ai_processing: boolean; profile_context: boolean; needs_review: boolean }

export function consentStatus(state: Choice, needsProfile: boolean): { missing: boolean; title: string } {
	if (state.needs_review) return { missing: true, title: "The AI privacy notice changed: please review it" }
	if (!state.ai_processing) return { missing: true, title: "Your permission is needed to use AI here" }
	if (needsProfile && !state.profile_context) {
		return { missing: true, title: "Your permission is needed to use your profile with the AI" }
	}
	return { missing: false, title: "AI privacy: on. Review or withdraw" }
}
