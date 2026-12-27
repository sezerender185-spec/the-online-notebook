from django.urls import path

from . import views_extra as views

urlpatterns = [
    path("notes/<int:pk>/files/", views.attachment_add, name="attachment_add"),
    path("notes/<int:pk>/files/<int:item_id>/", views.attachment_download, name="attachment_download"),
    path("notes/<int:pk>/files/<int:item_id>/delete/", views.attachment_delete, name="attachment_delete"),
    path("notes/<int:pk>/checklist/", views.checklist_add, name="checklist_add"),
    path("notes/<int:pk>/checklist/<int:item_id>/", views.checklist_update, name="checklist_update"),
    path("notes/<int:pk>/reminders/", views.reminder_add, name="reminder_add"),
    path("notes/<int:pk>/reminders/<int:item_id>/delete/", views.reminder_delete, name="reminder_delete"),
    path("notes/<int:pk>/comments/", views.comment_add, name="comment_add"),
    path("notes/<int:pk>/comments/<int:item_id>/delete/", views.comment_delete, name="comment_delete"),
    path("notes/<int:pk>/template/", views.template_save, name="template_save"),
    path("notes/<int:pk>/export/<str:fmt>/", views.note_export, name="note_export"),
    path("notifications/", views.notifications, name="notifications"),
    path("notifications/count/", views.notification_count, name="notification_count"),
    path("notifications/read/", views.notifications_read_all, name="notifications_read_all"),
    path("notifications/<int:pk>/open/", views.notification_open, name="notification_open"),
    path("templates/", views.templates, name="templates"),
    path("templates/use/", views.template_use, name="template_use"),
    path("templates/<int:pk>/delete/", views.template_delete, name="template_delete"),
]
