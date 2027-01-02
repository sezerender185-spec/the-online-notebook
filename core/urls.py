from django.contrib.auth import views as auth_views
from django.urls import path

from . import urls_extra, views

urlpatterns = [
    path("", views.home, name="home"),

    path("register/", views.register, name="register"),
    path("login/", views.LimitedLoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("profile/", views.profile, name="profile"),
    path("profile/delete/", views.account_delete, name="account_delete"),
    path("privacy/", views.privacy, name="privacy"),
    path("password/change/", auth_views.PasswordChangeView.as_view(
        template_name="registration/password_change_form.html"), name="password_change"),
    path("password/change/done/", auth_views.PasswordChangeDoneView.as_view(
        template_name="registration/password_change_done.html"), name="password_change_done"),
    path("password/reset/", auth_views.PasswordResetView.as_view(
        template_name="registration/password_reset_form.html",
        email_template_name="registration/password_reset_email.txt",
        subject_template_name="registration/password_reset_subject.txt"), name="password_reset"),
    path("password/reset/sent/", auth_views.PasswordResetDoneView.as_view(
        template_name="registration/password_reset_done.html"), name="password_reset_done"),
    path("password/reset/complete/", auth_views.PasswordResetCompleteView.as_view(
        template_name="registration/password_reset_complete.html"), name="password_reset_complete"),
    path("password/reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="registration/password_reset_confirm.html"), name="password_reset_confirm"),

    path("notes/new/", views.note_create, name="note_create"),
    path("notes/<int:pk>/save/", views.note_save, name="note_save"),
    path("notes/<int:pk>/action/", views.note_action, name="note_action"),
    path("notes/<int:pk>/share/", views.note_share, name="note_share"),
    path("notes/<int:pk>/share/<int:share_id>/remove/", views.note_unshare, name="note_unshare"),
    path("notes/<int:pk>/versions/", views.note_versions, name="note_versions"),
    path("notes/<int:pk>/versions/<int:version_id>/restore/", views.version_restore, name="version_restore"),

    path("notebooks/new/", views.notebook_create, name="notebook_create"),
    path("notebooks/<int:pk>/update/", views.notebook_update, name="notebook_update"),
    path("notebooks/<int:pk>/delete/", views.notebook_delete, name="notebook_delete"),
    path("tags/<int:pk>/delete/", views.tag_delete, name="tag_delete"),
]

urlpatterns += urls_extra.urlpatterns
