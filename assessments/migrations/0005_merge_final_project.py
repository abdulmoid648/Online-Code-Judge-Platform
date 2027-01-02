# Joins the three 0004 migrations that separate pull requests added. It changes nothing in the database.

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('assessments', '0004_alter_integrityevent_kind'),
        ('assessments', '0004_assessment_show_leaderboard'),
        ('assessments', '0004_assessment_wrong_attempt_penalty_percent'),
    ]

    operations = [
    ]
