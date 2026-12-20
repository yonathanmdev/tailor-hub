from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import include, path
from django.views.decorators.http import require_POST
from django.views.i18n import set_language

from . import assistant, recovery_views, schedule, size_charts, views
from .forms import SignInForm

sign_in = LoginView.as_view(
    template_name="shops/login.html",
    authentication_form=SignInForm,
    redirect_authenticated_user=True,
)

measurement_urls = [
    path("add/", views.measurement_form, name="measurement_add"),
    path("<uuid:pk>/", views.measurement_detail, name="measurement_detail"),
    path("<uuid:pk>/edit/", views.measurement_form, name="measurement_edit"),
    path("<uuid:pk>/archive/", views.measurement_status, {"archived": True}, name="measurement_archive"),
    path("<uuid:pk>/restore/", views.measurement_status, {"archived": False}, name="measurement_restore"),
]

common_urls = [
    path("dashboard/", views.dashboard, name="dashboard"),
    path("assistant/", assistant.chat, name="assistant"),
    path("finance/", views.finance, name="finance"),
    path("finance/assistant/", views.finance_assistant, name="finance_assistant"),
    path("language/", login_not_required(require_POST(set_language)), name="set_language"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("password-reset/", recovery_views.password_reset, name="password_reset"),
    path("password-reset/code/", recovery_views.password_reset_code, name="password_reset_code"),
    path("password-reset/new/", recovery_views.password_reset_confirm, name="password_reset_confirm"),
    path("profile/", views.profile, name="profile"),
    path("profile/password/", views.password_change, name="password_change"),
    path("profile/recovery/verify/", recovery_views.recovery_verify, name="recovery_verify"),
    path("profile/recovery/<str:channel>/", recovery_views.recovery_contact, name="recovery_contact"),
    path("profile/recovery/<str:channel>/remove/", recovery_views.recovery_contact,
         {"remove": True}, name="recovery_remove"),
    path("shop/", views.shop_edit, name="shop_edit"),
    path("shop/sizes/", size_charts.size_charts, name="size_charts"),
    path("shop/sizes/add/", size_charts.size_chart_form, name="size_chart_add"),
    path("shop/sizes/<uuid:pk>/edit/", size_charts.size_chart_form, name="size_chart_edit"),
    path("shop/sizes/<uuid:pk>/delete/", size_charts.size_chart_delete, name="size_chart_delete"),
    path("customers/", views.customer_list, name="customer_list"),
    path("customers/add/", views.customer_form, name="customer_add"),
    path("customers/<uuid:pk>/", views.customer_detail, name="customer_detail"),
    path("customers/<uuid:pk>/edit/", views.customer_form, name="customer_edit"),
    path("customers/<uuid:pk>/archive/", views.customer_status, {"archived": True}, name="customer_archive"),
    path("customers/<uuid:pk>/restore/", views.customer_status, {"archived": False}, name="customer_restore"),
    path("customers/<uuid:customer_pk>/measurements/", include(measurement_urls)),
    path("customers/<uuid:customer_pk>/orders/add/", views.order_form, name="order_add"),
    path("orders/", views.order_list, name="order_list"),
    path("orders/schedule/", schedule.schedule, name="schedule"),
    path("orders/new/", views.customer_list, {"choosing": True}, name="order_customer"),
    path("orders/<uuid:pk>/", views.order_detail, name="order_detail"),
    path("orders/<uuid:pk>/progress/", views.order_progress, name="order_progress"),
    path("orders/<uuid:pk>/edit/", views.order_form, name="order_edit"),
    path("orders/<uuid:pk>/archive/", views.order_archive, {"archived": True}, name="order_archive"),
    path("orders/<uuid:pk>/restore/", views.order_archive, {"archived": False}, name="order_restore"),
    path("branches/", views.branch_list, name="branch_list"),
    path("branches/add/", views.branch_form, name="branch_add"),
    path("branches/<uuid:pk>/edit/", views.branch_form, name="branch_edit"),
    path("team/", views.team, name="team"),
    path("team/add/", views.member_form, name="member_add"),
    path("team/<uuid:pk>/edit/", views.member_form, name="member_edit"),
    path("team/<uuid:pk>/status/", views.member_status, name="member_status"),
    path("team/<uuid:pk>/password/", views.member_password, name="member_password"),
]


def customer_urls():
    from .activation import activate, customer_login

    return [
        path("", views.dashboard),
        path("login/", customer_login(sign_in), name="login"),
        path("license/", activate, name="license"),
    ]


if settings.CUSTOMER_MODE:
    urlpatterns = common_urls + customer_urls()
else:
    from . import demo, feedback

    urlpatterns = common_urls + [
        path("", views.public_page, name="landing"),
        path("privacy/", views.public_page, {"page": "privacy"}, name="privacy"),
        path("terms/", views.public_page, {"page": "terms"}, name="terms"),
        path("demo/", demo.demo, name="demo"),
        path("trial/", views.register, {"free_trial": True}, name="trial"),
        path("profile/feedback/", feedback.feedback, name="feedback"),
        path("subscription/request/", views.subscription_request, name="subscription_request"),
        path("login/", sign_in, name="login"),
        path("register/", views.register, name="register"),
        path("register/pending/", views.registration_pending, name="registration_pending"),
    ]
