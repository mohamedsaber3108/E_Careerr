from django.db import migrations

# Editable starting texts. Variables: {name} {first_name} {signup_link} {unsubscribe_link}
SEEDS = [
    ("Invitation", "invitation",
     "You are invited to USAM Career", "أنت مدعو إلى USAM Career",
     "Hello {first_name},\n\nYou have been invited to join USAM Career. Create your account with this link:\n{signup_link}",
     "مرحبًا {first_name}،\n\nتمت دعوتك للانضمام إلى USAM Career. أنشئ حسابك من خلال هذا الرابط:\n{signup_link}"),
    ("Welcome", "welcome",
     "Welcome to USAM Career", "أهلًا بك في USAM Career",
     "Hello {first_name},\n\nWelcome to USAM Career. Your account is ready. Sign in here:\n{signup_link}",
     "مرحبًا {first_name}،\n\nأهلًا بك في USAM Career. حسابك جاهز. سجّل الدخول من هنا:\n{signup_link}"),
    ("Re-activation", "reactivation",
     "We have new jobs for you", "لدينا وظائف جديدة لك",
     "Hello {name},\n\nIt has been a while. New jobs matching your profile are waiting:\n{signup_link}",
     "مرحبًا {name}،\n\nمرّ وقت منذ آخر زيارة. هناك وظائف جديدة تناسب ملفك:\n{signup_link}"),
    ("Job alerts", "job_alerts",
     "New jobs for you this week", "وظائف جديدة لك هذا الأسبوع",
     "Hello {first_name},\n\nSee this week's new jobs:\n{signup_link}",
     "مرحبًا {first_name}،\n\nتعرّف على وظائف هذا الأسبوع الجديدة:\n{signup_link}"),
    ("Announcement", "announcement",
     "News from USAM Career", "أخبار من USAM Career",
     "Hello {name},\n\nWe have news to share. Read more here:\n{signup_link}",
     "مرحبًا {name}،\n\nلدينا أخبار نود مشاركتها. اقرأ المزيد هنا:\n{signup_link}"),
]


def seed(apps, schema_editor):
    T = apps.get_model("emails", "CenterTemplate")
    for name, kind, se, sa, be, ba in SEEDS:
        T.objects.get_or_create(name=name, defaults=dict(
            kind=kind, subject_en=se, subject_ar=sa, body_en=be, body_ar=ba, status="approved"))


class Migration(migrations.Migration):
    dependencies = [("emails", "0003_email_center")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
