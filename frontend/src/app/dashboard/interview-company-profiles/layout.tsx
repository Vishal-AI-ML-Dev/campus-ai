import type { Metadata } from "next"

export const metadata: Metadata = { title: "Company Profiles" }

export default function Layout({ children }: { children: React.ReactNode }) {
	return children
}
