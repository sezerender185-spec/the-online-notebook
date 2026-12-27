from . import features


def notifications(request):
    """Üst çubuktaki okunmamış bildirim sayısı. Zamanı gelen hatırlatmalar da burada işlenir."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    features.deliver_due_reminders(user)
    return {"unread_count": user.notifications.filter(is_read=False).count()}
