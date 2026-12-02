"""Shared enums used across Campus AI ORM models."""

import enum


class UserRole(str, enum.Enum):
    """The core roles in Campus AI (drives RBAC across the product)."""

    student = "student"
    teacher = "teacher"
    tpo = "tpo"
    admin = "admin"
    # External-facing role: recruiters from companies that hire via the portal.
    recruiter = "recruiter"


class AttendanceStatus(str, enum.Enum):
    """Possible states when marking a student for a given day."""

    present = "present"
    absent = "absent"
    late = "late"


class SkillStatus(str, enum.Enum):
    """Shared verification lifecycle for proof-backed achievements.

    Used by both `skills` and `project_members` (the anti-fraud moat):
      pending  -> claimed, awaiting mentor review
      verified -> mentor confirmed the proof; counts toward resume/eligibility
      flagged  -> mentor rejected/doubted the proof; does NOT count
    """

    pending = "pending"
    verified = "verified"
    flagged = "flagged"


class ApplicationStatus(str, enum.Enum):
    """Lifecycle of a student's application to a placement drive.

      applied     -> student applied (was eligible at apply time)
      shortlisted -> TPO shortlisted the candidate for the next round
      selected    -> candidate was selected/placed
      rejected    -> TPO rejected the application
      withdrawn   -> the student withdrew (Phase 9.2, decision P9-D8; only
                     from applied/shortlisted, final; only reachable through
                     the placement-management withdraw route)
    """

    applied = "applied"
    shortlisted = "shortlisted"
    selected = "selected"
    rejected = "rejected"
    withdrawn = "withdrawn"


class RecruiterDecision(str, enum.Enum):
    """A recruiter's NON-binding assessment of a candidate they can see.

    The TPO still owns the official `ApplicationStatus`; this is the company's
    signal back to the TPO (and the natural precursor to extending an offer):
      pending    -> recruiter hasn't acted yet (default)
      interested -> wants to move forward (likely to make an offer)
      on_hold    -> keeping the candidate in consideration for now
      rejected   -> not interested (the recruiter's own view, not the TPO's)
    """

    pending = "pending"
    interested = "interested"
    on_hold = "on_hold"
    rejected = "rejected"


class OfferStatus(str, enum.Enum):
    """Lifecycle of a formal offer a recruiter extends to a candidate.

      extended  -> recruiter made the offer; awaiting the student's response
      accepted  -> student accepted the offer
      declined  -> student declined the offer
      withdrawn -> recruiter pulled the offer back (only while still extended)
      expired   -> CA-07 (decision D6): the response deadline (`expires_on`,
                   inclusive, a calendar date in the institute's time zone)
                   passed while still extended. Only set while CA-07 is on; final.
      revoked   -> CA-07 correction round (Policy A/C): an ACCEPTED offer was
                   revoked by the TPO/admin (company revocation, student
                   reneging, or superseded by an approved upgrade). Final; the
                   placement record is cancelled, never deleted.
    """

    extended = "extended"
    accepted = "accepted"
    declined = "declined"
    withdrawn = "withdrawn"
    expired = "expired"
    revoked = "revoked"


class ECACategory(str, enum.Enum):
    """Buckets for extra-curricular activities (the 'well-rounded' picture)."""

    sports = "sports"
    cultural = "cultural"
    technical = "technical"
    volunteering = "volunteering"
    leadership = "leadership"
    other = "other"


class InternshipType(str, enum.Enum):
    """Kind of verifiable work-experience entry a student can log."""

    internship = "internship"
    ojt = "ojt"
    apprenticeship = "apprenticeship"
    training = "training"
    other = "other"


class SubmissionStatus(str, enum.Enum):
    """Lifecycle of a student's submission to an assignment.

      submitted -> student turned it in (CA-05: a graded one is locked; see
                   submissions.resubmission_allowed / submission_revisions)
      graded    -> teacher assigned marks + (optional) feedback
    """

    submitted = "submitted"
    graded = "graded"


class MaterialCategory(str, enum.Enum):
    """How a Study Hub material is classified (for browsing/filtering)."""

    notes = "notes"
    slides = "slides"
    video = "video"
    link = "link"
    other = "other"


class DoubtStatus(str, enum.Enum):
    """Lifecycle of a question in the doubt forum.

      open     -> awaiting a satisfactory answer
      resolved -> the asker (or staff) accepted an answer as the solution
    """

    open = "open"
    resolved = "resolved"


class LeaveRequestType(str, enum.Enum):
    """Two kinds of planned absence, with different attendance impact.

    leave -> a personal absence (medical / personal / emergency). Counts
             against attendance unless explicitly excused.
    od    -> "on duty": the student is away on OFFICIAL college work (fest,
             hackathon, sports, paper presentation, NSS/NCC, industrial visit,
             placement interview, ...). Approved OD is condoned, so it must NOT
             pull the student's attendance percentage down.
    """

    leave = "leave"
    od = "od"


class LeaveStatus(str, enum.Enum):
    """Lifecycle of a leave/OD request (human-in-the-loop approval)."""

    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    cancelled = "cancelled"


class RecruiterStatus(str, enum.Enum):
    """Lifecycle of a recruiting company in the placement portal."""

    pending = "pending"      # invited, awaiting first HR login
    active = "active"        # at least one HR has accepted & can log in
    suspended = "suspended"  # access revoked by the TPO


class InviteStatus(str, enum.Enum):
    """Lifecycle of a single-use recruiter invitation token."""

    pending = "pending"
    accepted = "accepted"
    revoked = "revoked"
    expired = "expired"


class NotificationType(str, enum.Enum):
    """Machine categories for in-app notifications.

    Stored as a short plain string on the model (not a DB Enum) so new event
    types need no migration - mirrors announcements.audience. These constants
    keep the event-site code typo-free.
    """

    announcement = "announcement"
    application_status = "application_status"
    # Phase 9.2/9.3 (placement management; plain strings, no migration).
    drive_published = "drive_published"
    campaign_assigned = "campaign_assigned"
    doubt_answer = "doubt_answer"
    submission_graded = "submission_graded"
    # CA-05 (plain strings, no migration).
    leave_decision = "leave_decision"
    results_published = "results_published"
    # CA-06 (plain strings, no migration; emitted only while CA-06 is on).
    assignment_published = "assignment_published"
    offer_extended = "offer_extended"
    # CA-07 (plain strings, no migration; emitted only while CA-07 is on).
    interview_scheduled = "interview_scheduled"
    interview_rescheduled = "interview_rescheduled"
    interview_cancelled = "interview_cancelled"
    round_result = "round_result"
    offer_expiring = "offer_expiring"
    offer_expired = "offer_expired"
    offer_response = "offer_response"
    placement_confirmed = "placement_confirmed"
    offer_revoked = "offer_revoked"
    offer_revocation_requested = "offer_revocation_requested"
    offer_upgrade_approved = "offer_upgrade_approved"
    # CA-10 (plain strings, no migration; emitted only while CA-10 is on).
    verification_decision = "verification_decision"
    leave_submitted = "leave_submitted"
    leave_cancelled = "leave_cancelled"
    registration_approved = "registration_approved"
    generic = "generic"
