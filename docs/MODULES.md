# CampusAI — Modules

**Written:** 2026-12-25, from the code at `13b5378`. One entry per feature: pages, code, tables, roles, flags, tests, staging status and limits.

| For | Read |
|---|---|
| How the parts work together | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Tables and row-level security | [DATABASE.md](DATABASE.md) |
| Full list of open issues | [KNOWN_ISSUES.md](KNOWN_ISSUES.md) |
| Next priorities | [ROADMAP.md](ROADMAP.md) |

## 1. How to read this page

**Five separate facts.** One never proves another.

| Fact | What it means | Label |
|---|---|---|
| Implemented | The code is in the repository | **REPO** (verified from repository) |
| Automated tests | Tests for it exist. It does not mean that every case is covered | **TEST** (automated test coverage) |
| Verified on staging | Somebody saw it work on the hosted system | **STAGING** (user-confirmed staging evidence) |
| On by default | The setting in the code, when nobody changes it | **REPO** |
| On in staging | The real setting on the host | **NOT VERIFIED** for every feature flag |

**INFERRED** marks a conclusion from other facts. The labels are defined in [ARCHITECTURE.md](ARCHITECTURE.md#how-statements-are-labelled).

Unless an entry says otherwise:
- Pages, code, tables, roles, defaults and dependencies are **REPO**.
- The page `/dashboard/x` is the file `frontend/src/app/dashboard/x/page.tsx`. Component folders are in `frontend/src/`.
- `/dashboard` is the Overview page. It shows parts of several modules, depending on the role and flags.
- Routers are in `backend/app/routers/`, services in `backend/app/services/`.
- "Tables" lists the main ones, not every table that is read.
- A staff member sees only their own institute. When a feature with a flag is off, its API normally answers 404.
- A feature that also has a frontend build flag needs both; the build flag only shows or hides the screens.
- **On staging, only login, logout, public pages, health and version are confirmed for the current build.** In the signed-out check of
  2026-12-24, 167 of 170 protected GET routes answered 401. That shows they refuse strangers, not that they work.
- Test results and dates are in [PROJECT_STATE.md](PROJECT_STATE.md#recorded-test-evidence). Browser tests are not part of CI.

### Roles

| Role | Who |
|---|---|
| `student`, `teacher`, `tpo`, `admin`, `recruiter` | The five account roles. `tpo` is the placement office |
| HOD, principal | A teacher account with a grant. Not account roles |
| CampusAI operator | An admin account that is also listed in `platform_operators` |

## 2. Overview

All 34 modules are implemented in code. "Yes (INFERRED)" in the last column: the feature has no flag, so it is active wherever
this code is deployed.

| Module | Implemented | Automated tests | Verified on staging | On by default | On in staging |
|---|---|---|---|---|---|
| [Sign-in and sessions](#sign-in-and-sessions) | Yes | Yes | **Login and logout** | Yes, no flag | Yes |
| [Password management (CA-03)](#password-management-ca-03) | Yes | Yes | No | No | NOT VERIFIED |
| [Users, approval and departments](#users-approval-and-departments) | Yes | Yes | No | Yes, no flag | Yes (INFERRED) |
| [Institute administration (CA-04)](#institute-administration-ca-04) | Yes | Yes | No | No | NOT VERIFIED |
| [Institute onboarding and CampusAI operator](#institute-onboarding-and-campusai-operator) | Yes | Yes | No | No | INFERRED: off on 2026-12-24 |
| [Academics and gradebook](#academics-and-gradebook) | Yes | Yes | No | Yes, no flag | Yes (INFERRED) |
| [Attendance](#attendance) | Yes | Yes | No | Yes, no flag | Yes (INFERRED) |
| [Face attendance](#face-attendance) | Yes | Access and isolation only | No | No | INFERRED: off |
| [Assignments](#assignments) | Yes | Yes | No | Yes, no flag | Yes (INFERRED) |
| [Teaching and classroom (CA-05)](#teaching-and-classroom-ca-05) | Yes | Yes | No | No | NOT VERIFIED |
| [Timetable](#timetable) | Yes | Yes | No | Yes, no flag | Yes (INFERRED) |
| [Smart Timetable](#smart-timetable) | Yes | Yes | No | No | NOT VERIFIED |
| [Study material and doubts](#study-material-and-doubts) | Yes | Yes | No | Yes, no flag | Yes (INFERRED) |
| [Leave and on-duty requests](#leave-and-on-duty-requests) | Yes | Yes | No | Yes, no flag | Yes (INFERRED) |
| [Announcements, calendar and notifications](#announcements-calendar-and-notifications) | Yes | Yes | No | Yes, no flag | Yes (INFERRED) |
| [Skills, projects, activities and internships](#skills-projects-activities-and-internships) | Yes | Yes | Older build only | Yes, no flag | Yes (INFERRED) |
| [Student experience (CA-06)](#student-experience-ca-06) | Yes | Yes | No | No | NOT VERIFIED |
| [Files](#files) | Yes | Yes | Older build only | Yes, no flag | NOT VERIFIED |
| [Placement drives and offers](#placement-drives-and-offers) | Yes | Yes | No | Yes, no flag | Yes (INFERRED) |
| [Recruiter access](#recruiter-access) | Yes | Yes | No | Yes, no flag | Yes (INFERRED) |
| [Placement Hub](#placement-hub) | Yes | Yes | No | No | NOT VERIFIED |
| [Recruitment (CA-07)](#recruitment-ca-07) | Yes | Yes | No | No | NOT VERIFIED |
| [AI mentor](#ai-mentor) | Yes | Yes | Older build only | Yes, no flag | NOT VERIFIED |
| [Résumé builder and ATS score](#résumé-builder-and-ats-score) | Yes | Yes | Older build only | Yes, no flag | NOT VERIFIED |
| [Career intelligence (CA-08)](#career-intelligence-ca-08) | Yes | Yes | No | No | NOT VERIFIED |
| [Text and voice interview](#text-and-voice-interview) | Yes | Yes, with a stub provider | No | No | NOT VERIFIED |
| [Video interview](#video-interview) | Yes | Yes, simulated camera | No | No | NOT VERIFIED |
| [Coding round](#coding-round) | Yes | Yes | No | No | NOT VERIFIED |
| [Company profiles and interview operations](#company-profiles-and-interview-operations) | Yes | Yes | No | No | NOT VERIFIED |
| [Oversight and reports (CA-10)](#oversight-and-reports-ca-10) | Yes | Yes | No | No | NOT VERIFIED |
| [Analytics and institute dashboard](#analytics-and-institute-dashboard) | Yes | Yes | No | Yes, no flag | Yes (INFERRED) |
| [Audit log](#audit-log) | Yes | Yes | No | Yes, no flag | Yes (INFERRED) |
| [AI limits and platform operations](#ai-limits-and-platform-operations) | Yes | Yes | Health and version only | Mixed | NOT VERIFIED |
| [Public website and contact](#public-website-and-contact) | Yes | Yes | **Pages load** | Yes, no flag | Yes |

## 3. Flags that are easy to misread

**REPO**

- **`AI_MOCK_INTERVIEW_TENANT_IDS`: an empty list means every institute** once `AI_MOCK_INTERVIEW_ENABLED` is on. For all other
  institute lists, empty means nobody.
- `PASSWORD_MANAGEMENT_ENABLED`, `INSTITUTE_ADMIN_ENABLED` and `INSTITUTE_REVIEW_ENABLED` have no institute list. They apply to all institutes at once.
- `NEXT_PUBLIC_…` flags are fixed when the frontend is built. Changing them needs a new build.
- Recruitment needs the Placement Hub. Voice, video, coding and company profiles need the main interview flags.
- On by default: `TENANT_ACTIVE_ENFORCEMENT_ENABLED`, `AI_CONSENT_REQUIRED`, `AI_CIRCUIT_ENABLED`.

## 4. Accounts and institute setup

### Sign-in and sessions

Login, session refresh, logout, student self-registration.

| | |
|---|---|
| Pages | `/login`, `/register`. Components: `components/account` |
| Backend | Routers: `auth` |
| Tables | `users`, `refresh_tokens`, `tenants` |
| Roles | Public: login, register. Signed in: everything else. |
| Flags and default | backend: `TENANT_ACTIVE_ENFORCEMENT_ENABLED`. No flag for sign-in itself. The deactivated-institute rule is **on** by default. |
| Depends on | PostgreSQL. Redis only shares rate limits. |
| Tests | backend: `test_auth`, `test_auth_refresh`, `test_csrf`, `test_tenant_active_ca01`, `test_rate_limit`; Postgres API: `test_auth_session`; browser: `csrf-browser.spec` |
| Staging | Login and logout confirmed by the owner, 2026-12-24. Refresh, registration and the 30-minute rule NOT VERIFIED. |
| Limits | No account lockout, no forgot-password e-mail, no session list. The login page has no clear message for a 429. |

### Password management (CA-03)

Change your own password; admin reset; forced change of a temporary password; 12-character minimum.

| | |
|---|---|
| Pages | `/dashboard/account/password`, `/dashboard/users`. Components: `components/account`, `components/admin` |
| Backend | Routers: `auth`, `admin` |
| Tables | `users`, `refresh_tokens`, `audit_logs` |
| Roles | Any signed-in user: own password. Admin: reset within the institute. |
| Flags and default | backend: `PASSWORD_MANAGEMENT_ENABLED`; frontend build: `NEXT_PUBLIC_PASSWORD_MANAGEMENT_ENABLED`. Off. No institute list: it applies to everyone. |
| Depends on | PostgreSQL |
| Tests | backend: `test_password_management`, `test_password_session_race`; Postgres API: `test_password_session_lock_pg`; frontend unit: `passwordManagement.test` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | While off, the minimum is 6 characters. `backend/scripts/reset_password.py` does not end open sessions. |

### Users, approval and departments

Create users, import them from CSV, approve student sign-ups, set roles, status and section; manage departments and sections; invite staff.

| | |
|---|---|
| Pages | `/dashboard/users`, `/dashboard/departments`, `/accept-invite`. Components: `components/admin` |
| Backend | Routers: `admin`, `people`, `tenants` |
| Tables | `users`, `departments`, `sections`, `tenant_invites`, `audit_logs` |
| Roles | Admin. Staff invitations: admin and TPO. People list: teacher, TPO, admin. |
| Flags and default | No flag. |
| Depends on | PostgreSQL |
| Tests | backend: `test_student_approval`, `test_users_tenant_isolation`, `test_invite_token_hashing`; Postgres API: `test_student_approval_pg`, `test_core_flows`, `test_remaining_features` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | Departments and sections show at most 200 rows. Searchable, paged users need the Oversight flag. |

### Institute administration (CA-04)

Institute profile, academic years and terms, batches, subject and faculty mapping, enrolment, student promotion, user corrections, reports.

| | |
|---|---|
| Pages | `/dashboard/institute-admin`. Components: `components/institute-admin` |
| Backend | Routers: `institute_admin`. Services: `institute_admin` |
| Tables | `institute_profiles`, `academic_years`, `academic_terms`, `batches`, `faculty_subject_assignments`, `faculty_section_assignments`, `student_enrollments`, `student_progression_runs` |
| Roles | Admin (42 of 48 operations). Teacher and TPO: a few read routes. |
| Flags and default | backend: `INSTITUTE_ADMIN_ENABLED`; frontend build: `NEXT_PUBLIC_INSTITUTE_ADMIN_ENABLED`. Off. No institute list. |
| Depends on | PostgreSQL |
| Tests | backend: `test_institute_admin`; Postgres API: `test_institute_admin_pg`; frontend unit: `instituteAdmin.test`; browser: `institute-admin.spec` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | A wrong promotion cannot be undone in the interface. Old list pages still show archived departments and sections. |

### Institute onboarding and CampusAI operator

Institutes apply; a CampusAI operator approves, rejects, asks for information, and can deactivate or reactivate an institute. While off, public signup creates an institute directly.

| | |
|---|---|
| Pages | `/create-institution`, `/create-institution/status`, `/dashboard/platform`. Components: `components/onboarding` |
| Backend | Routers: `institute_applications`, `tenants`. Services: `institute_onboarding` |
| Tables | `institute_applications`, `institute_application_events`, `platform_operators`, `tenants`, `tenant_invites`, `leads` |
| Roles | Applicant: public, with a private status code. Operator: an admin-role account listed in `platform_operators`. Everyone else gets 404. |
| Flags and default | backend: `INSTITUTE_REVIEW_ENABLED`. Off. Read at runtime; no build flag and no institute list. |
| Depends on | PostgreSQL. Operators are added only with `backend/scripts/platform_operator.py`, using the owner role. |
| Tests | backend: `test_institute_onboarding`, `test_tenant_signup`; Postgres API: `test_milestone2_pg` |
| Staging | Workflow NOT VERIFIED. INFERRED: the flag was off on 2026-12-24, because 3 routes answered 404 and this is the only router that checks its flag before sign-in. |
| Limits | **Public signup stays open while the flag is off.** Create an operator before switching it on. No e-mail: links are passed on by hand. |

## 5. Teaching and class life

### Academics and gradebook

Subjects, marks, grade average, student results.

| | |
|---|---|
| Pages | `/dashboard/academics`, `/dashboard/gradebook` |
| Backend | Routers: `academics`. Services: `classroom` |
| Tables | `subjects`, `results` |
| Roles | Teacher: create and enter marks. Student: own results. Page access: student for academics, teacher for gradebook. |
| Flags and default | No flag. The publish workflow comes with the Classroom module. |
| Depends on | PostgreSQL |
| Tests | Postgres API: `test_remaining_features`; backend: `test_classroom`; browser: `ui-remediation-batch1.spec` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | The old gradebook page shows at most 50 rows. |

### Attendance

Mark a section, view and correct records, own percentage. Approved leave or duty is taken into account.

| | |
|---|---|
| Pages | `/dashboard/attendance` |
| Backend | Routers: `attendance`. Services: `classroom` |
| Tables | `attendance_records`, `attendance_corrections`, `leave_requests` |
| Roles | Teacher and admin: any section of their own institute (owner decision). Student: own records. |
| Flags and default | No flag. Corrections with history need the Classroom flag. |
| Depends on | PostgreSQL |
| Tests | Postgres API: `test_core_flows`, `test_cross_tenant_sections`; backend: `test_section_tenant_scope`, `test_milestone2_foundations`, `test_classroom` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | One record per student per **day**, not per lecture. The old page shows at most 50 rows. |

### Face attendance

Match a class photo with enrolled faces.

| | |
|---|---|
| Pages | `/dashboard/face`, `/dashboard/face-enroll`, `/dashboard/face-attendance`. Components: `components/face` |
| Backend | Routers: `face`, `attendance` |
| Tables | `face_enrollments`, `attendance_records` |
| Roles | Teacher and admin. TPO may read the enrolment status. |
| Flags and default | worker: `FACE_ENABLED`; frontend build: `NEXT_PUBLIC_FACE_ENABLED`. Off. **The worker refuses to start in production with it on.** |
| Depends on | AI worker, Qdrant collection `student_faces` |
| Tests | Postgres API: `test_recruiter_face_authz`; worker: `test_face_config`, `test_face_tenant_filter`, `test_face_qdrant_server` |
| Staging | Face routes were off in November. The `student_faces` collection does not exist (2026-12-25). |
| Limits | No consent, retention or legal review. `/dashboard/face` is a demo page without a menu entry. |

### Assignments

Set, submit and grade assignments. A graded submission is locked.

| | |
|---|---|
| Pages | `/dashboard/assignments`. Components: `components/assignments` |
| Backend | Routers: `assignments`. Services: `classroom`, `notifications` |
| Tables | `assignments`, `submissions` |
| Roles | Teacher and admin: create, grade. Student: submit own work. |
| Flags and default | No flag. Deadlines, attachments and revisions need the Classroom flag. |
| Depends on | PostgreSQL. Submissions are links or text. |
| Tests | Postgres API: `test_core_flows`, `test_cross_tenant_parent_ids`; backend: `test_classroom`, `test_milestone2_foundations` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | Without the Classroom flag, a deadline is shown but not enforced. |

### Teaching and classroom (CA-05)

Teacher workspace limited to assigned sections: attendance correction, deadlines, file attachments, grade history, result publication.

| | |
|---|---|
| Pages | `/dashboard/classroom`. Components: `components/classroom` |
| Backend | Routers: `classroom`. Services: `classroom` |
| Tables | `attendance_corrections`, `submission_revisions`, `submission_attachments`, `grade_events`, `result_events`, `faculty_section_assignments` |
| Roles | Teacher: assigned sections (attendance: any section of the institute). Admin: institute. Student: own submissions and files. |
| Flags and default | backend: `TEACHING_CLASSROOM_ENABLED`, `TEACHING_CLASSROOM_TENANT_IDS`; frontend build: `NEXT_PUBLIC_TEACHING_CLASSROOM_ENABLED`. Off; an empty institute list means nobody. |
| Depends on | Storage for attachments |
| Tests | backend: `test_classroom`, `test_classroom_storage_live`; Postgres API: `test_classroom_pg`; frontend unit: `classroom.test`; browser: `classroom.spec` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | Check the faculty mapping before switching it on. Attachments were tested only on a local Storage server. |

### Timetable

Weekly timetable per section and per teacher.

| | |
|---|---|
| Pages | `/dashboard/timetable`. Components: `components/timetable` |
| Backend | Routers: `timetable`. Services: `classroom` |
| Tables | `timetable_entries` |
| Roles | Teacher and admin: edit; a teacher deletes only own entries. Student: own section. |
| Flags and default | No flag. |
| Depends on | PostgreSQL |
| Tests | Postgres API: `test_campus_features` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | The entry repeats every week; one-date changes need Smart Timetable. |

### Smart Timetable

Find a substitute for one lecture on one date. Every eligible, free teacher is asked; the first to accept takes it.

| | |
|---|---|
| Pages | `/dashboard/timetable`. Components: `components/timetable` |
| Backend | Routers: `lecture_adjustments`. Services: `lecture_adjustment` |
| Tables | `lecture_adjustments`, `lecture_adjustment_offers`, `lecture_adjustment_events` |
| Roles | Teacher: request, accept, reject, cancel. Admin: history. |
| Flags and default | backend: `SMART_TIMETABLE_ENABLED`, `SMART_TIMETABLE_TENANT_IDS`; frontend build: `NEXT_PUBLIC_SMART_TIMETABLE_ENABLED`. Off; an empty list means nobody. |
| Depends on | PostgreSQL; subject mapping from Institute administration |
| Tests | backend: `test_lecture_adjustments`; Postgres API: `test_milestone2_pg`; frontend unit: `lectureAdjustments.test` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | No ranking rule. Teacher leave is not known to the system. In-app messages only. |

### Study material and doubts

Share notes, links and files with a section. Ask, answer, vote and accept answers.

| | |
|---|---|
| Pages | `/dashboard/study-hub`, `/dashboard/doubts`. Components: `components/studyhub`, `components/doubts` |
| Backend | Routers: `materials`, `doubts`. Services: `classroom`, `notifications` |
| Tables | `materials`, `doubts`, `doubt_answers`, `answer_votes` |
| Roles | Material: teacher and admin add, students of the section read. Doubts: section members and staff. |
| Flags and default | No flag. |
| Depends on | Storage for uploaded files |
| Tests | Postgres API: `test_campus_features`, `test_more_features`, `test_cross_tenant_sections` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | Teachers can open the doubts of any section in their institute (CA-06 S5). |

### Leave and on-duty requests

Students apply; staff decide, or record duty for many students at once.

| | |
|---|---|
| Pages | `/dashboard/leave`. Components: `components/leaveod` |
| Backend | Routers: `leaveod`. Services: `classroom`, `notifications`, `oversight` |
| Tables | `leave_requests` |
| Roles | Student: apply, cancel. Teacher and admin: decide. |
| Flags and default | No flag. |
| Depends on | Storage for proof files |
| Tests | Postgres API: `test_campus_features`; backend: `test_classroom`, `test_oversight_ca10` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | Two identical requests sent at the same moment are both saved. No leave module for teachers. |

### Announcements, calendar and notifications

Institute, batch or section announcements; holidays and events; in-app messages.

| | |
|---|---|
| Pages | `/dashboard/announcements`, `/dashboard/calendar`. Components: `components/notifications` |
| Backend | Routers: `announcements`, `calendar_events`, `notifications`. Services: `notifications` |
| Tables | `announcements`, `calendar_events`, `notifications` |
| Roles | Admin creates announcements and events. Teachers can post to a section with the Classroom flag. Everyone reads what is addressed to them. |
| Flags and default | No flag. |
| Depends on | PostgreSQL |
| Tests | backend: `test_notifications`; Postgres API: `test_campus_features`, `test_remaining_features` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | In-app only: no e-mail, SMS or push, and no scheduling. |

## 6. Student record

### Skills, projects, activities and internships

Students claim evidence; staff verify it. Skills and projects also get an advisory AI score.

| | |
|---|---|
| Pages | `/dashboard/skills`, `/dashboard/projects`, `/dashboard/eca`, `/dashboard/internships`, `/dashboard/verify`. Components: `components/ai-consent` |
| Backend | Routers: `skills`, `projects`, `eca`, `internship`. Services: `oversight` |
| Tables | `skills`, `projects`, `project_members`, `extracurriculars`, `internships` |
| Roles | Student: own claims. Teacher: decide on all four. TPO: decide on activities and internships only. |
| Flags and default | backend: `AI_CONSENT_REQUIRED`. No feature flag. AI consent is **on**. |
| Depends on | AI worker for scores; job queue or web process; Storage for proofs |
| Tests | backend: `test_moat`, `test_milestone2_foundations`; Postgres API: `test_core_flows`, `test_more_features`, `test_remaining_features` |
| Staging | One synthetic AI score ran in November on an older build. Signed-in use NOT VERIFIED on the current build. |
| Limits | Without Redis, a score is lost if the server restarts; the teacher can still decide. |

### Student experience (CA-06)

Student home, academic progress, portfolio, reminders, résumé PDF, export of own data.

| | |
|---|---|
| Pages | `/dashboard/student`. Components: `components/student` |
| Backend | Routers: `student_experience`. Services: `student_experience`, `resume_pdf`, `student_export` |
| Tables | `student_profiles` |
| Roles | Student only. |
| Flags and default | backend: `STUDENT_EXPERIENCE_ENABLED`, `STUDENT_EXPERIENCE_TENANT_IDS`; frontend build: `NEXT_PUBLIC_STUDENT_EXPERIENCE_ENABLED`. Off; an empty list means nobody. |
| Depends on | PostgreSQL; Storage to open files |
| Tests | backend: `test_student_experience`; Postgres API: `test_student_experience_pg`; frontend unit: `studentExperience.test`; browser: `student-experience.spec` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | Reminders appear only in the app. PDFs cannot print Hindi or other Indic scripts. |

### Files

Signed upload and download addresses for private files.

| | |
|---|---|
| Pages | No page of its own; used by other modules |
| Backend | Routers: `files`. Services: `classroom` |
| Tables | `skills`, `extracurriculars`, `internships`, `leave_requests`, `submissions`, `materials`, `resumes` |
| Roles | Any signed-in user may ask for an upload; only students for résumés. Download needs the right to read the record that holds the file. |
| Flags and default | No flag. Answers 503 without the `SUPABASE_*` settings. |
| Depends on | Supabase Storage |
| Tests | backend: `test_files`; Postgres API: `test_policies_5r`, `test_policies_5s`; browser: `resume-file.spec` |
| Staging | A résumé upload worked in November. The bucket check of 2026-12-25 failed; the current state is NOT VERIFIED. |
| Limits | The 25 MB limit trusts the size the browser declares; the bucket needs its own limit. |

## 7. Placement and recruitment

### Placement drives and offers

Create drives, check eligibility, apply, follow applications, answer offers.

| | |
|---|---|
| Pages | `/dashboard/drives`, `/dashboard/drives/[id]`, `/dashboard/applications`, `/dashboard/placements`, `/dashboard/offers`, `/dashboard/placement-analytics`. Components: `components/applications`, `components/offers`, `components/placement-analytics` |
| Backend | Routers: `placement`, `placement_analytics`, `recruiters`. Services: `placement_management`, `notifications` |
| Tables | `drives`, `applications`, `offers` |
| Roles | TPO: manage. Admin: read drives and analytics. Student: apply, answer. Recruiters are refused here. |
| Flags and default | No flag. |
| Depends on | PostgreSQL |
| Tests | Postgres API: `test_placement_recruiter_flows`, `test_core_flows`; backend: `test_tenant_isolation`; frontend unit: `legacyApplicationActions.test` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | The expiry date of an offer is stored but not enforced unless Recruitment is on. Overlaps with the Placement Hub. |

### Recruiter access

Invite companies; recruiters see shared candidates, decide and send offers.

| | |
|---|---|
| Pages | `/dashboard/recruiters`, `/dashboard/recruiter-candidates`, `/dashboard/recruiter-offers`, `/recruiter/accept-invite`. Components: `components/recruiter`, `components/recruiters-admin` |
| Backend | Routers: `recruiters`. Services: `placement_management`, `placement_recruitment` |
| Tables | `recruiters`, `recruiter_users`, `recruiter_invites`, `offers` |
| Roles | TPO and admin: invite, link to a drive. Recruiter: own company's candidates and offers. |
| Flags and default | No flag. |
| Depends on | PostgreSQL |
| Tests | Postgres API: `test_recruiter_tenancy`, `test_recruiter_face_authz`, `test_placement_recruiter_flows`; browser: `recruiter-invite-and-offers.spec` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | A recruiter can be suspended only through the Recruitment module. |

### Placement Hub

Placement profiles, detailed eligibility, bulk status changes, withdrawal, import, campaigns, dashboards, export.

| | |
|---|---|
| Pages | `/dashboard/placement-hub`, `/dashboard/placement-hub/drives`, `/dashboard/placement-hub/drives/[id]`, `/dashboard/placement-hub/students`, `/dashboard/placement-hub/import`, `/dashboard/placement-hub/campaigns`, `/dashboard/placement-hub/analytics`, `/dashboard/placement-hub/opportunities/[id]`. Components: `components/placement-hub` |
| Backend | Routers: `placement_management`, `placement_campaigns`, `placement_insights`. Services: `placement_management`, `placement_import`, `placement_campaigns`, `placement_insights` |
| Tables | `student_placement_profiles`, `placement_drive_settings`, `placement_drive_departments`, `placement_application_events`, `placement_campaigns`, `placement_campaign_students` |
| Roles | TPO: full. Admin: most staff views. Teacher: campaigns. Student: opportunities, own data. Recruiter: refused. |
| Flags and default | backend: `PLACEMENT_MANAGEMENT_ENABLED`, `PLACEMENT_MANAGEMENT_TENANT_IDS`; frontend build: `NEXT_PUBLIC_PLACEMENT_MANAGEMENT_ENABLED`. Off; an empty list means nobody. |
| Depends on | PostgreSQL |
| Tests | backend: `test_placement_management`, `test_placement_management_92`, `test_placement_campaigns_insights`, `test_placement_review_fixes`, `test_placement_management_rls_postgres`; Postgres API: `test_placement_offer_withdraw_lock_pg`; frontend unit: `placementHub.test` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | The older placement pages still exist next to it, with a second eligibility rule set. |

### Recruitment (CA-07)

Verified companies, interview rounds, offers with expiry, placement records, reports; read-only access for HOD and principal.

| | |
|---|---|
| Pages | `/dashboard/placement-recruitment`. Components: `components/placement-recruitment` |
| Backend | Routers: `placement_recruitment`. Services: `placement_recruitment` |
| Tables | `placement_company_profiles`, `placement_recruiter_contacts`, `placement_drive_details`, `placement_application_snapshots`, `placement_rounds`, `placement_round_candidates`, `placement_activity_events`, `placement_records`, `placement_notification_log`, `placement_offer_upgrades`, `placement_department_viewers`, `placement_principal_viewers` |
| Roles | TPO and admin: manage (55 of 70 operations). Student and recruiter: own side. HOD and principal: teacher accounts with a grant. |
| Flags and default | backend: `PLACEMENT_RECRUITMENT_ENABLED`, `PLACEMENT_RECRUITMENT_TENANT_IDS`; frontend build: `NEXT_PUBLIC_PLACEMENT_RECRUITMENT_ENABLED`. Off; an empty list means nobody. **Also needs the Placement Hub on.** |
| Depends on | PostgreSQL |
| Tests | backend: `test_placement_recruitment`, `test_placement_recruitment_corrections`; Postgres API: `test_placement_recruitment_pg`, `test_placement_recruitment_corrections_pg`; frontend unit: `placementRecruitment.test`; browser: `placement-recruitment.spec` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | No scheduler: offers expire when somebody opens them. Interviewers are plain names. Not load-tested. |

## 8. AI career tools

### AI mentor

Career chat based on verified skills and projects, attendance, grade average and general advice.

| | |
|---|---|
| Pages | `/dashboard/mentor`. Components: `components/ai-consent` |
| Backend | Routers: `mentor`, `ai_consent`. Services: `career_intelligence`, `ai_circuit` |
| Tables | `mentor_conversations`, `mentor_messages`, `career_ai_consents`, `ai_usage_events` |
| Roles | Page: student. The API accepts any signed-in user and returns only that user's conversations. |
| Flags and default | backend: `AI_CONSENT_REQUIRED`, `AI_GOVERNANCE_ENABLED`. No feature flag. Consent **on**; AI limits off in code but required in production. |
| Depends on | AI worker, LLM provider, Qdrant `career_kb` |
| Tests | backend: `test_mentor_memory`, `test_ai_governance`, `test_milestone2_foundations`; frontend unit: `aiConsent.test` |
| Staging | One question was answered in November on an older build. `career_kb` exists. Current build NOT VERIFIED. |
| Limits | The first question after a sleep can be slow. Provider terms and AI notice wording are not approved. |

### Résumé builder and ATS score

Draft a résumé from CampusAI records, keep versions, compare with a job description.

| | |
|---|---|
| Pages | `/dashboard/resume`. Components: `components/ai-consent` |
| Backend | Routers: `resume`. Services: `career_intelligence`, `ai_governance` |
| Tables | `resumes` |
| Roles | Page: student. Versions and files are visible to their owner only. |
| Flags and default | backend: `AI_CONSENT_REQUIRED`, `AI_GOVERNANCE_ENABLED`. Same as the mentor. |
| Depends on | AI worker, LLM provider, Storage for the PDF |
| Tests | Postgres API: `test_policies_5s`; backend: `test_ai_governance`, `test_milestone2_foundations`; browser: `resume-file.spec` |
| Staging | One résumé was generated in November on an older build. Current build NOT VERIFIED. |
| Limits | Pasted résumé text can raise the ATS score unfairly (CA-08 R24). |

### Career intelligence (CA-08)

Institute documents, mentor answers with sources, readiness, skill gaps, roadmaps, structured résumés, ATS analysis.

| | |
|---|---|
| Pages | `/dashboard/career`, `/dashboard/career-knowledge`. Components: `components/career` |
| Backend | Routers: `career_intelligence`. Services: `career_intelligence`, `career_rag`, `career_documents`, `career_resume`, `career_ats`, `career_skills`, `career_verify` |
| Tables | `career_ai_consents`, `career_knowledge_documents`, `career_knowledge_chunks`, `career_message_annotations`, `career_resume_drafts`, `career_ats_analyses`, `career_proof_assessments`, `career_roadmaps` |
| Roles | Student: own career tools. Admin and TPO: institute documents. |
| Flags and default | backend: `AI_CAREER_INTELLIGENCE_ENABLED`, `AI_CAREER_INTELLIGENCE_TENANT_IDS`; worker: `CAREER_INTELLIGENCE_ENABLED`; frontend build: `NEXT_PUBLIC_AI_CAREER_INTELLIGENCE_ENABLED`. Off in backend, worker and frontend; an empty list means nobody. |
| Depends on | AI worker, LLM provider, Qdrant, job queue; Storage optional |
| Tests | backend: `test_career_intelligence`, `test_career_units`; Postgres API: `test_career_intelligence_pg`; worker: `test_career_kb`; frontend unit: `careerIntelligence.test`; browser: `career-intelligence.spec` |
| Staging | Its Qdrant collection does not exist (2026-12-25). Workflow NOT VERIFIED. |
| Limits | Scanned PDFs cannot be read. Checks reduce invented answers but do not remove them. Live test only with Groq, locally. |

## 9. AI mock interview

### Text and voice interview

HR and technical practice interview, report and history. Voice uses the browser's speech tools; the server receives text only.

| | |
|---|---|
| Pages | `/dashboard/mock-interview`. Components: `components/mock-interview` |
| Backend | Routers: `mock_interview`. Services: `mock_interview`, `mock_interview_ai`, `mock_interview_report`, `mock_interview_consent` |
| Tables | `mock_interview_sessions`, `mock_interview_turns`, `mock_interview_reports`, `mock_interview_consents` |
| Roles | Student. Staff can read only the status route. |
| Flags and default | backend: `AI_MOCK_INTERVIEW_ENABLED`, `AI_MOCK_INTERVIEW_TENANT_IDS`, `AI_MOCK_INTERVIEW_VOICE_ENABLED`; worker: `MOCK_INTERVIEW_ENABLED`; frontend build: `NEXT_PUBLIC_MOCK_INTERVIEW_ENABLED`. Off. **Careful: once the main switch is on, an empty institute list means every institute.** |
| Depends on | AI worker, LLM provider |
| Tests | backend: `test_mock_interview_sessions`, `test_mock_interview_reports`, `test_mock_interview_flags`, `test_mock_interview_voice`, `test_mock_interview_consent`; Postgres API: `test_mock_interview_pg`; worker: `test_interview_engine`; browser: `mock-interview.spec` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | Never run with a live provider. Voice not tested on real devices or with Hindi speech. |

### Video interview

Camera preview during the interview. Video stays in the browser: no recording, upload or storage.

| | |
|---|---|
| Pages | `/dashboard/mock-interview`. Components: `components/mock-interview` |
| Backend | Routers: `mock_interview`. Services: `mock_interview` |
| Tables | `mock_interview_sessions` |
| Roles | Student. |
| Flags and default | backend: `AI_MOCK_INTERVIEW_VIDEO_ENABLED`, `AI_MOCK_INTERVIEW_VIDEO_TENANT_IDS`; frontend build: `NEXT_PUBLIC_MOCK_INTERVIEW_VIDEO_ENABLED`. Off; an empty video list means nobody. Needs the main interview flags. |
| Depends on | Browser camera |
| Tests | backend: `test_mock_interview_video`; frontend unit: `cameraMedia.test`, `videoInterviewFlow.test`, `videoPrivacyGuards.test` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | Tested only with a simulated camera. |

### Coding round

Coding problems with AI hints and feedback. Code is read, never executed, and gets no score.

| | |
|---|---|
| Pages | `/dashboard/mock-interview`. Components: `components/mock-interview` |
| Backend | Routers: `mock_interview_coding`. Services: `mock_interview_coding`, `mock_interview_coding_ai`, `mock_interview_coding_report`, `mock_interview_coding_guards`, `coding_bank` |
| Tables | `mock_interview_code_submissions`, `mock_interview_code_attempts`, `mock_interview_code_reviews` |
| Roles | Student. |
| Flags and default | backend: `AI_MOCK_INTERVIEW_CODING_ENABLED`, `AI_MOCK_INTERVIEW_CODING_TENANT_IDS`, `AI_MOCK_INTERVIEW_CODING_AI_ENABLED`; worker: `MOCK_INTERVIEW_CODING_ENABLED`; frontend build: `NEXT_PUBLIC_MOCK_INTERVIEW_CODING_ENABLED`. Off; an empty coding list means nobody. Needs the main interview flags. |
| Depends on | AI worker for hints and feedback |
| Tests | backend: `test_mock_interview_coding_sessions`, `test_mock_interview_coding_ai`, `test_mock_interview_coding_flags`; Postgres API: `test_mock_interview_coding_pg`; worker: `test_interview_coding`; frontend unit: `codingRound.test` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | All 24 problems are drafts, and production serves none. `code-runner/` is not connected; gates G2–G5 are open. |

### Company profiles and interview operations

Company context for questions; usage, limits and controls for the institute.

| | |
|---|---|
| Pages | `/dashboard/interview-company-profiles`, `/dashboard/interview-operations`. Components: `components/interview-company-profiles`, `components/interview-operations` |
| Backend | Routers: `mock_interview_company`, `mock_interview_admin`. Services: `mock_interview_company`, `mock_interview_policy`, `mock_interview_usage`, `role_templates` |
| Tables | `mock_interview_company_profiles`, `ai_feature_controls`, `ai_usage_events` |
| Roles | Admin and TPO: view and manage profiles. Only an admin changes interview controls. Student: published profiles. |
| Flags and default | backend: `AI_MOCK_INTERVIEW_COMPANY_ENABLED`, `AI_MOCK_INTERVIEW_OPS_ENABLED`; worker: `MOCK_INTERVIEW_COMPANY_ENABLED`; frontend build: `NEXT_PUBLIC_MOCK_INTERVIEW_OPS_ENABLED`. Off. Both need the main interview switch and its institute list. |
| Depends on | AI worker for job-description skills |
| Tests | backend: `test_mock_interview_company`, `test_mock_interview_admin`, `test_mock_interview_quotas`; Postgres API: `test_mock_interview_ops_pg`; worker: `test_interview_company`; frontend unit: `companyProfiles.test`, `interviewOperations.test` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | Cost is shown only if a price table is configured. |

## 10. Oversight and operations

### Oversight and reports (CA-10)

Read-only HOD and principal dashboards, reports, exports, audit search, limits for heavy requests.

| | |
|---|---|
| Pages | `/dashboard/oversight`. Components: `components/oversight` |
| Backend | Routers: `oversight`. Services: `oversight` |
| Tables | `oversight_principal_grants`, `oversight_department_grants` |
| Roles | Admin: whole institute, grants, audit. HOD and principal: **teacher accounts with a grant**, not separate roles. |
| Flags and default | backend: `ANALYTICS_COMMUNICATION_ENABLED`, `ANALYTICS_COMMUNICATION_TENANT_IDS`; frontend build: `NEXT_PUBLIC_ANALYTICS_COMMUNICATION_ENABLED`. Off; an empty list means nobody. |
| Depends on | PostgreSQL; Redis shares the limits between processes |
| Tests | backend: `test_oversight_ca10`, `test_oversight_rls_postgres`; Postgres API: `test_oversight_pg`; frontend unit: `oversight.test`; browser: `oversight.spec` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | Not load-tested. The limits are not tuned on real use. |

### Analytics and institute dashboard

Section risk view, own risk view, institute summary.

| | |
|---|---|
| Pages | `/dashboard/analytics`, `/dashboard/institute`. Components: `components/analytics`, `components/institute` |
| Backend | Routers: `analytics`, `institute`. Services: `oversight` |
| Tables | `attendance_records`, `results`, `submissions` |
| Roles | Teacher, TPO, admin: sections. Student: own view. Institute summary: admin. |
| Flags and default | No flag. |
| Depends on | PostgreSQL |
| Tests | backend: `test_analytics`; Postgres API: `test_ca01_tenant_security_pg`, `test_remaining_features` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | The page shows different things per role. The old summary runs queries section by section. |

### Audit log

Who changed what in the institute.

| | |
|---|---|
| Pages | `/dashboard/audit` |
| Backend | Routers: `audit` |
| Tables | `audit_logs` |
| Roles | Admin. |
| Flags and default | No flag. Search and export are part of Oversight. |
| Depends on | PostgreSQL |
| Tests | Postgres API: `test_campus_features`, `test_more_features`; backend: `test_oversight_ca10` |
| Staging | Signed-in use NOT VERIFIED |
| Limits | Not every action is recorded. The database does not stop `app_user` from changing entries. |

### AI limits and platform operations

Kill switches, daily limits, usage ledger, circuit breaker, health checks, metrics, browser error reports.

| | |
|---|---|
| Pages | No page. Components: `components/observability` |
| Backend | Routers: `client_errors`. Services: `ai_governance`, `ai_circuit`, `ai_usage`, `ai_pricing` |
| Tables | `ai_usage_events`, `ai_platform_usage_daily` |
| Roles | Set by server settings; there is no page. Health routes are public behind the staging gate. |
| Flags and default | backend: `AI_GOVERNANCE_ENABLED`, `AI_KILL_SWITCH`, `AI_DISABLED_FEATURES`, `AI_CIRCUIT_ENABLED`, `CLIENT_ERROR_REPORTING_ENABLED`; frontend build: `NEXT_PUBLIC_CLIENT_ERROR_REPORTING_ENABLED`. Limits off in code, required in production. Kill switches empty. Circuit breaker **on**. Error reports off. |
| Depends on | PostgreSQL; Redis optional |
| Tests | backend: `test_ai_governance`, `test_ai_circuit`, `test_ai_usage_ledger`, `test_monitoring_phase10`, `test_health`; Postgres API: `test_ai_governance_pg`; frontend unit: `clientErrors.test` |
| Staging | `/health/ready` 200 and `/version` confirmed by the owner, 2026-12-25. INFERRED: AI limits are on, because a production-mode backend cannot start without them. |
| Limits | Limits are not based on verified provider limits. Readiness does not check the AI worker. |

### Public website and contact

Landing pages, prices, contact and feedback forms.

| | |
|---|---|
| Pages | `/`, `/contact`, `/pricing`, `/features/[slug]`, `/for-students`, `/for-teachers`, `/for-tpos`, `/for-admins`. Components: `components/landing` |
| Backend | Routers: `leads` |
| Tables | `leads`, `feedback` |
| Roles | Public. Admin routes list messages; an operator reads new messages on `/dashboard/platform`. |
| Flags and default | No flag. |
| Depends on | PostgreSQL |
| Tests | frontend unit: `landingPage.test`; browser: `landing.spec`; Postgres API: `test_remaining_features`; backend: `test_tenant_isolation` |
| Staging | 16 public pages loaded in the signed-out check, 2026-12-24. Sending a form NOT VERIFIED. |
| Limits | No billing behind the prices. No privacy notice or terms yet. The institute admin routes for messages have no page. |

## 11. Unfinished across several modules

| Gap | Affects |
|---|---|
| No e-mail provider and no scheduler | Reminders, invitations, offer expiry, forgot-password, alerts |
| Signed-in workflows not tested on staging | Every module |
| Isolation between two institutes not tested on staging | Every module; see [DATABASE.md](DATABASE.md#5-institute-isolation) |
| Storage bucket not verified on staging | Files, résumés, proofs, classroom attachments, institute documents |
| No live AI check on the current staging build | Mentor, résumé, ATS, scoring, career intelligence, interviews |
| Old and new placement pages side by side | Placement drives, Placement Hub, Recruitment |
| Not tested on real devices | Voice and video interviews |

Not a module: `code-runner/` is a separate project for running student code. It is not connected and must stay off until its security gates pass.

## 12. Open questions

| Question | How to settle it |
|---|---|
| Which flags and institute lists are set on Render? | Owner reads setting names and values on the host |
| Which `NEXT_PUBLIC_…` flags were used for the current Vercel build? | Owner checks the build settings |
| Which features should the first institute receive? | Owner decision, then set flags and lists to match |
| Do the main workflows work for each role on staging? | Signed-in test with synthetic accounts in two institutes |
