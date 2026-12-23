// Turning a failed API call into text a user can act on (UI audit H1).
//
// Kept free of "@/..." imports so the unit tests can load it directly with
// `node --test`. An ApiError is recognised by its numeric `status`.
//
// - Server failures (5xx), timeouts (408) and rate limits (429) get a
//   plain-language message: the backend's own text there ("Internal Server
//   Error", "Request failed (502)") means nothing to a student.
// - A failure without a status (network down, CORS, aborted) gets a
//   connection hint.
// - Other 4xx keep the backend's message: it is written for users ("Not
//   enough permissions", a validation problem) and retrying will not help.

export type DescribedApiError = {
	/** Text to show the user. */
	message: string
	/** Whether a "Try again" button can plausibly succeed. */
	retryable: boolean
	/** HTTP status, when the server answered. */
	status?: number
	/** Backend request id (quote it in a bug report). */
	requestId?: string
}

type ErrorLike = { status?: unknown; message?: unknown; requestId?: unknown }

function statusOf(err: unknown): number | undefined {
	if (!err || typeof err !== "object") return undefined
	const { status } = err as ErrorLike
	return typeof status === "number" ? status : undefined
}

/** True for statuses where the same request may succeed on a later attempt. */
export function isRetryableStatus(status: number | undefined): boolean {
	return status === undefined || status >= 500 || status === 408 || status === 429
}

const GENERIC_SERVER_TEXT =
	/^(internal server error|bad gateway|service unavailable|gateway time-?out|request failed \(\d+\))\.?$/i
// Hints meant for whoever runs the servers, e.g. "(is the AI worker running?)".
const OPERATOR_HINTS = /\s*\((?:is|are) [^()]*running\?\)|\s*make sure (?:it is|they are) running[^.]*\.?/gi

/**
 * The text of a 5xx response that is fit to show a user: operator hints are
 * removed and contentless text ("Internal Server Error") is replaced. Sentences
 * written for users ("Could not store the file. Please try again.") are kept.
 */
export function publicServerMessage(status: number, message: string): string {
	if (status < 500) return message
	const text = message.replace(OPERATOR_HINTS, "").trim()
	return !text || GENERIC_SERVER_TEXT.test(text)
		? "Something went wrong on our side. Please try again in a moment."
		: text
}

/**
 * Describe a failed request for the UI.
 *
 * `fallback` names what failed, as a full sentence ("We couldn't load your
 * skills."); a short hint on what to do next is appended for transient errors.
 */
export function describeApiError(err: unknown, fallback: string): DescribedApiError {
	const status = statusOf(err)
	const e = (err && typeof err === "object" ? err : {}) as ErrorLike
	const requestId = typeof e.requestId === "string" && e.requestId ? e.requestId : undefined

	if (status === undefined) {
		return { message: `${fallback} Check your connection and try again.`, retryable: true }
	}
	if (isRetryableStatus(status)) {
		return { message: `${fallback} Please try again in a moment.`, retryable: true, status, requestId }
	}
	const backend = typeof e.message === "string" ? e.message.trim() : ""
	return { message: backend || fallback, retryable: false, status, requestId }
}

/**
 * Developer diagnostics for a failed request: status, request id and the
 * backend's own message, never request bodies or user input. Silent in
 * production builds, where the request id shown in the UI links the report to
 * the backend logs.
 */
export function logApiError(context: string, err: unknown): void {
	if (process.env.NODE_ENV === "production") return
	const e = (err && typeof err === "object" ? err : {}) as ErrorLike
	console.warn(`[api] ${context} failed`, {
		status: statusOf(err) ?? "network",
		requestId: typeof e.requestId === "string" ? e.requestId : undefined,
		detail: typeof e.message === "string" ? e.message : String(err),
	})
}
