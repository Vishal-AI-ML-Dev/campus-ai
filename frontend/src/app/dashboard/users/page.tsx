/**
 * Campus AI - Admin: Users & RBAC.
 *
 * Place this file at: src/app/dashboard/users/page.tsx
 *
 * Admin manages every account: filter by role, create users, change a user's
 * role, enable/disable accounts, and assign a student to a section (which is
 * what fills teacher rosters). The backend blocks changing your own role or
 * disabling yourself, so those controls are hidden for the signed-in admin.
 *
 * Backend endpoints:
 *   GET   /admin/users?role={role}                -> [{ id, email, full_name, role, is_active, section_id }]
 *   POST  /admin/users                             body { email, full_name, password, role }
 *   PATCH /admin/users/{id}/role                   body { role }
 *   PATCH /admin/users/{id}/status                 body { is_active }
 *   PATCH /admin/users/{id}/section                body { section_id }   (null clears)
 *   POST  /admin/users/{id}/reset-password         -> { user, temporary_password, ... }  (CA-03, flag-gated)
 *   GET   /admin/departments                       -> [{ id, name, code }]
 *   GET   /admin/departments/{id}/sections          -> [{ id, name, year, department_id }]
 */

"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { describeApiError, type DescribedApiError } from "@/lib/apiErrors";
import { ConfirmButton } from "@/components/institute-admin/ui";
import { LoadFailure } from "@/components/ui/states";
import { useCurrentUser, type Role } from "@/lib/auth";
import { BulkImportPanel } from "@/components/admin/BulkImportPanel";
import { ResetPasswordDialog } from "@/components/admin/ResetPasswordDialog";
import { RoleChangeControl, roleName } from "@/components/admin/RoleChangeControl";
import {
  adminResetPassword,
  type AdminPasswordReset,
} from "@/components/account/accountApi";
import {
  PASSWORD_MIN_CHARS,
  passwordManagementEnabled,
} from "@/components/account/passwordPolicy";
import { oversightEnabled, usersPagePath } from "@/components/oversight/oversightCore";

// CA-03 build flag (NEXT_PUBLIC_PASSWORD_MANAGEMENT_ENABLED, default off).
const PASSWORD_MANAGEMENT_UI = passwordManagementEnabled();
// CA-10 build flag (NEXT_PUBLIC_ANALYTICS_COMMUNICATION_ENABLED, default off):
// search + real pagination instead of the silent 50-row first page (L3 / M4).
const PAGED_USERS_UI = oversightEnabled();
const USERS_PAGE_SIZE = 50;

type User = {
  id: number;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  /** True only for a self-registered student awaiting approval. */
  approval_pending?: boolean;
  section_id: number | null;
};
type Department = { id: number; name: string; code: string };
type Section = {
  id: number;
  name: string;
  year: number | null;
  department_id: number;
};
type SectionOption = { id: number; label: string };
type InviteStatus = "pending" | "accepted" | "revoked" | "expired";
type TenantInvite = {
  id: number;
  tenant_id: number;
  email: string;
  role: Role;
  status: InviteStatus;
  expires_at: string;
  accepted_at: string | null;
  created_at: string;
};
type TenantInviteCreated = {
  invite: TenantInvite;
  token: string;
  accept_path: string;
};

const ROLES: Role[] = ["student", "teacher", "tpo", "admin"];

const inputClass =
  "mt-1 w-full rounded-lg border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-3 py-2 text-sm outline-none focus:border-indigo-400";

const smallSelect =
  "rounded-lg border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-2 py-1 text-xs outline-none focus:border-indigo-400";

