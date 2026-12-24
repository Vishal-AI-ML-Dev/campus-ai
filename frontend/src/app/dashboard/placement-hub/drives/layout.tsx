import type { Metadata } from "next"

// The template must be repeated here: a plain title would drop it for the
// pages below this one.
export const metadata: Metadata = { title: { template: "%s · Campus AI", default: "Placement Hub Drives" } }

export default function Layout({ children }: { children: React.ReactNode }) {
	return children
}
