/**
 * Campus AI - public Home / landing page (compact version).
 *
 * Header -> hero -> how it works (Build / Practice / Verify / Place) -> product tour ->
 * five product areas (compact, details under "What's included") -> roles ->
 * trust (responsible AI + data and access) -> FAQ -> final CTA -> footer.
 *
 * All copy and every status label comes from
 * src/components/landing/landingContent.ts (checked against the code base).
 * Status labels and the short caveats next to them are always visible; only
 * the longer item explanations are collapsible.
 * No customer logos, testimonials, statistics or placement results: none are
 * real, so none are shown.
 */

import Link from "next/link"
import type { Metadata } from "next"
import type { ReactNode } from "react"
import MarketingShell from "@/components/MarketingShell"
import ProductTour from "@/components/landing/ProductTour"
import StatusBadge from "@/components/landing/StatusBadge"
import {
	DATA_ACCESS,
	DATA_ACCESS_NOTE,
	FAQ,
	PRODUCT_AREAS,
	RESPONSIBLE_AI,
	ROLE_CARDS,
	STATUS_SHORT,
	STEPS,
	type FeatureStatus,
	type RoleCard,
} from "@/components/landing/landingContent"

export const metadata: Metadata = {
	title: "Campus AI — Your complete campus. Connected.",
	description:
		"Attendance, academics, student development, placements and AI-powered career preparation in one platform for your institute.",
	openGraph: {
		title: "Campus AI — Your complete campus. Connected.",
		description:
			"Attendance, academics, student development, placements and AI-powered career preparation in one platform for your institute.",
		type: "website",
	},
}

const STATUS_ORDER: FeatureStatus[] = ["available", "pilot", "in-testing", "planned"]

const primaryButton =
	"inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-600/20 transition hover:from-indigo-500 hover:to-violet-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 dark:focus-visible:ring-offset-slate-950"
const secondaryButton =
	"inline-flex items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-6 py-3 text-sm font-semibold text-slate-800 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 dark:border-white/15 dark:bg-white/5 dark:text-slate-100 dark:hover:bg-white/10 dark:focus-visible:ring-offset-slate-950"
const card = "rounded-2xl border border-slate-200 bg-white shadow-sm dark:border-white/10 dark:bg-slate-900/60"

function SectionHeading({
	eyebrow,
	title,
	children,
	id,
	align = "center",
}: {
	eyebrow: string
	title: string
	children?: ReactNode
	id: string
	align?: "center" | "left"
}) {
	return (
		<div className={align === "center" ? "mx-auto max-w-3xl text-center" : "max-w-3xl"}>
			<p className="text-sm font-semibold uppercase tracking-[0.14em] text-indigo-600 dark:text-indigo-400">{eyebrow}</p>
			<h2 id={id} className="mt-3 text-3xl font-semibold tracking-tight text-slate-950 text-balance dark:text-white sm:text-4xl">
				{title}
			</h2>
			{children ? (
				<p className="mt-3 text-base leading-7 text-slate-600 text-pretty dark:text-slate-400">{children}</p>
			) : null}
		</div>
	)
}

function Check() {
	return (
		<svg aria-hidden="true" viewBox="0 0 20 20" className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600 dark:text-indigo-400" fill="currentColor">
			<path
				fillRule="evenodd"
				d="M16.7 5.3a1 1 0 0 1 0 1.4l-8 8a1 1 0 0 1-1.4 0l-4-4a1 1 0 1 1 1.4-1.4L8 12.58l7.3-7.3a1 1 0 0 1 1.4 0Z"
				clipRule="evenodd"
			/>
		</svg>
	)
}

function Chevron() {
	return (
		<svg
			aria-hidden="true"
			viewBox="0 0 20 20"
			className="h-4 w-4 shrink-0 motion-safe:transition-transform group-open:rotate-180"
			fill="none"
			stroke="currentColor"
			strokeWidth="2"
			strokeLinecap="round"
			strokeLinejoin="round"
		>
			<path d="M5 8l5 5 5-5" />
		</svg>
	)
}

