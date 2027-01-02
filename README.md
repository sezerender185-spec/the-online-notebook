# The Online Notebook

Django 4.2 ile yazılmış web tabanlı not defteri. Yerelde SQLite, canlıda PostgreSQL kullanır.

## Özellikler

- Kayıt, giriş, çıkış, parola sıfırlama, profil ve açık/koyu tema
- Renkli not defterleri
- Zengin metinli notlar (Quill), otomatik kayıt, sabitleme, arşiv, çöp kutusu
- Etiketler ve Türkçe karakterlere duyarsız arama, tarih filtresi
- Sürüm geçmişi ve geri yükleme
- Notu kayıtlı bir kullanıcıyla "görüntüleyebilir" veya "düzenleyebilir" olarak paylaşma
- Dosya ekleme (en fazla 5 MB, veritabanında saklanır) ve son tarihli kontrol listesi
- Hatırlatma ve uygulama içi bildirim (e-posta yalnızca SMTP ayarlıysa gider)
- Nota yorum yazma
- Hazır ve kişisel not şablonları
- Metin, Markdown ve PDF (tarayıcıdan yazdırma) olarak dışa aktarma
- Yönetim panelinde hesap askıya alma ve işlem kayıtları (notlar yöneticiye gösterilmez)
- Kayıtta gizlilik onayı, gizlilik metni ve hesabı kalıcı olarak silme

## Güvenlik, güvenli çalışma ve gizlilik

- Parolalar Argon2id ile özetlenir; eski PBKDF2 parolalar ilk girişte yükseltilir
- Girdiler sunucuda doğrulanır, not HTML'i izin listesiyle temizlenir, sorgular ORM ile yapılır
- Veritabanı hatasında işlem geri alınır, ayrıntı yalnızca günlüğe yazılır, kullanıcı sade bir 503 sayfası görür
- E-posta ve IP adresleri günlüklerde ve işlem kayıtlarında maskelenir
- Gizli bilgiler koda yazılmaz; ortam değişkenlerinden ya da Git'e girmeyen dosyalardan okunur

## Veritabanı tabloları

`users`, `notebooks`, `notes`, `tags`, `note_tags`, `note_shares`, `note_versions`,
`attachments`, `checklist_items`, `reminders`, `comments`, `notifications`, `templates`, `activity_logs`
(Django ayrıca oturum ve yetki tablolarını oluşturur.)

## Yerelde çalıştırma (Windows PowerShell, bu klasörün içinde)

Gerekirse Django'yu kur:

```powershell
py -m pip install -r requirements.txt
```

Veritabanını oluştur:

```powershell
py manage.py migrate
```

İstersen örnek veri yükle. Parola `DEMO_PASSWORD` ortam değişkeninden alınır; tanımlı değilse
rastgele üretilip ekrana yazılır:

```powershell
py manage.py seed_demo
```

Sunucuyu başlat ve tarayıcıda http://127.0.0.1:8000 adresini aç:

```powershell
py manage.py runserver
```

Parola sıfırlama e-postası yerelde gönderilmez; bağlantı sunucu penceresine yazılır.

## Testler

```powershell
py manage.py test core
```

Tarayıcı testleri (Playwright) için bir kez şunu çalıştır; kurulu değilse bu testler atlanır.
Windows'ta yüklü Edge kullanılır, ayrıca tarayıcı indirilmez.

```powershell
py -3.9 -m pip install --only-binary=:all: -r requirements-dev.txt
```

GitHub'a yüklendiğinde `.github/workflows/tests.yml` bütün testleri PostgreSQL üzerinde kendiliğinden çalıştırır
(sonuçlar deponun **Actions** sekmesinde).

## Yönetici hesabı

```powershell
py manage.py createsuperuser
```

Panel adresi: `/admin/`

## Canlıya alma (Render + PostgreSQL)

`render.yaml` veritabanını ve web servisini tanımlar, `build.sh` kurulumu yapar,
`.python-version` Python 3.12'yi seçer. Projeyi GitHub'a yükleyip Render'da
**New > Blueprint** ile depoyu seçmek yeterlidir.

`…onrender.com` adresi kendiliğinden kabul edilir. Kendi alan adını kullanırsan:

| Değişken | Değer |
| --- | --- |
| `DJANGO_ALLOWED_HOSTS` | alan adın, ör. `notlar.example.com` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://notlar.example.com` |
| `DJANGO_CLIENT_IP_HEADER` | yalnızca Unix soketinden gelen tünel varsa, ör. `HTTP_CF_CONNECTING_IP` |

Not editörü (Quill 2.0.3) jsDelivr üzerinden yüklenir; internet yoksa sade düzenleme alanı açılır.
