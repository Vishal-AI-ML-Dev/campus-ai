// CA-08 Career Intelligence - response types of the /career API
// (backend app/routers/career_intelligence.py and app/services/career_*.py).

export type ConsentNotice = {
	version: string
	summary: string
	data_used: string[]
	external_processing: string
	stored: string[]
	staff_access: string
	without_consent: string
	withdraw: string
}

export type ConsentState = {
	notice: ConsentNotice
	ai_processing: boolean
	profile_context: boolean
	recorded_notice_version: string | null
	needs_review: boolean
	granted_at: string | null
	revoked_at: string | null
}

export type Citation = {
	ref: string
	document_id: number
	title: string
	category: string
	page: number | null
	section: string | null
	chunk_index: number
	score: number
	snippet: string
	document_removed?: boolean
	document_updated?: boolean
	processing_version?: number | null
}

export type MentorAnswer = {
	conversation_id: number
	message_id: number
	answer: string
	grounding: string
	citations: Citation[]
	notes: string[]
	quality_flags: string[]
	used_profile_context: boolean
	provider: string | null
}

export type ConversationSummary = { id: number; title: string; created_at: string; updated_at: string }

export type ConversationMessage = {
	id: number
	role: "user" | "assistant"
	content: string
	created_at: string
	grounding: string | null
	citations: Citation[]
	notes: string[]
	used_profile_context: boolean | null
}

export type ConversationDetail = ConversationSummary & { messages: ConversationMessage[] }

export type Evidence = { kind: string; ref: string; label: string; level: string; points: number; note: string | null }

export type ProofSkill = {
	skill: string
	category: string
	score: number
	strength: string
	confidence: string
	evidence: Evidence[]
	suggestions: string[]
}

export type ProofResult = {
	method_version: string
	skills: ProofSkill[]
	summary: { assessed: number; strong: number; moderate: number; weak: number }
	unverified_claims: string[]
	methodology: {
		version: string
		summary: string
		points: { evidence: string; level: string; points: number }[]
		score: string
		confidence: string
		limits: string[]
	}
	last_saved_at?: string | null
	changed_since_last_saved?: boolean
	saved?: boolean
}

export type ProofHistoryRow = {
	id: number
	created_at: string
	method_version: string
	summary: ProofResult["summary"]
	skills: { skill: string; score: number; strength: string; confidence: string }[]
}

export type Goal = { key: string; title: string; summary: string; core_skills: string[]; supporting_skills: string[]; source: string }
export type GoalCatalogue = { goals: Goal[]; custom_allowed: boolean; source_label: string }

export type GapSkill = { skill: string; state: string; strength: string; score: number; note: string | null }
export type SkillGap = {
	method_version: string
	goal: { key: string | null; title: string; source: string }
	core: GapSkill[]
	supporting: GapSkill[]
	summary: { core_total: number; core_evidenced: number; core_claimed_only: number; core_not_recorded: number }
	explanation: string
}

export type Indicator = { key: string; label: string; status: string; detail: string; evidence: string[]; next_step: string | null }
export type Readiness = {
	method_version: string
	goal: { key: string | null; title: string; source: string }
	indicators: Indicator[]
	summary: string
	strengths: string[]
	gaps: string[]
	limitations: string[]
}

export type RoadmapTask = {
	key: string
	title: string
	detail: string
	kind: string
	skill: string | null
	estimate_weeks: number | null
	done: boolean
	done_at: string | null
	source: string
}

export type Roadmap = {
	id: number
	goal_key: string | null
	goal_title: string
	status: "active" | "archived"
	method_version: string
	plan: {
		milestones: { key: string; title: string; tasks: RoadmapTask[] }[]
		estimate_weeks: number
		estimate_note: string
		resources_note: string
	}
	progress: { total: number; done: number; percent: number }
	version: number
	created_at: string
	updated_at: string
}

export type ResumeItem = {
	id: string
	fields: Record<string, string>
	source: "profile_verified" | "profile_unverified" | "student" | "ai_suggestion"
	confirmed: boolean
	record_ref: string | null
}

export type ResumeSection = { key: string; title: string; visible: boolean; items: ResumeItem[] }

export type ResumeSummary = {
	id: number
	title: string
	target_role: string | null
	template: "classic" | "modern" | "compact"
	version: number
	created_at: string
	updated_at: string
	unconfirmed_ai_items: number
}

export type ResumeDraft = ResumeSummary & { sections: ResumeSection[] }

export type AssistResult = {
	suggestion: string
	new_claims: { kind: string; text: string }[]
	requires_confirmation: boolean
	label: string
	field: string
}

export type AtsDimension = { key: string; weight: number; score: number; detail: string; checks?: Record<string, boolean> }
export type AtsResult = {
	method_version: string
	score: number
	score_label: string
	dimensions: AtsDimension[]
	matched_skills: string[]
	missing_required_skills: string[]
	missing_preferred_skills: string[]
	keywords: { found: string[]; missing: string[] }
	project_relevance: string[]
	recommendations: string[]
	methodology: { version: string; summary: string; dimensions: { key: string; weight: number; how: string }[]; limits: string[] }
}

export type AtsAnalysis = {
	id: number
	job_title: string
	score: number
	method_version: string
	resume_draft_id: number | null
	drive_id: number | null
	created_at: string
	result?: AtsResult
	ai_advice?: { label: string; suggestions: string[]; unavailable?: boolean } | null
	job_description?: string
}

export type DriveOption = { id: number; company_name: string; role_title: string }

export type KnowledgeDoc = {
	id: number
	title: string
	category: string
	description: string | null
	filename: string
	file_type: string
	size_bytes: number
	status: "uploaded" | "processing" | "indexed" | "failed"
	error_message: string | null
	page_count: number | null
	char_count: number | null
	chunk_count: number
	processing_version: number
	embed_model: string | null
	attempts: number
	original_stored: boolean
	created_at: string
	updated_at: string
	indexed_at: string | null
	can_retry: boolean
	preview?: { chunk_index: number; page: number | null; section: string | null; text: string }[]
}

export type KnowledgeStatus = {
	documents: Record<string, number>
	vector_store: { ready: boolean; error?: string; embed_model?: string; dim?: number; collection?: string; points?: number; mode?: string }
	settings: { chunk_size: number; chunk_overlap: number; top_k: number; min_score: number; max_upload_mb: number; allowed_types: string[]; categories: string[] }
}

export type UsageRow = {
	feature: string
	step: string
	outcome: string
	calls: number
	avg_latency_ms: number
	input_tokens: number
	output_tokens: number
	cost: number | null
	currency: string | null
}
export type Usage = { days: number; governance_enabled: boolean; note: string | null; rows: UsageRow[] }