/** Illustrative hero preview: layout only, generic sample values, no people. */
function HeroPreview() {
	return (
		<figure className="relative mx-auto w-full max-w-xl lg:max-w-none">
			<div
				aria-hidden="true"
				className="absolute -inset-4 -z-10 rounded-[2rem] bg-gradient-to-tr from-indigo-500/20 via-violet-500/10 to-transparent blur-2xl dark:from-indigo-500/25"
			/>
			<div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl shadow-slate-900/10 dark:border-white/10 dark:bg-slate-900 dark:shadow-black/40">
				<div className="flex items-center gap-2 border-b border-slate-200 bg-slate-50 px-4 py-3 dark:border-white/10 dark:bg-slate-950/60">
					<span aria-hidden="true" className="h-2.5 w-2.5 rounded-full bg-slate-300 dark:bg-white/20" />
					<span aria-hidden="true" className="h-2.5 w-2.5 rounded-full bg-slate-300 dark:bg-white/20" />
					<span aria-hidden="true" className="h-2.5 w-2.5 rounded-full bg-slate-300 dark:bg-white/20" />
					<span className="ml-2 truncate text-xs font-medium text-slate-500 dark:text-slate-400">Student profile · sample data</span>
				</div>
				<div className="grid gap-3 p-4 sm:p-5">
					<div className="rounded-xl border border-slate-200 p-4 dark:border-white/10">
						<p className="text-xs font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">1 · Build</p>
						<p className="mt-2 text-sm font-semibold text-slate-900 dark:text-white">Skill: Python · Hands-on project</p>
						<p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Develop practical skills through projects and hands-on work.</p>
					</div>
					<div className="rounded-xl border border-slate-200 p-4 dark:border-white/10">
						<div className="flex items-center justify-between gap-3">
							<p className="text-xs font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">2 · Practice</p>
							<StatusBadge status="in-testing" />
						</div>
						<p className="mt-2 text-sm font-semibold text-slate-900 dark:text-white">Mock interviews</p>
						<p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Improve job readiness through mock interviews, aptitude tests, and communication practice.</p>
					</div>
					<div className="rounded-xl border border-slate-200 p-4 dark:border-white/10">
						<div className="flex items-center justify-between gap-3">
							<p className="text-xs font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">3 · Verify</p>
							<span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-800 dark:bg-emerald-400/10 dark:text-emerald-300">
								Verified by teacher
							</span>
						</div>
						<p className="mt-2 text-sm font-semibold text-slate-900 dark:text-white">Skill claim: Python</p>
						<p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Evidence: project repository link · AI score is advisory only</p>
					</div>
					<div className="rounded-xl border border-slate-200 p-4 dark:border-white/10">
						<div className="flex items-center justify-between gap-3">
							<p className="text-xs font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">4 · Place</p>
							<span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-700 dark:bg-indigo-400/10 dark:text-indigo-300">
								Eligible to apply
							</span>
						</div>
						<p className="mt-2 text-sm font-semibold text-slate-900 dark:text-white">Sample drive · Software Engineer</p>
						<p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Criteria set by the placement team, including minimum CGPA and attendance</p>
					</div>
				</div>
			</div>
			<figcaption className="mt-3 text-center text-xs text-slate-500 dark:text-slate-400">
				Illustrative preview with sample values, not a real student.
			</figcaption>
		</figure>
	)
}

function RolePoints({ role }: { role: RoleCard }) {
	return (
		<ul className="mt-3 space-y-1.5">
			{role.points.map((point) => (
				<li key={point} className="flex gap-2 text-sm leading-6 text-slate-600 dark:text-slate-400">
					<Check />
					<span>{point}</span>
				</li>
			))}
		</ul>
	)
}

