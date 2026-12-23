"""Campus AI ORM models — split by domain.

All model classes & enums are re-exported here so `from app.models import X`
and `import app.models as models` keep working, and importing this package
registers every table on Base.metadata."""

from app.core.db import Base
from app.models.enums import (
    UserRole,
    AttendanceStatus,
    SkillStatus,
    ApplicationStatus,
    RecruiterDecision,
    OfferStatus,
    ECACategory,
    InternshipType,
    SubmissionStatus,
    MaterialCategory,
    DoubtStatus,
    LeaveRequestType,
    LeaveStatus,
    RecruiterStatus,
    InviteStatus,
    NotificationType,
)
from app.models.identity import (
    Tenant,
    User,
    TenantInvite,
    RefreshToken,
)
from app.models.academics import (
    Department,
    Section,
    AttendanceRecord,
    FaceEnrollment,
    Subject,
    Result,
)
from app.models.careers import (
    Skill,
    Project,
    ProjectMember,
    ExtraCurricular,
    Internship,
    Resume,
)
from app.models.placement import (
    Drive,
    Application,
    Offer,
    Recruiter,
    RecruiterUser,
    RecruiterInvite,
)
from app.models.engagement import (
    Announcement,
    CalendarEvent,
    Assignment,
    Submission,
    Material,
    Doubt,
    DoubtAnswer,
    AnswerVote,
)
from app.models.operations import (
    Lead,
    Feedback,
    AuditLog,
    TimetableEntry,
    LeaveRequest,
)
from app.models.mentor import (
    MentorConversation,
    MentorMessage,
)
from app.models.notifications import (
    Notification,
)
from app.models.mock_interview import (
    MockInterviewSession,
    MockInterviewTurn,
    MockInterviewReport,
    MockInterviewConsent,
)
from app.models.ai_operations import AIFeatureControl, AIPlatformUsageDaily, AIUsageEvent
from app.models.mock_interview_coding import (
    MockInterviewCodeAttempt,
    MockInterviewCodeSubmission,
    MockInterviewCodeReview,
)
from app.models.mock_interview_company import MockInterviewCompanyProfile
from app.models.placement_management import (
    PlacementApplicationEvent,
    PlacementDriveDepartment,
    PlacementDriveSettings,
    StudentPlacementProfile,
)
from app.models.placement_campaigns import PlacementCampaign, PlacementCampaignStudent

# CA-04 institute administration & academic structure.
from app.models.institute_admin import (
    InstituteProfile,
    AcademicYear,
    AcademicTerm,
    Batch,
    FacultySubjectAssignment,
    FacultySectionAssignment,
    StudentEnrollment,
    StudentProgressionRun,
)

# CA-05 teaching & classroom management (history / audit tables).
from app.models.classroom import (
    AttendanceCorrection,
    GradeEvent,
    ResultEvent,
    SubmissionAttachment,
    SubmissionRevision,
)

# CA-06 student experience (student-editable profile fields).
from app.models.student_experience import StudentProfile

# CA-07 placement & recruitment management.
from app.models.placement_recruitment import (
    PlacementActivityEvent,
    PlacementApplicationSnapshot,
    PlacementCompanyProfile,
    PlacementDepartmentViewer,
    PlacementOfferUpgrade,
    PlacementPrincipalViewer,
    PlacementDriveDetails,
    PlacementNotificationLog,
    PlacementRecord,
    PlacementRecruiterContact,
    PlacementRound,
    PlacementRoundCandidate,
)

# CA-08 AI career intelligence & RAG.
from app.models.career_intelligence import (
    CareerAIConsent,
    CareerATSAnalysis,
    CareerKnowledgeChunk,
    CareerKnowledgeDocument,
    CareerMessageAnnotation,
    CareerProofAssessment,
    CareerResumeDraft,
    CareerRoadmap,
)

# CA-10 read-only academic oversight grants (HOD / principal).
from app.models.oversight import OversightDepartmentGrant, OversightPrincipalGrant

# Milestone 2: reviewed institute onboarding and one-day lecture adjustments
from app.models.platform import InstituteApplication, InstituteApplicationEvent, PlatformOperator
from app.models.lecture_adjustment import (
    LectureAdjustment,
    LectureAdjustmentEvent,
    LectureAdjustmentOffer,
)

__all__ = [
    "Base",
    "UserRole",
    "AttendanceStatus",
    "SkillStatus",
    "ApplicationStatus",
    "RecruiterDecision",
    "OfferStatus",
    "ECACategory",
    "InternshipType",
    "SubmissionStatus",
    "MaterialCategory",
    "DoubtStatus",
    "LeaveRequestType",
    "LeaveStatus",
    "RecruiterStatus",
    "InviteStatus",
    "NotificationType",
    "Tenant",
    "User",
    "TenantInvite",
    "RefreshToken",
    "Department",
    "Section",
    "AttendanceRecord",
    "FaceEnrollment",
    "Subject",
    "Result",
    "Skill",
    "Project",
    "ProjectMember",
    "ExtraCurricular",
    "Internship",
    "Resume",
    "Drive",
    "Application",
    "Offer",
    "Recruiter",
    "RecruiterUser",
    "RecruiterInvite",
    "Announcement",
    "CalendarEvent",
    "Assignment",
    "Submission",
    "Material",
    "Doubt",
    "DoubtAnswer",
    "AnswerVote",
    "Lead",
    "Feedback",
    "AuditLog",
    "TimetableEntry",
    "LeaveRequest",
    "MentorConversation",
    "MentorMessage",
    "Notification",
    "MockInterviewSession",
    "MockInterviewTurn",
    "MockInterviewReport",
    "MockInterviewConsent",
    "MockInterviewCodeAttempt",
    "MockInterviewCodeSubmission",
    "MockInterviewCodeReview",
    "MockInterviewCompanyProfile",
    "AIUsageEvent",
    "AIPlatformUsageDaily",
    "AIFeatureControl",
    "StudentPlacementProfile",
    "PlacementCampaign",
    "PlacementCampaignStudent",
    "PlacementDriveSettings",
    "PlacementDriveDepartment",
    "PlacementApplicationEvent",
    "InstituteProfile",
    "AcademicYear",
    "AcademicTerm",
    "Batch",
    "FacultySubjectAssignment",
    "FacultySectionAssignment",
    "StudentEnrollment",
    "StudentProgressionRun",
    "StudentProfile",
    "PlacementActivityEvent",
    "PlacementApplicationSnapshot",
    "PlacementCompanyProfile",
    "PlacementDepartmentViewer",
    "PlacementOfferUpgrade",
    "PlacementPrincipalViewer",
    "PlacementDriveDetails",
    "PlacementNotificationLog",
    "PlacementRecord",
    "PlacementRecruiterContact",
    "PlacementRound",
    "PlacementRoundCandidate",
    "AttendanceCorrection",
    "GradeEvent",
    "ResultEvent",
    "SubmissionAttachment",
    "SubmissionRevision",
    "CareerAIConsent",
    "CareerATSAnalysis",
    "CareerKnowledgeChunk",
    "CareerKnowledgeDocument",
    "CareerMessageAnnotation",
    "CareerProofAssessment",
    "CareerResumeDraft",
    "CareerRoadmap",
    "OversightDepartmentGrant",
    "OversightPrincipalGrant",
]
