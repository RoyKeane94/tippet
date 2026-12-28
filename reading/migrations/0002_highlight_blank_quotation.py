from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("reading", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="highlight",
            name="quotation",
            field=models.TextField(blank=True, max_length=12_000),
        ),
    ]