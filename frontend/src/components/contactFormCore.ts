// Contact form rules. Plain data only, so the unit tests can load it with Node.
// Limits match LeadCreate (backend/app/schemas/operations.py).

export type LeadForm = { name: string; email: string; institute: string; role: string; message: string }
export type LeadErrors = Partial<Record<keyof LeadForm, string>>

export const LEAD_LIMITS = { name: 255, email: 254, institute: 255, message: 4000 } as const

export function validateLead(form: LeadForm): LeadErrors {
	const errors: LeadErrors = {}
	if (!form.name.trim()) errors.name = "Enter your name."
	const email = form.email.trim()
	if (!email) errors.email = "Enter your email address."
	else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) errors.email = "Enter an email address like name@institute.edu."
	if (!form.message.trim()) errors.message = "Write a short message."
	return errors
}

/** A sentence a visitor can act on; never a raw server message. */
export function leadErrorMessage(status: number | null): string {
	if (status === 429) return "You've sent several messages in a short time. Please wait a minute and try again."
	if (status === 422) return "Please check your details and try again."
	if (status === null) return "We couldn't reach Campus AI. Check your connection and try again. Your message is still here."
	return "We couldn't send your message right now. Please try again in a few minutes. Your message is still here."
}
