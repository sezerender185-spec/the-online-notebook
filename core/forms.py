from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.utils import timezone

from .models import Notebook, NoteShare, User


class RegisterForm(UserCreationForm):
    # Onay kutusu işaretsiz gelir; kullanıcı kendisi işaretlemeden hesap açılmaz.
    consent = forms.BooleanField(
        label="Gizlilik metnini okudum, verilerimin bu hizmet için işlenmesini kabul ediyorum.",
        error_messages={"required": "Devam etmek için gizlilik onayı gerekli."})

    class Meta:
        model = User
        fields = ("full_name", "email")
        field_classes = {}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].label = "Parola"
        self.fields["password2"].label = "Parola (tekrar)"
        self.fields["password2"].help_text = ""
        self.fields["email"].widget.attrs.pop("autofocus", None)
        self.fields["email"].widget.attrs["autocomplete"] = "email"
        self.fields["full_name"].widget.attrs.update({"autofocus": True, "autocomplete": "name"})

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Bu e-posta ile bir hesap zaten var.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.consent_at = timezone.now()
        if commit:
            user.save()
        return user


class DeleteAccountForm(forms.Form):
    password = forms.CharField(
        label="Parolan", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise forms.ValidationError("Parola hatalı.")
        return password


class EmailAuthForm(AuthenticationForm):
    username = forms.EmailField(
        label="E-posta", widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"}))
    password = forms.CharField(
        label="Parola", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))
    error_messages = {
        "invalid_login": "E-posta veya parola hatalı.",
        "inactive": "Bu hesap askıya alınmış.",
    }

    def clean_username(self):
        return self.cleaned_data["username"].strip().lower()


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("full_name", "theme")


class NotebookForm(forms.ModelForm):
    class Meta:
        model = Notebook
        fields = ("name", "color")

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if self.user.notebooks.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Bu adda bir defterin zaten var.")
        return name


class ChecklistForm(forms.Form):
    text = forms.CharField(label="Madde", max_length=200)
    due_date = forms.DateField(label="Son tarih", required=False)


class ReminderForm(forms.Form):
    remind_at = forms.DateTimeField(label="Zaman", error_messages={"invalid": "Geçerli bir tarih ve saat seç."})

    def clean_remind_at(self):
        value = self.cleaned_data["remind_at"]
        if value <= timezone.now():
            raise forms.ValidationError("Hatırlatma zamanı gelecekte olmalı.")
        return value


class CommentForm(forms.Form):
    body = forms.CharField(label="Yorum", max_length=2000)


class ShareForm(forms.Form):
    email = forms.EmailField(label="E-posta")
    permission = forms.ChoiceField(label="Yetki", choices=NoteShare.PERMISSIONS)
