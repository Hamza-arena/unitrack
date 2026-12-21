"""UniTrack backend: pure functioning, no UI."""

from .auth import AuthError, AuthService
from .adapters import SampleAdapter, SourceAdapter, SourceSnapshot
from .calculator import (
    attendance_percentage,
    can_miss_classes,
    classes_needed_if_short,
    effective_status,
    summarise_attendance,
)
from .generation import (
    DeterministicGenerator,
    MockAIGenerator,
    detect_captcha_otp,
    validate_config_against_sample,
)
from .manual_import import import_csv, import_json
from .models import (
    AttendanceRecord,
    AttendanceState,
    Subject,
    UserSettings,
    ValidationError,
    WorkItem,
    WorkKind,
    WorkStatus,
)
from .notifications import Notification
from .parser_config import ParserConfig, infer_parser_config, run_parser_config
from .portal_scraper import (
    CaptchaOtpError,
    PortalLayoutError,
    PortalLoginError,
    PortalRateLimitedError,
    PortalScraperError,
    PortalScraperFlow,
    ScrapeReview,
    UrllibTransport,
)
from .registry import AdapterRegistry
from .service import ImportResult, UniTrackService
from .storage import Storage
from .sync_engine import SyncEngine, SyncOutcome

__all__ = [
    "AdapterRegistry", "AuthError", "AuthService", "AttendanceRecord", "AttendanceState",
    "CaptchaOtpError", "PortalLayoutError", "PortalLoginError",
    "PortalRateLimitedError", "PortalScraperError", "PortalScraperFlow",
    "ScrapeReview", "UrllibTransport",
    "DeterministicGenerator", "ImportResult", "MockAIGenerator",
    "Notification", "ParserConfig", "SampleAdapter", "SourceAdapter",
    "SourceSnapshot", "Storage", "Subject", "SyncEngine", "SyncOutcome",
    "UniTrackService", "UserSettings", "ValidationError", "WorkItem",
    "WorkKind", "WorkStatus", "attendance_percentage", "can_miss_classes",
    "classes_needed_if_short", "detect_captcha_otp", "effective_status",
    "import_csv", "import_json", "infer_parser_config", "run_parser_config",
    "summarise_attendance", "validate_config_against_sample",
]
