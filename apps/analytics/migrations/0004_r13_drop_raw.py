from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("analytics", "0003_r13_scrub")]
    operations = [migrations.RemoveField("visitsession", f) for f in
                  ("landing_path", "referrer", "user_agent", "is_bot", "ip_hash")]