export default function HomePage() {
	const student = ROLE_CARDS.find((role) => role.audience === "student")
	const institute = ROLE_CARDS.filter((role) => role.audience === "institute")

	return (
		<MarketingShell>
			{/* 1. Hero */}
			<section aria-labelledby="hero-title" className="relative isolate overflow-hidden">
				<div
					aria-hidden="true"
					className="absolute inset-0 -z-10 bg-[radial-gradient(ellipse_80%_60%_at_50%_-10%,rgba(99,102,241,0.18),transparent_70%)] dark:bg-[radial-gradient(ellipse_80%_60%_at_50%_-10%,rgba(99,102,241,0.28),transparent_70%)]"
				/>
				<div
					aria-hidden="true"
					className="absolute inset-0 -z-10 bg-[linear-gradient(to_right,rgba(15,23,42,0.05)_1px,transparent_1px),linear-gradient(to_bottom,rgba(15,23,42,0.05)_1px,transparent_1px)] bg-[size:56px_56px] [mask-image:radial-gradient(ellipse_70%_60%_at_50%_0%,#000_40%,transparent_100%)] dark:bg-[linear-gradient(to_right,rgba(255,255,255,0.05)_1px,transparent_1px),linear-gradient(to_bottom,rgba(255,255,255,0.05)_1px,transparent_1px)]"
				/>
				<div className="mx-auto grid max-w-7xl items-center gap-12 px-4 pb-16 pt-14 sm:px-6 sm:pt-16 lg:grid-cols-[1.05fr_1fr] lg:gap-16 lg:px-8 lg:pb-20 lg:pt-20">
					<div className="text-center lg:text-left">
						<p className="inline-flex items-center gap-2 rounded-full border border-indigo-200 bg-white/80 px-3.5 py-1 text-xs font-medium text-indigo-700 dark:border-indigo-400/30 dark:bg-indigo-400/10 dark:text-indigo-300">
							<span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-indigo-500" />
							The campus platform for institutes
						</p>
						<h1
							id="hero-title"
							className="mt-6 text-4xl font-semibold tracking-tight text-slate-950 text-balance dark:text-white sm:text-5xl lg:text-6xl"
						>
							Your complete campus.{" "}
							<span className="bg-gradient-to-r from-indigo-600 to-violet-600 bg-clip-text text-transparent dark:from-indigo-400 dark:to-violet-400">
								Connected.
							</span>
						</h1>
						<p className="mx-auto mt-6 max-w-xl text-lg leading-8 text-slate-600 text-pretty dark:text-slate-300 lg:mx-0">
							Attendance, academics, student development, placements and AI-powered career preparation in one
							platform for your institute.
						</p>
						<div className="mt-8 flex flex-col justify-center gap-3 sm:flex-row lg:justify-start">
							<Link href="#product" className={primaryButton}>
								Take the product tour
							</Link>
							<Link href="/login" className={secondaryButton}>
								Sign in
							</Link>
						</div>
						<p className="mt-5 text-sm text-slate-500 dark:text-slate-400">
							Every module is labelled{" "}
							<Link href="#features" className="font-medium text-indigo-700 underline-offset-4 hover:underline dark:text-indigo-300">
								Available, Pilot, In testing or Planned
							</Link>
							.
						</p>
					</div>
					<HeroPreview />
				</div>
			</section>

			{/* 2. How Campus AI works (compact) */}
			<section aria-labelledby="how-title" id="how-it-works" className="scroll-mt-20 pb-16 pt-4 sm:pb-20">
				<div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
					<SectionHeading id="how-title" eyebrow="How Campus AI works" title="Build. Practice. Verify. Place." />
					<ol className="mt-10 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
						{STEPS.map((step, index) => (
							<li key={step.label} className={`${card} p-5`}>
								<div className="flex items-center gap-3">
									<span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-indigo-600 to-violet-600 text-sm font-semibold text-white">
										{index + 1}
									</span>
									<h3 className="text-lg font-semibold text-slate-950 dark:text-white">{step.label}</h3>
									{step.status ? <StatusBadge status={step.status} className="ml-auto" /> : null}
								</div>
								<p className="mt-3 text-sm font-medium text-slate-900 dark:text-white">{step.title}</p>
								<p className="mt-1 text-sm leading-6 text-slate-600 dark:text-slate-400">{step.text}</p>
							</li>
						))}
					</ol>
				</div>
			</section>

			{/* 3. Product tour (moved up) */}
			<ProductTour />

			{/* 4. Five product areas (compact; longer explanations are collapsible) */}
			<section aria-labelledby="features-title" id="features" className="scroll-mt-20 py-16 sm:py-20">
				<div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
					<SectionHeading id="features-title" eyebrow="Features" title="Five product areas. One platform.">
						Every item shows its status. Open &ldquo;What&rsquo;s included&rdquo; for the details.
					</SectionHeading>

					<dl className="mx-auto mt-8 flex max-w-4xl flex-wrap justify-center gap-x-6 gap-y-3 text-sm text-slate-600 dark:text-slate-400">
						{STATUS_ORDER.map((status) => (
							<div key={status} className="flex items-center gap-2">
								<dt>
									<StatusBadge status={status} />
								</dt>
								<dd>{STATUS_SHORT[status]}</dd>
							</div>
						))}
					</dl>

					<div className="mt-10 grid gap-5 md:grid-cols-2 xl:grid-cols-3">
						{PRODUCT_AREAS.map((area, index) => {
							const wide = index === PRODUCT_AREAS.length - 1
							return (
								<article
									key={area.id}
									id={`area-${area.id}`}
									aria-labelledby={`area-${area.id}-title`}
									className={`scroll-mt-24 flex flex-col ${card} p-5 sm:p-6 ${wide ? "md:col-span-2" : ""}`}
								>
									<div className="flex items-baseline gap-3">
										<span className="font-mono text-sm font-semibold text-indigo-600 dark:text-indigo-400">{area.number}</span>
										<h3 id={`area-${area.id}-title`} className="text-lg font-semibold text-slate-950 dark:text-white sm:text-xl">
											{area.title}
										</h3>
									</div>
									<p className="mt-1.5 text-sm leading-6 text-slate-600 dark:text-slate-400">{area.summary}</p>

									<ul className={`mt-4 grid gap-x-6 ${wide ? "sm:grid-cols-2 xl:grid-cols-3" : ""}`}>
										{area.items.map((item) => (
											<li
												key={item.name}
												className={`border-t border-slate-100 py-2.5 first:border-t-0 dark:border-white/5 ${
													wide ? "sm:[&:nth-child(2)]:border-t-0 xl:[&:nth-child(3)]:border-t-0" : ""
												}`}
											>
												<div className="flex items-center justify-between gap-3">
													<span className="text-sm font-medium text-slate-900 dark:text-slate-100">{item.name}</span>
													<StatusBadge status={item.status} />
												</div>
												{item.caveat ? (
													<p className="mt-1 text-xs leading-5 text-slate-500 dark:text-slate-400">{item.caveat}</p>
												) : null}
											</li>
										))}
									</ul>

									<details className="group mt-auto border-t border-slate-200 pt-3 dark:border-white/10">
										<summary className="flex cursor-pointer list-none items-center justify-between gap-2 rounded py-1 text-sm font-medium text-indigo-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:text-indigo-300 [&::-webkit-details-marker]:hidden">
											<span>
												What&rsquo;s included<span className="sr-only"> in {area.title}</span>
											</span>
											<Chevron />
										</summary>
										<dl className={`mt-3 grid gap-3 pb-1 ${wide ? "sm:grid-cols-2 xl:grid-cols-3" : ""}`}>
											{area.items.map((item) => (
												<div key={item.name}>
													<dt className="text-sm font-medium text-slate-900 dark:text-slate-100">{item.name}</dt>
													<dd className="mt-0.5 text-sm leading-6 text-slate-600 dark:text-slate-400">{item.detail}</dd>
												</div>
											))}
										</dl>
									</details>
								</article>
							)
						})}
					</div>
				</div>
			</section>

			{/* 5. Roles: six compact cards */}
			<section
				aria-labelledby="roles-title"
				id="roles"
				className="scroll-mt-20 border-y border-slate-200 bg-white py-16 dark:border-white/10 dark:bg-slate-900/40 sm:py-20"
			>
				<div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
					<SectionHeading id="roles-title" eyebrow="Roles" title="A focused view for everyone on campus">
						Each person signs in to the tools their role needs, inside their own institute.
					</SectionHeading>

					{student ? (
						<div
							id="students"
							className="mt-10 scroll-mt-24 rounded-2xl border border-indigo-200 bg-gradient-to-br from-indigo-50 via-white to-violet-50 p-6 dark:border-indigo-400/20 dark:from-indigo-500/10 dark:via-slate-900 dark:to-violet-500/10"
						>
							<div className="grid gap-6 lg:grid-cols-[1fr_1.4fr] lg:items-center">
								<div>
									<p className="text-xs font-semibold uppercase tracking-[0.14em] text-indigo-600 dark:text-indigo-400">For students</p>
									<h3 className="mt-2 text-lg font-semibold text-slate-950 dark:text-white">{student.title}</h3>
									<p className="mt-1 text-sm text-slate-600 dark:text-slate-400">{student.summary}</p>
									<p className="mt-2 text-xs leading-5 text-slate-500 dark:text-slate-400">
										Accounts come from the institute, or a student requests to join and an administrator approves.
									</p>
									<div className="mt-4 flex flex-col gap-2 sm:flex-row">
										<Link href="/login" className={`${primaryButton} px-4 py-2.5`}>
											Sign in
										</Link>
										<Link href="/register" className={`${secondaryButton} px-4 py-2.5`}>
											Request to join
										</Link>
									</div>
								</div>
								<RolePoints role={student} />
							</div>
						</div>
					) : null}

					<div id="institutes" className="mt-10 scroll-mt-24">
						<p className="text-xs font-semibold uppercase tracking-[0.14em] text-indigo-600 dark:text-indigo-400">For institutes</p>
						{/* 3 + 2 on desktop, the second row centred. */}
						<div className="mt-4 grid gap-5 sm:grid-cols-2 lg:grid-cols-6">
							{institute.map((role, index) => (
								<article
									key={role.id}
									aria-labelledby={`role-${role.id}`}
									className={`${card} p-5 lg:col-span-2 ${index === 3 ? "lg:col-start-2" : ""}`}
								>
									<div className="flex flex-wrap items-center justify-between gap-2">
										<h3 id={`role-${role.id}`} className="font-semibold text-slate-950 dark:text-white">
											{role.title}
										</h3>
										{role.status ? <StatusBadge status={role.status} /> : null}
									</div>
									<p className="mt-1 text-sm text-slate-600 dark:text-slate-400">{role.summary}</p>
									<RolePoints role={role} />
								</article>
							))}
						</div>
					</div>
				</div>
			</section>

			{/* 6. Trust: responsible AI + data and access */}
			<section aria-labelledby="trust-title" id="responsible-ai" className="scroll-mt-20 py-16 sm:py-20">
				<div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
					<SectionHeading id="trust-title" eyebrow="Trust" title="AI assists. People decide.">
						AI helps students prepare and staff work faster. It never replaces their judgement, and each institute&apos;s
						data stays behind its own walls.
					</SectionHeading>
					<div className="mt-10 grid gap-5 lg:grid-cols-2">
						<div className={`${card} p-6`}>
							<h3 className="text-lg font-semibold text-slate-950 dark:text-white">Responsible AI</h3>
							<ul className="mt-4 space-y-3">
								{RESPONSIBLE_AI.map((item) => (
									<li key={item.title} className="flex gap-2.5 text-sm leading-6 text-slate-600 dark:text-slate-400">
										<Check />
										<span>
											<strong className="font-semibold text-slate-900 dark:text-slate-100">{item.title}</strong> {item.text}
										</span>
									</li>
								))}
							</ul>
						</div>
						<div id="data-access" className={`scroll-mt-24 ${card} p-6`}>
							<h3 className="text-lg font-semibold text-slate-950 dark:text-white">Data and access</h3>
							<ul className="mt-4 space-y-3">
								{DATA_ACCESS.map((item) => (
									<li key={item.title} className="flex gap-2.5 text-sm leading-6 text-slate-600 dark:text-slate-400">
										<Check />
										<span>
											<strong className="font-semibold text-slate-900 dark:text-slate-100">{item.title}</strong> {item.text}
										</span>
									</li>
								))}
							</ul>
							<p className="mt-4 border-t border-slate-200 pt-4 text-xs leading-5 text-slate-500 dark:border-white/10 dark:text-slate-400">
								{DATA_ACCESS_NOTE}
							</p>
						</div>
					</div>
				</div>
			</section>

			{/* 7. FAQ */}
			<section aria-labelledby="faq-title" id="faq" className="scroll-mt-20 border-t border-slate-200 bg-white py-16 dark:border-white/10 dark:bg-slate-900/40 sm:py-20">
				<div className="mx-auto max-w-3xl px-4 sm:px-6 lg:px-8">
					<SectionHeading id="faq-title" eyebrow="FAQ" title="Questions, answered plainly" />
					<div className="mt-10 divide-y divide-slate-200 rounded-2xl border border-slate-200 bg-white dark:divide-white/10 dark:border-white/10 dark:bg-slate-900/60">
						{FAQ.map((item) => (
							<details key={item.q} className="group px-5 sm:px-6">
								<summary className="flex cursor-pointer list-none items-center justify-between gap-4 rounded py-4 text-left font-medium text-slate-950 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:text-white [&::-webkit-details-marker]:hidden">
									<span>{item.q}</span>
									<svg
										aria-hidden="true"
										viewBox="0 0 20 20"
										className="h-5 w-5 shrink-0 text-slate-400 motion-safe:transition-transform group-open:rotate-45"
										fill="none"
										stroke="currentColor"
										strokeWidth="2"
										strokeLinecap="round"
									>
										<path d="M10 4v12M4 10h12" />
									</svg>
								</summary>
								<p className="pb-4 text-sm leading-6 text-slate-600 dark:text-slate-400">{item.a}</p>
							</details>
						))}
					</div>
				</div>
			</section>

			{/* 8. Final CTA */}
			<section aria-labelledby="cta-title" className="border-t border-slate-200 px-4 py-16 dark:border-white/10 sm:px-6 sm:py-20 lg:px-8">
				<div className="relative isolate mx-auto max-w-5xl overflow-hidden rounded-3xl bg-gradient-to-br from-indigo-600 via-indigo-600 to-violet-700 px-6 py-12 text-center shadow-xl shadow-indigo-600/20 sm:px-12 sm:py-14">
					<div
						aria-hidden="true"
						className="absolute inset-0 -z-10 bg-[radial-gradient(circle_at_20%_0%,rgba(255,255,255,0.18),transparent_45%)]"
					/>
					<h2 id="cta-title" className="text-3xl font-semibold tracking-tight text-white text-balance sm:text-4xl">
						See how your campus could connect
					</h2>
					<p className="mx-auto mt-4 max-w-2xl text-base leading-7 text-indigo-100">
						Watch the tour to see the product with sample data, or sign in if your institute already uses Campus AI.
					</p>
					<div className="mt-8 flex flex-col justify-center gap-3 sm:flex-row">
						<Link
							href="#product"
							className="inline-flex items-center justify-center rounded-xl bg-white px-6 py-3 text-sm font-semibold text-indigo-700 shadow-sm transition hover:bg-indigo-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white focus-visible:ring-offset-2 focus-visible:ring-offset-indigo-600"
						>
							Take the product tour
						</Link>
						<Link
							href="/login"
							className="inline-flex items-center justify-center rounded-xl border border-white/40 px-6 py-3 text-sm font-semibold text-white transition hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white focus-visible:ring-offset-2 focus-visible:ring-offset-indigo-600"
						>
							Sign in
						</Link>
					</div>
					<p className="mt-6 text-sm text-indigo-100">
						Questions about your institute?{" "}
						<Link href="/contact" className="font-semibold text-white underline underline-offset-4 hover:no-underline">
							Send us a message
						</Link>
						.
					</p>
				</div>
			</section>
		</MarketingShell>
	)
}
