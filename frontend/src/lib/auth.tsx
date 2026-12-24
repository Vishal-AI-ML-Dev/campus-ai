/**
 * Campus AI - client-side auth context + role helpers.
 *
 * Place this file at: src/lib/auth.tsx
 *
 * Provides:
 *   - <AuthProvider>: loads the current user once (via /auth/me) and guards the
 *     route (redirects to /login when there is no valid session; a server or
 *     network failure offers a retry instead, since the session may be fine).
 *   - useCurrentUser(): read the loaded user + loading state from any client
 *     component inside the provider.
 *   - NAV_BY_ROLE: the sidebar navigation items shown for each role (only
 *     features whose backend already exists are listed).
 */

"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { usePathname, useRouter } from "next/navigation";
import { api, clearToken, ApiError } from "@/lib/api";
import { describeApiError, logApiError, type DescribedApiError } from "@/lib/apiErrors";
import {
  forcedChangeRedirect,
  passwordManagementEnabled,
} from "@/components/account/passwordPolicy";

export type Role = "student" | "teacher" | "tpo" | "admin" | "recruiter";

export type CurrentUser = {
  id: number;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  /** A student's class/section (null for staff); part of the /auth/me response. */
  section_id?: number | null;
  /**
   * CA-03: true while the account must change its password before using the
   * dashboard (only ever true when the backend flag is on).
   */
  must_change_password?: boolean;
};

type AuthState = {
  user: CurrentUser | null;
  loading: boolean;
  /** Set when the session could not be checked (server down, offline). */
  failure: DescribedApiError | null;
  /** Check the session again after a `failure`. */
  retry: () => void;
  /** Re-read /auth/me (e.g. after a password change); resolves to the new user. */
  reload: () => Promise<CurrentUser | null>;
};

const AuthContext = createContext<AuthState>({
  user: null,
  loading: true,
  failure: null,
  retry: () => {},
  reload: async () => null,
});

// CA-03 build flag (NEXT_PUBLIC_PASSWORD_MANAGEMENT_ENABLED, default off).
const PASSWORD_MANAGEMENT_ENABLED = passwordManagementEnabled();

