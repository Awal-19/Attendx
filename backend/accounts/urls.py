from django.urls import path
from .views import (
    RegistrationStatusView,
    RegisterView,
    LoginView,
    RoleLoginView,
    CookieTokenRefreshView,
    LogoutView,
    ProfileView,
    ChangePasswordView,
    ForgotPasswordRequestView,
    AdminUserManagementView,
    UserSessionListView,
    RevokeSessionView,
    RevokeAllOtherSessionsView,
    RevokeStudentSessionsView,
    AdminSecurityAuditLogView,
)
from .registration_otp import RegisterVerifyOTPView, RegisterResendOTPView
from .password_reset_views import (
    ForgotPasswordLinkRequestView,
    ResetPasswordVerifyView,
    ResetPasswordConfirmView,
    AdminAssistedStudentResetView,
    ProfileEmailChangeRequestView,
    ProfileEmailChangeConfirmView,
    ProfileVerifyEmailRequestView,
    ProfileVerifyEmailConfirmView,
)
from .phone_views import (
    StudentPhoneChangeRequestView,
    ReportIncorrectRosterDetailsView,
)
from .messaging_views import (
    MessagingHealthView,
    MessagingTestSendView,
    MessagingRefreshStatusView,
)
from .review_views import (
    IndexDisputeReportCreateView,
    RegistrationReviewListView,
    RegistrationReviewActionView,
)

urlpatterns = [
    path("register/status/", RegistrationStatusView.as_view(), name="auth-register-status"),
    path("register/", RegisterView.as_view(), name="auth-register"),
    path("register/verify-otp/", RegisterVerifyOTPView.as_view(), name="auth-register-verify-otp"),
    path("register/resend-otp/", RegisterResendOTPView.as_view(), name="auth-register-resend-otp"),
    path("login/", LoginView.as_view(), name="auth-login"),
    path("student/login/", RoleLoginView.as_view(allowed_roles=["STUDENT"], portal_key="student"), name="auth-student-login"),
    path("lecturer/login/", RoleLoginView.as_view(allowed_roles=["LECTURER"], portal_key="lecturer"), name="auth-lecturer-login"),
    path("admin/login/", RoleLoginView.as_view(allowed_roles=["ADMIN", "DEPT_ADMIN"], portal_key="admin"), name="auth-admin-login"),
    path("token/refresh/", CookieTokenRefreshView.as_view(), name="auth-token-refresh"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("profile/", ProfileView.as_view(), name="auth-profile"),
    path("profile/phone/request/", StudentPhoneChangeRequestView.as_view(), name="auth-profile-phone-request"),
    path("profile/report-issue/", ReportIncorrectRosterDetailsView.as_view(), name="auth-profile-report-issue"),
    path("change-password/", ChangePasswordView.as_view(), name="auth-change-password"),
    path("forgot-password/", ForgotPasswordLinkRequestView.as_view(), name="auth-forgot-password"),
    path("reset-password/verify/", ResetPasswordVerifyView.as_view(), name="auth-reset-password-verify"),
    path("reset-password/", ResetPasswordConfirmView.as_view(), name="auth-reset-password-confirm"),
    path("profile/email-change/", ProfileEmailChangeRequestView.as_view(), name="auth-profile-email-change"),
    path("profile/email-change/confirm/", ProfileEmailChangeConfirmView.as_view(), name="auth-profile-email-confirm"),
    path("profile/verify-email/request/", ProfileVerifyEmailRequestView.as_view(), name="auth-profile-verify-email-request"),
    path("profile/verify-email/confirm/", ProfileVerifyEmailConfirmView.as_view(), name="auth-profile-verify-email-confirm"),
    path("index-dispute/", IndexDisputeReportCreateView.as_view(), name="auth-index-dispute"),
    path("registration-review/", RegistrationReviewListView.as_view(), name="auth-registration-review-list"),
    path("registration-review/<uuid:student_id>/", RegistrationReviewActionView.as_view(), name="auth-registration-review-action"),
    path("users/<uuid:student_id>/admin-reset-link/", AdminAssistedStudentResetView.as_view(), name="auth-admin-student-reset"),
    path("users/", AdminUserManagementView.as_view(), name="admin-users-list"),
    path("users/<uuid:user_id>/", AdminUserManagementView.as_view(), name="admin-users-detail"),
    path("users/<uuid:student_id>/revoke-sessions/", RevokeStudentSessionsView.as_view(), name="auth-revoke-student-sessions"),
    path("sessions/", UserSessionListView.as_view(), name="auth-sessions-list"),
    path("sessions/revoke-others/", RevokeAllOtherSessionsView.as_view(), name="auth-sessions-revoke-others"),
    path("sessions/<uuid:pk>/revoke/", RevokeSessionView.as_view(), name="auth-sessions-revoke"),
    path("audit-logs/", AdminSecurityAuditLogView.as_view(), name="auth-security-audit-logs"),
    path("messaging-health/", MessagingHealthView.as_view(), name="messaging-health"),
    path("messaging-health/test/", MessagingTestSendView.as_view(), name="messaging-health-test"),
    path("messaging-health/refresh/<uuid:pk>/", MessagingRefreshStatusView.as_view(), name="messaging-health-refresh"),
]

