from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("analytics", "0001_initial")]


    operations = [
        migrations.AddField("visitsession", "traffic", models.CharField(choices=[(t, t) for t in ("human", "bot", "staff", "synthetic", "internal")], db_index=True, default="human", max_length=16)),
        migrations.AddField("visitsession", "device", models.CharField(blank=True, max_length=16)),
        migrations.AddField("visitsession", "browser", models.CharField(blank=True, max_length=24)),
        migrations.AddField("visitsession", "os", models.CharField(blank=True, max_length=16)),
        migrations.AddField("visitsession", "country", models.CharField(default="unknown", max_length=8)),
        migrations.AddField("visitsession", "acquired", models.BooleanField(default=False)),
        migrations.AddField("visitsession", "channel", models.CharField(default="direct", max_length=20)),
        migrations.AddField("visitsession", "ref_domain", models.CharField(blank=True, max_length=120)),
        migrations.AddField("visitsession", "campaign", models.CharField(blank=True, max_length=40)),
        migrations.AddField("visitsession", "landing_route", models.CharField(blank=True, max_length=120)),
        migrations.AddField("requestlog", "request_id", models.CharField(blank=True, max_length=16)),
        migrations.AddField("requestlog", "traffic", models.CharField(default="human", max_length=16)),
        migrations.AddField("requestlog", "measured", models.BooleanField(default=True)),
        migrations.AddField("eventlog", "event_id", models.CharField(blank=True, max_length=36, null=True, unique=True)),
        migrations.AddField("eventlog", "schema", models.PositiveSmallIntegerField(default=0)),
        migrations.AddField("eventlog", "visitor_id", models.CharField(blank=True, db_index=True, max_length=32)),
        migrations.AddField("eventlog", "received_at", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("eventlog", "content_id", models.CharField(blank=True, db_index=True, max_length=32)),
        migrations.AddField("eventlog", "route", models.CharField(blank=True, db_index=True, max_length=120)),
        migrations.AddField("eventlog", "ui_locale", models.CharField(blank=True, db_index=True, max_length=16)),
        migrations.AddField("eventlog", "nav_id", models.CharField(blank=True, max_length=36)),
        migrations.AddField("eventlog", "search_id", models.CharField(blank=True, db_index=True, max_length=36)),
        migrations.AddField("eventlog", "flow_id", models.CharField(blank=True, max_length=36)),
        migrations.AddField("eventlog", "traffic", models.CharField(db_index=True, default="human", max_length=16)),
        migrations.AddIndex("eventlog", models.Index(fields=["kind", "at"], name="analytics_e_kind_df2702_idx")),
        migrations.AlterField("requestlog", "page", models.CharField(blank=True, help_text="Normalized web-app page of a server-side call", max_length=500)),
        migrations.CreateModel("DailyMetric", [
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("day", models.DateField(db_index=True)), ("metric", models.CharField(max_length=40)),
            ("dim", models.CharField(blank=True, max_length=40)), ("key", models.CharField(blank=True, max_length=120)),
            ("traffic", models.CharField(default="human", max_length=16)), ("value", models.FloatField(default=0)),
        ], options={"unique_together": {("day", "metric", "dim", "key", "traffic")}}),
        migrations.CreateModel("RollupRun", [
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("day", models.DateField(unique=True)), ("tz", models.CharField(max_length=64)),
            ("definitions", models.CharField(max_length=16)), ("computed_at", models.DateTimeField()),
            ("raw_events", models.PositiveIntegerField(default=0)), ("raw_requests", models.PositiveIntegerField(default=0)),
        ]),
        migrations.CreateModel("IngestHour", [
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("hour", models.DateTimeField(unique=True)), ("accepted", models.PositiveIntegerField(default=0)),
            ("duplicates", models.PositiveIntegerField(default=0)), ("rejected", models.PositiveIntegerField(default=0)),
            ("failed", models.PositiveIntegerField(default=0)),
        ]),
    ]