/** Loads the signed-in user once and shares it with the whole dashboard tree. */
export function AuthProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<DescribedApiError | null>(null);
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => {
    setFailure(null);
    setLoading(true);
    setAttempt((n) => n + 1);
  }, []);

  useEffect(() => {
    // Cookie-based auth: no token is readable from JS. Just ask the backend who
    // we are; the api client transparently tries POST /auth/refresh once on a
    // 401, so a valid refresh cookie silently restores the session.
    let active = true;
    api
      .get<CurrentUser>("/auth/me")
      .then((u) => {
        if (active) setUser(u);
      })
      .catch((err) => {
        if (!active) return;
        const described = describeApiError(err, "We couldn't open your dashboard.");
        if (described.retryable) {
          logApiError("GET /auth/me", err);
          setFailure(described);
          return;
        }
        // Session truly gone -> purge any legacy token and bounce to login.
        if (err instanceof ApiError && err.status === 401) clearToken();
        router.replace("/login");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [router, attempt]);

  const reload = useCallback(async () => {
    try {
      const u = await api.get<CurrentUser>("/auth/me");
      setUser(u);
      return u;
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        clearToken();
        router.replace("/login");
      }
      return null;
    }
  }, [router]);

  // CA-03.3: a pending forced password change sends every dashboard route to
  // the password page (never loops: the password page itself is exempt). The
  // backend refuses all other APIs with 403 password_change_required anyway.
  const forcedTarget = forcedChangeRedirect(
    pathname ?? "",
    user?.must_change_password,
    PASSWORD_MANAGEMENT_ENABLED,
  );
  useEffect(() => {
    if (forcedTarget) router.replace(forcedTarget);
  }, [forcedTarget, router]);

  const value: AuthState = {
    user,
    // Keep the shell skeleton up while a forced redirect is on its way, so the
    // blocked page never renders (and never fires its own API calls).
    loading: loading || forcedTarget !== null,
    failure,
    retry,
    reload,
  };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

/** Read the current user + loading flag from within <AuthProvider>. */
export function useCurrentUser(): AuthState {
  return useContext(AuthContext);
}

export type NavItem = { label: string; href: string; icon: string };

/**
 * Sidebar items per role. Only features with a working backend are listed;
 * more are added as their pages get built.
 */
export const NAV_BY_ROLE: Record<Role, NavItem[]> = {
  student: [
    { label: "Overview", href: "/dashboard", icon: "\u{1F3E0}" },
    {
      label: "Attendance",
      href: "/dashboard/attendance",
      icon: "\u{1F5D3}\uFE0F",
    },
    { label: "Academics", href: "/dashboard/academics", icon: "\u{1F4CA}" },
    { label: "Timetable", href: "/dashboard/timetable", icon: "\u{1F4C5}" },
    { label: "Assignments", href: "/dashboard/assignments", icon: "\u{1F4DD}" },
    { label: "Study Hub", href: "/dashboard/study-hub", icon: "\u{1F4DA}" },
    { label: "Doubts", href: "/dashboard/doubts", icon: "\u{1F4AC}" },
    { label: "Resume", href: "/dashboard/resume", icon: "\u{1F4C4}" },
    { label: "Skills", href: "/dashboard/skills", icon: "\u{1F6E1}\uFE0F" },
    { label: "Projects", href: "/dashboard/projects", icon: "\u{1F9E9}" },
    { label: "Activities", href: "/dashboard/eca", icon: "\u{1F3C6}" },
    { label: "Internships", href: "/dashboard/internships", icon: "\u{1F4BC}" },
    { label: "Placements", href: "/dashboard/placements", icon: "\u{1F3E2}" },
    { label: "Offers", href: "/dashboard/offers", icon: "\u{1F4DC}" },
    { label: "Leave & OD", href: "/dashboard/leave", icon: "\u{1F3D6}\uFE0F" },
    { label: "My Risk", href: "/dashboard/analytics", icon: "\u{1F4C8}" },
    { label: "AI Mentor", href: "/dashboard/mentor", icon: "\u{1F916}" },
  ],
  teacher: [
    { label: "Overview", href: "/dashboard", icon: "\u{1F3E0}" },
    { label: "Verify Queue", href: "/dashboard/verify", icon: "\u2705" },
    {
      label: "Attendance",
      href: "/dashboard/attendance",
      icon: "\u{1F5D3}\uFE0F",
    },
    { label: "Face Enroll", href: "/dashboard/face-enroll", icon: "\u{1F194}" },
    {
      label: "Face Attendance",
      href: "/dashboard/face-attendance",
      icon: "\u{1F4F8}",
    },
    { label: "Assignments", href: "/dashboard/assignments", icon: "\u{1F4DD}" },
    { label: "Study Hub", href: "/dashboard/study-hub", icon: "\u{1F4DA}" },
    { label: "Doubts", href: "/dashboard/doubts", icon: "\u{1F4AC}" },
    { label: "Timetable", href: "/dashboard/timetable", icon: "\u{1F4C5}" },
    { label: "Gradebook", href: "/dashboard/gradebook", icon: "\u{1F4D2}" },
    { label: "Analytics", href: "/dashboard/analytics", icon: "\u{1F4C8}" },
    { label: "Leave & OD", href: "/dashboard/leave", icon: "\u{1F3D6}\uFE0F" },
  ],
  tpo: [
    { label: "Overview", href: "/dashboard", icon: "\u{1F3E0}" },
    { label: "Drives", href: "/dashboard/drives", icon: "\u{1F3E2}" },
    {
      label: "Placement Analytics",
      href: "/dashboard/placement-analytics",
      icon: "\u{1F4C8}",
    },
    {
      label: "Applications",
      href: "/dashboard/applications",
      icon: "\u{1F4E8}",
    },
    { label: "Recruiters", href: "/dashboard/recruiters", icon: "\u{1F91D}" },
    // Class analytics + at-risk students (backend analytics staff_only includes tpo).
    { label: "Student Analytics", href: "/dashboard/analytics", icon: "\u{1F4CA}" },
  ],
  recruiter: [
    { label: "Overview", href: "/dashboard", icon: "\u{1F3E0}" },
    {
      label: "Candidates",
      href: "/dashboard/recruiter-candidates",
      icon: "\u{1F465}",
    },
    {
      label: "Offers",
      href: "/dashboard/recruiter-offers",
      icon: "\u{1F4DC}",
    },
  ],
  admin: [
    { label: "Overview", href: "/dashboard", icon: "\u{1F3E0}" },
    {
      label: "Institute KPIs",
      href: "/dashboard/institute",
      icon: "\u{1F3DB}\uFE0F",
    },
    { label: "Users", href: "/dashboard/users", icon: "\u{1F465}" },
    { label: "Departments", href: "/dashboard/departments", icon: "\u{1F3EB}" },
    {
      label: "Announcements",
      href: "/dashboard/announcements",
      icon: "\u{1F4E3}",
    },
    { label: "Calendar", href: "/dashboard/calendar", icon: "\u{1F5D3}\uFE0F" },
    { label: "Assignments", href: "/dashboard/assignments", icon: "\u{1F4DD}" },
    { label: "Study Hub", href: "/dashboard/study-hub", icon: "\u{1F4DA}" },
    { label: "Doubts", href: "/dashboard/doubts", icon: "\u{1F4AC}" },
    { label: "Timetable", href: "/dashboard/timetable", icon: "\u{1F4C5}" },
    { label: "Leave & OD", href: "/dashboard/leave", icon: "\u{1F3D6}\uFE0F" },
    { label: "Analytics", href: "/dashboard/analytics", icon: "\u{1F4C8}" },
    {
      label: "Placement Analytics",
      href: "/dashboard/placement-analytics",
      icon: "\u{1F3E2}",
    },
    // Recruiter onboarding, invites and drive links (backend recruiters staff_only = tpo + admin).
    { label: "Recruiters", href: "/dashboard/recruiters", icon: "\u{1F91D}" },
    { label: "Audit Log", href: "/dashboard/audit", icon: "\u{1F6E1}\uFE0F" },
  ],
};
