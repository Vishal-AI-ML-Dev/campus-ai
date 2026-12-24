"use client"

// CA-10 audit history (administrators): search, filter, page and export the
// institute's audit trail. The server scopes everything to this institute and
// records each export in the trail itself.

import { useState } from "react"
import { Card, Field, Notice, Table, inputClass, primaryBtn, secondaryBtn, td, useAction } from "@/components/institute-admin/ui"
import { usePaged, Pager } from "@/components/classroom/shared"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { PAGE_SIZE, auditExportPath, auditPath, type AuditFilters } from "./oversightCore"
import type { AuditEntry } from "./oversightApi"
import { downloadFile } from "./ReportsPanel"

function toIso(local: string): string | null {
	if (!local) return null
	const d = new Date(local)
	return Number.isNaN(d.getTime()) ? null : d.toISOString()
}

export default function AuditPanel() {
	const [q, setQ] = useState("")
	const [prefix, setPrefix] = useState("")
	const [since, setSince] = useState("")
	const [until, setUntil] = useState("")
	const filters: AuditFilters = { q: q.trim() || null, action_prefix: prefix.trim() || null, since: toIso(since), until: toIso(until) }
	const paged = usePaged<AuditEntry>(auditPath(filters), PAGE_SIZE)
	const action = useAction()

	return (
		<div className="space-y-6">
			<Card title="Audit history">
				<div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
					<Field label="Search" hint="Summary, actor e-mail or action">
						<input className={inputClass} value={q} maxLength={100} onChange={(e) => setQ(e.target.value)} />
					</Field>
					<Field label="Action starts with" hint="e.g. leave. or user.">
						<input className={inputClass} value={prefix} maxLength={60} onChange={(e) => setPrefix(e.target.value)} />
					</Field>
					<Field label="From">
						<input type="datetime-local" className={inputClass} value={since} onChange={(e) => setSince(e.target.value)} />
					</Field>
					<Field label="Until">
						<input type="datetime-local" className={inputClass} value={until} onChange={(e) => setUntil(e.target.value)} />
					</Field>
				</div>
				<div className="mt-4 flex flex-wrap gap-2">
					<button
						type="button"
						className={primaryBtn}
						disabled={action.busy !== null}
						onClick={() => action.run("x", () => downloadFile(auditExportPath(filters, "xlsx"), `audit_history_${new Date().toISOString().slice(0, 10)}.xlsx`), "Audit history downloaded.")}
					>
						Export XLSX
					</button>
					<button
						type="button"
						className={secondaryBtn}
						disabled={action.busy !== null}
						onClick={() => action.run("c", () => downloadFile(auditExportPath(filters, "csv"), `audit_history_${new Date().toISOString().slice(0, 10)}.csv`), "Audit history downloaded.")}
					>
						Export CSV
					</button>
				</div>
				{action.error ? <Notice kind="error">{action.error}</Notice> : null}
				{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			</Card>
			{paged.error ? (
				<ErrorState message={paged.error} onRetry={paged.reload} />
			) : paged.loading && paged.rows.length === 0 ? (
				<LoadingState />
			) : paged.total === 0 ? (
				<EmptyState title="No audit entries" description="Nothing matches these filters." />
			) : (
				<Card title={`${paged.total} entr${paged.total === 1 ? "y" : "ies"}`}>
					<Table head={["Time", "Actor", "Action", "Target", "Summary"]}>
						{paged.rows.map((e) => (
							<tr key={e.id} className="border-t border-slate-100 dark:border-white/5">
								<td className={td}>{new Date(e.created_at).toLocaleString()}</td>
								<td className={td}>{e.actor_email ?? "—"}</td>
								<td className={td}>{e.action}</td>
								<td className={td}>{e.target_type ? `${e.target_type} ${e.target_id ?? ""}` : "—"}</td>
								<td className="px-3 py-2 align-top">{e.summary}</td>
							</tr>
						))}
					</Table>
					<Pager paged={paged} limit={PAGE_SIZE} />
				</Card>
			)}
		</div>
	)
}