export default function UsersPage() {
  const fid = useId(); // label/control ids (UI audit H3)
  const { user: me } = useCurrentUser();

  const [users, setUsers] = useState<User[]>([]);
  const [roleFilter, setRoleFilter] = useState<"" | Role>("");
  // CA-10 (flag on only): search text, page offset and the server's total.
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [total, setTotal] = useState<number | null>(null);
  // Self-registered students awaiting approval (approval_pending=true only;
  // accounts an admin disabled are NOT listed here).
  const [pendingStudents, setPendingStudents] = useState<User[]>([]);
  const [pendingLoading, setPendingLoading] = useState(true);
  const [pendingLoadError, setPendingLoadError] = useState<DescribedApiError | null>(null);
  const [pendingError, setPendingError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<DescribedApiError | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const noticeRef = useRef<HTMLParagraphElement>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const [sectionOptions, setSectionOptions] = useState<SectionOption[]>([]);
  const [sectionsLoadError, setSectionsLoadError] = useState<DescribedApiError | null>(null);

  // CA-03.2: the one-time reset result. Held only in memory while the dialog
  // is open; closing it drops the temporary password.
  const [resetResult, setResetResult] = useState<AdminPasswordReset | null>(null);

  // Add-user form
  const [aEmail, setAEmail] = useState("");
  const [aName, setAName] = useState("");
  const [aPassword, setAPassword] = useState("");
  const [aRole, setARole] = useState<Role>("student");
  const [creating, setCreating] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);
  const [addSuccess, setAddSuccess] = useState<string | null>(null);

  // Invite-user form
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<Role>("student");
  const [inviteDays, setInviteDays] = useState("14");
  const [invites, setInvites] = useState<TenantInvite[]>([]);
  const [inviteLoading, setInviteLoading] = useState(true);
  const [inviteCreating, setInviteCreating] = useState(false);
  const [invitesLoadError, setInvitesLoadError] = useState<DescribedApiError | null>(null);
  const [inviteError, setInviteError] = useState<string | null>(null);
  const [inviteSuccess, setInviteSuccess] = useState<string | null>(null);
  const [latestInviteLink, setLatestInviteLink] = useState<string | null>(null);

  // `quiet` refreshes the rows in place (after a change to one of them), so the
  // list is not replaced by "Loading..." and keyboard focus is not lost.
  const loadUsers = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true);
    setLoadError(null);
    try {
      if (PAGED_USERS_UI) {
        const { data, headers } = await api.getWithHeaders<User[]>(
          usersPagePath({ role: roleFilter, q: search, limit: USERS_PAGE_SIZE, offset }),
        );
        setUsers(data);
        setTotal(Number(headers.get("X-Total-Count") ?? data.length));
      } else {
        const path = roleFilter
          ? `/admin/users?role=${roleFilter}`
          : "/admin/users";
        setUsers(await api.get<User[]>(path));
      }
    } catch (err) {
      setLoadError(describeApiError(err, "We couldn't load the users."));
    } finally {
      setLoading(false);
    }
  }, [roleFilter, search, offset]);

  useEffect(() => {
    loadUsers();
  }, [loadUsers]);

  // A changed row can leave the filtered list, taking the focused control with
  // it: continue from the message that says what happened.
  useEffect(() => {
    if (notice && document.activeElement === document.body) noticeRef.current?.focus();
  }, [users, notice]);

  const loadPending = useCallback(async () => {
    setPendingLoading(true);
    setPendingLoadError(null);
    try {
      setPendingStudents(
        await api.get<User[]>("/admin/users?approval_pending=true"),
      );
    } catch (err) {
      setPendingLoadError(describeApiError(err, "We couldn't load the sign-up requests."));
    } finally {
      setPendingLoading(false);
    }
  }, []);

  useEffect(() => {
    loadPending();
  }, [loadPending]);

  async function approveStudent(u: User) {
    setBusyKey(`ap${u.id}`);
    setPendingError(null);
    try {
      await api.post(`/admin/users/${u.id}/approve`);
      await Promise.all([loadPending(), loadUsers()]);
    } catch (err) {
      setPendingError(
        err instanceof ApiError ? err.message : "Could not approve this account.",
      );
    } finally {
      setBusyKey(null);
    }
  }

  async function declineStudent(u: User) {
    if (
      !window.confirm(
        `Decline the sign-up request from ${u.email}? The account stays inactive and moves to the user list as disabled.`,
      )
    )
      return;
    setBusyKey(`dc${u.id}`);
    setPendingError(null);
    try {
      // Disabling a pending request declines it (it becomes an ordinary
      // disabled account and leaves this list).
      await api.patch(`/admin/users/${u.id}/status`, { is_active: false });
      await Promise.all([loadPending(), loadUsers()]);
    } catch (err) {
      setPendingError(
        err instanceof ApiError ? err.message : "Could not decline this request.",
      );
    } finally {
      setBusyKey(null);
    }
  }

  const loadInvites = useCallback(async () => {
    setInviteLoading(true);
    setInvitesLoadError(null);
    try {
      setInvites(await api.get<TenantInvite[]>("/tenants/invites"));
    } catch (err) {
      setInvitesLoadError(describeApiError(err, "We couldn't load the invites."));
    } finally {
      setInviteLoading(false);
    }
  }, []);

  useEffect(() => {
    loadInvites();
  }, [loadInvites]);

  // Load all sections once for the assign dropdown + label lookup.
  const loadStructure = useCallback(async () => {
    setSectionsLoadError(null);
    try {
      const depts = await api.get<Department[]>("/admin/departments");
      const lists = await Promise.all(
        depts.map((d) =>
          api.get<Section[]>(`/admin/departments/${d.id}/sections`),
        ),
      );
      const opts: SectionOption[] = [];
      depts.forEach((d, i) => {
        lists[i].forEach((s) => {
          const label = `${d.code} - ${s.name}${
            s.year ? ` (Y${s.year})` : ""
          }`;
          opts.push({ id: s.id, label });
        });
      });
      setSectionOptions(opts);
    } catch (err) {
      setSectionsLoadError(describeApiError(err, "We couldn't load the sections."));
    }
  }, []);

  useEffect(() => {
    loadStructure();
  }, [loadStructure]);

  async function changeRole(u: User, role: Role) {
    setError(null);
    setNotice(null);
    try {
      await api.patch(`/admin/users/${u.id}/role`, { role });
      setNotice(`${u.full_name} is now ${roleName(role)} (was ${roleName(u.role)}).`);
    } catch (err) {
      setError(
        describeApiError(err, `We couldn't change the role of ${u.full_name}.`).message,
      );
    }
    // Also after a failure: if the answer got lost, this shows the real role.
    await loadUsers(true);
  }

  async function toggleStatus(u: User) {
    setBusyKey(`s${u.id}`);
    setError(null);
    setNotice(null);
    try {
      await api.patch(`/admin/users/${u.id}/status`, {
        is_active: !u.is_active,
      });
      setNotice(`${u.full_name} is now ${u.is_active ? "disabled" : "enabled"}.`);
      await loadUsers(true);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Could not update status.",
      );
    } finally {
      setBusyKey(null);
      loadPending();
    }
  }

  async function resetPassword(u: User) {
    if (
      !window.confirm(
        `Reset the password of ${u.email}? A temporary password is generated, every session of this user is signed out, and they must choose a new password at their next sign-in.`,
      )
    )
      return;
    setBusyKey(`pw${u.id}`);
    setError(null);
    try {
      setResetResult(await adminResetPassword(u.id));
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Could not reset the password.",
      );
    } finally {
      setBusyKey(null);
    }
  }

  async function assignSection(u: User, value: string) {
    setBusyKey(`sec${u.id}`);
    setError(null);
    try {
      const payload = { section_id: value ? Number(value) : null };
      await api.patch(`/admin/users/${u.id}/section`, payload);
      await loadUsers(true);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Could not assign section.",
      );
    } finally {
      setBusyKey(null);
    }
  }

  async function createUser() {
    if (!aEmail.trim() || !aName.trim() || !aPassword) {
      setAddError("Email, name and password are required.");
      return;
    }
    setCreating(true);
    setAddError(null);
    setAddSuccess(null);
    try {
      const payload = {
        email: aEmail.trim(),
        full_name: aName.trim(),
        password: aPassword,
        role: aRole,
      };
      await api.post("/admin/users", payload);
      setAddSuccess(`User "${aName.trim()}" created.`);
      setAEmail("");
      setAName("");
      setAPassword("");
      setARole("student");
      await loadUsers();
    } catch (err) {
      setAddError(
        err instanceof ApiError ? err.message : "Could not create user.",
      );
    } finally {
      setCreating(false);
    }
  }

  async function createInvite() {
    if (!inviteEmail.trim()) {
      setInviteError("Email is required.");
      return;
    }
    setInviteCreating(true);
    setInviteError(null);
    setInviteSuccess(null);
    setLatestInviteLink(null);
    try {
      const res = await api.post<TenantInviteCreated>("/tenants/invites", {
        email: inviteEmail.trim(),
        role: inviteRole,
        expires_in_days: Number(inviteDays) || 14,
      });
      const link = `${window.location.origin}${res.accept_path}`;
      setLatestInviteLink(link);
      setInviteSuccess(`Invite created for ${res.invite.email}. Copy the link below and send it to the user.`);
      setInviteEmail("");
      setInviteRole("student");
      setInviteDays("14");
      await loadInvites();
    } catch (err) {
      setInviteError(
        err instanceof ApiError ? err.message : "Could not create invite.",
      );
    } finally {
      setInviteCreating(false);
    }
  }

  async function revokeInvite(invite: TenantInvite) {
    setBusyKey(`invite${invite.id}`);
    setInviteError(null);
    try {
      await api.post(`/tenants/invites/${invite.id}/revoke`);
      await loadInvites();
    } catch (err) {
      setInviteError(
        err instanceof ApiError ? err.message : "Could not revoke invite.",
      );
    } finally {
      setBusyKey(null);
    }
  }

  return (
    <div>
      <h1 className="text-2xl font-bold">Users & Roles</h1>
      <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
        Manage accounts, roles and access. Assign students to a section to fill
        teacher rosters. You cannot change your own role or disable yourself.
      </p>

      {/* Student sign-up requests (pending approval) */}
      <div className="mt-6 rounded-2xl border border-amber-400/40 bg-white p-6 dark:bg-slate-900">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">
            Student sign-up requests
            {!pendingLoading && pendingStudents.length > 0 && (
              <span className="ml-2 rounded-full bg-amber-400/20 px-2 py-0.5 text-xs font-medium text-amber-800 dark:text-amber-300">
                {pendingStudents.length} waiting
              </span>
            )}
          </h2>
          <button
            onClick={loadPending}
            disabled={pendingLoading}
            className="rounded-lg border border-slate-200 px-3 py-1 text-xs transition hover:bg-slate-100 disabled:opacity-40 dark:border-white/10 dark:hover:bg-white/5"
          >
            Refresh
          </button>
        </div>
        <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
          Students who register with your institute code stay inactive and
          cannot sign in or see any institute data until you approve them.
          Only approve people you recognise: Campus AI does not verify email
          addresses. Accounts you disabled are not listed here; re-enable
          those from the user list below.
        </p>
        {pendingError && (
          <p role="alert" className="mt-3 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300">
            {pendingError}
          </p>
        )}
        {pendingLoadError ? (
          <div className="mt-3">
            <LoadFailure failure={pendingLoadError} onRetry={loadPending} />
          </div>
        ) : pendingLoading ? (
          <p className="mt-3 text-sm text-slate-500 dark:text-slate-400">Loading requests...</p>
        ) : pendingStudents.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500 dark:text-slate-400">No students are waiting for approval.</p>
        ) : (
          <div className="mt-3 space-y-2">
            {pendingStudents.map((u) => (
              <div
                key={u.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 px-3 py-2 text-sm dark:border-white/10"
              >
                <div>
                  <p className="font-medium">{u.full_name}</p>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    {u.email} · pending approval
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => approveStudent(u)}
                    disabled={busyKey === `ap${u.id}` || busyKey === `dc${u.id}`}
                    className="rounded-lg border border-emerald-400/30 px-3 py-1 text-xs text-emerald-700 transition hover:bg-emerald-400/10 disabled:opacity-40 dark:text-emerald-300"
                  >
                    {busyKey === `ap${u.id}` ? "Approving..." : "Approve"}
                  </button>
                  <button
                    onClick={() => declineStudent(u)}
                    disabled={busyKey === `ap${u.id}` || busyKey === `dc${u.id}`}
                    className="rounded-lg border border-red-400/30 px-3 py-1 text-xs text-red-700 transition hover:bg-red-400/10 disabled:opacity-40 dark:text-red-300"
                  >
                    {busyKey === `dc${u.id}` ? "Declining..." : "Decline"}
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Add user */}
      <div className="mt-6 rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-6">
        <h2 className="text-lg font-semibold">Add a user</h2>
        <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label htmlFor={`${fid}-full-name`} className="text-sm text-slate-500 dark:text-slate-400">Full name</label>
            <input
              id={`${fid}-full-name`}
              value={aName}
              onChange={(e) => setAName(e.target.value)}
              className={inputClass}
              placeholder="Asha Verma"
            />
          </div>
          <div>
            <label htmlFor={`${fid}-email`} className="text-sm text-slate-500 dark:text-slate-400">Email</label>
            <input
              id={`${fid}-email`}
              value={aEmail}
              onChange={(e) => setAEmail(e.target.value)}
              className={inputClass}
              placeholder="asha@campus.ai"
            />
          </div>
          <div>
            <label htmlFor={`${fid}-temp-password`} className="text-sm text-slate-500 dark:text-slate-400">Temp password</label>
            <input
              id={`${fid}-temp-password`}
              type="text"
              value={aPassword}
              onChange={(e) => setAPassword(e.target.value)}
              className={inputClass}
              placeholder={PASSWORD_MANAGEMENT_UI ? `${PASSWORD_MIN_CHARS}+ characters` : "test1234"}
            />
            {PASSWORD_MANAGEMENT_UI && (
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                At least {PASSWORD_MIN_CHARS} characters. The user must change it at first sign-in.
              </p>
            )}
          </div>
          <div>
            <label htmlFor={`${fid}-role`} className="text-sm text-slate-500 dark:text-slate-400">Role</label>
            <select
              id={`${fid}-role`}
              value={aRole}
              onChange={(e) => setARole(e.target.value as Role)}
              className={inputClass}
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </div>
        </div>
        {addError && (
          <p role="alert" className="mt-3 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300">
            {addError}
          </p>
        )}
        {addSuccess && (
          <p className="mt-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-700 dark:text-emerald-300">
            {addSuccess}
          </p>
        )}
        <button
          onClick={createUser}
          disabled={creating}
          className="mt-3 rounded-lg bg-gradient-to-r from-indigo-500 to-violet-500 px-4 py-2 text-sm font-medium text-white transition hover:opacity-90 disabled:opacity-40"
        >
          {creating ? "Creating..." : "Add user"}
        </button>
      </div>

      {/* Bulk CSV import */}
      <div className="mt-6">
        <BulkImportPanel onImported={() => loadUsers()} />
      </div>

      {/* Invite links */}
      <div className="mt-6 rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-6">
        <h2 className="text-lg font-semibold">Invite user with set-password link</h2>
        <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
          Send a single-use invite link so teachers, TPOs, admins, or students can set their own password.
        </p>
        <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="lg:col-span-2">
            <label htmlFor={`${fid}-email-2`} className="text-sm text-slate-500 dark:text-slate-400">Email</label>
            <input
              id={`${fid}-email-2`}
              value={inviteEmail}
              onChange={(e) => setInviteEmail(e.target.value)}
              className={inputClass}
              placeholder="new.user@college.edu"
            />
          </div>
          <div>
            <label htmlFor={`${fid}-role-2`} className="text-sm text-slate-500 dark:text-slate-400">Role</label>
            <select
              id={`${fid}-role-2`}
              value={inviteRole}
              onChange={(e) => setInviteRole(e.target.value as Role)}
              className={inputClass}
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor={`${fid}-expires-in-days`} className="text-sm text-slate-500 dark:text-slate-400">Expires in days</label>
            <input
              id={`${fid}-expires-in-days`}
              type="number"
              min={1}
              max={90}
              value={inviteDays}
              onChange={(e) => setInviteDays(e.target.value)}
              className={inputClass}
            />
          </div>
        </div>
        {inviteError && (
          <p role="alert" className="mt-3 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300">
            {inviteError}
          </p>
        )}
        {inviteSuccess && (
          <p className="mt-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-700 dark:text-emerald-300">
            {inviteSuccess}
          </p>
        )}
        {latestInviteLink && (
          <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm dark:border-white/10 dark:bg-slate-950">
            <p className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">Invite link</p>
            <code className="mt-1 block break-all text-indigo-600 dark:text-indigo-300">{latestInviteLink}</code>
          </div>
        )}
        <button
          onClick={createInvite}
          disabled={inviteCreating}
          className="mt-3 rounded-lg bg-gradient-to-r from-indigo-500 to-violet-500 px-4 py-2 text-sm font-medium text-white transition hover:opacity-90 disabled:opacity-40"
        >
          {inviteCreating ? "Creating invite..." : "Create invite link"}
        </button>

        <div className="mt-5">
          <h3 className="text-sm font-semibold">Recent invites</h3>
          {invitesLoadError ? (
            <div className="mt-2">
              <LoadFailure failure={invitesLoadError} onRetry={loadInvites} />
            </div>
          ) : inviteLoading ? (
            <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">Loading invites...</p>
          ) : invites.length === 0 ? (
            <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">No invites yet.</p>
          ) : (
            <div className="mt-2 space-y-2">
              {invites.map((invite) => (
                <div
                  key={invite.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 px-3 py-2 text-sm dark:border-white/10"
                >
                  <div>
                    <p className="font-medium">{invite.email}</p>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      {invite.role} · {invite.status} · expires {new Date(invite.expires_at).toLocaleDateString()}
                    </p>
                  </div>
                  {invite.status === "pending" && (
                    <ConfirmButton
                      label="Revoke"
                      ariaLabel={`Revoke the invite for ${invite.email}`}
                      prompt={`Revoke the invite for ${invite.email}? The link stops working.`}
                      confirmLabel="Yes, revoke"
                      busy={busyKey === `invite${invite.id}`}
                      busyLabel="Revoking..."
                      onConfirm={() => revokeInvite(invite)}
                    />
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Filter */}
      <div className="mt-6 flex flex-wrap items-center gap-3">
        <label htmlFor={`${fid}-filter-by-role`} className="text-sm text-slate-500 dark:text-slate-400">Filter by role</label>
        <select
          id={`${fid}-filter-by-role`}
          value={roleFilter}
          onChange={(e) => {
            setRoleFilter(e.target.value as "" | Role);
            setOffset(0);
          }}
          className={smallSelect}
        >
          <option value="">All</option>
          {ROLES.map((r) => (
            <option key={r} value={r}>
              {r}
            </option>
          ))}
        </select>
        {PAGED_USERS_UI && (
          <input
            type="search"
            aria-label="Search users by name or e-mail"
            placeholder="Search name or e-mail"
            maxLength={100}
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setOffset(0);
            }}
            className={`${smallSelect} max-w-full`}
          />
        )}
      </div>
      {PAGED_USERS_UI && total !== null && total > USERS_PAGE_SIZE && (
        <div className="mt-3 flex items-center gap-3 text-sm text-slate-500 dark:text-slate-400">
          <button
            type="button"
            className="rounded-lg border border-slate-200 px-3 py-1 disabled:opacity-50 dark:border-white/10"
            disabled={offset === 0 || loading}
            onClick={() => setOffset(Math.max(0, offset - USERS_PAGE_SIZE))}
          >
            Previous
          </button>
          <span>
            {offset + 1}–{Math.min(offset + USERS_PAGE_SIZE, total)} of {total}
          </span>
          <button
            type="button"
            className="rounded-lg border border-slate-200 px-3 py-1 disabled:opacity-50 dark:border-white/10"
            disabled={offset + USERS_PAGE_SIZE >= total || loading}
            onClick={() => setOffset(offset + USERS_PAGE_SIZE)}
          >
            Next
          </button>
        </div>
      )}

      {error && (
        <p role="alert" className="mt-4 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300">
          {error}
        </p>
      )}

      <p
        ref={noticeRef}
        tabIndex={-1}
        role="status"
        className={
          notice
            ? "mt-4 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-700 dark:text-emerald-300"
            : "sr-only"
        }
      >
        {notice}
      </p>

      {/* List */}
      <div className="mt-4">
        {loadError ? (
          <LoadFailure failure={loadError} onRetry={() => loadUsers()} />
        ) : loading ? (
          <p className="text-slate-500 dark:text-slate-400">Loading users...</p>
        ) : users.length === 0 ? (
          <p className="text-slate-500 dark:text-slate-400">No users match this filter.</p>
        ) : (
          <div className="space-y-2">
            {users.map((u) => {
              const isSelf = me?.id === u.id;
              return (
                <div
                  key={u.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-4 py-3"
                >
                  <div className="min-w-[180px]">
                    <p className="font-medium">
                      {u.full_name}
                      {isSelf && (
                        <span className="ml-2 text-xs text-indigo-600 dark:text-indigo-300">
                          (you)
                        </span>
                      )}
                    </p>
                    <p className="text-xs text-slate-500 dark:text-slate-400">{u.email}</p>
                    {u.approval_pending ? (
                      <span className="text-xs text-amber-700 dark:text-amber-300">
                        Pending approval (see sign-up requests above)
                      </span>
                    ) : (
                      !u.is_active && (
                        <span className="text-xs text-red-700 dark:text-red-300">Disabled</span>
                      )
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {/* Role */}
                    <RoleChangeControl
                      user={u}
                      roles={ROLES}
                      disabled={isSelf || !!u.approval_pending}
                      className={smallSelect}
                      onChange={(role) => changeRole(u, role)}
                    />

                    {/* Section (mainly for students) */}
                    <select
                      aria-label={`Section for ${u.full_name}`}
                      value={u.section_id ?? ""}
                      onChange={(e) => assignSection(u, e.target.value)}
                      disabled={busyKey === `sec${u.id}`}
                      className={smallSelect}
                      title="Assign section"
                    >
                      <option value="">No section</option>
                      {sectionOptions.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.label}
                        </option>
                      ))}
                    </select>

                    {/* Enable / disable (pending requests use Approve / Decline above) */}
                    {u.approval_pending ? null : u.is_active ? (
                      <ConfirmButton
                        label="Disable"
                        ariaLabel={`Disable ${u.full_name}`}
                        prompt={`Disable ${u.email}? They can no longer sign in until you enable the account again.`}
                        confirmLabel="Yes, disable"
                        disabled={isSelf}
                        busy={busyKey === `s${u.id}`}
                        busyLabel="Disabling..."
                        onConfirm={() => toggleStatus(u)}
                      />
                    ) : (
                      <button
                        onClick={() => toggleStatus(u)}
                        disabled={isSelf || busyKey === `s${u.id}`}
                        aria-label={`Enable ${u.full_name}`}
                        className="rounded-lg border border-emerald-400/30 px-3 py-1 text-xs text-emerald-700 dark:text-emerald-300 transition hover:bg-emerald-400/10 disabled:opacity-40"
                      >
                        Enable
                      </button>
                    )}

                    {/* CA-03.2: reset password (not for yourself or pending requests) */}
                    {PASSWORD_MANAGEMENT_UI && !isSelf && !u.approval_pending && (
                      <button
                        id={`reset-password-${u.id}`}
                        aria-label={`Reset password of ${u.full_name}`}
                        onClick={() => resetPassword(u)}
                        disabled={busyKey === `pw${u.id}`}
                        className="rounded-lg border border-slate-300 dark:border-white/15 px-3 py-1 text-xs transition hover:bg-slate-100 dark:hover:bg-white/10 disabled:opacity-40"
                      >
                        {busyKey === `pw${u.id}` ? "Resetting..." : "Reset password"}
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {resetResult && (
        <ResetPasswordDialog
          result={resetResult}
          onClose={() => {
            setResetResult(null);
            document.getElementById(`reset-password-${resetResult.user.id}`)?.focus();
          }}
        />
      )}

      {/* Hint about current section labels when no structure is loaded */}
      {sectionsLoadError ? (
        <div className="mt-3">
          <LoadFailure failure={sectionsLoadError} onRetry={loadStructure} />
        </div>
      ) : null}
      {!sectionsLoadError && sectionOptions.length === 0 && (
        <p className="mt-4 text-xs text-slate-500 dark:text-slate-400">
          Tip: create departments and sections first (Departments page) so they
          show up in the section dropdown here.
        </p>
      )}
    </div>
  );
}
