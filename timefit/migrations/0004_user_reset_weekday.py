from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('timefit', '0003_todo_is_migrated'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='reset_weekday',
            field=models.PositiveSmallIntegerField(
                choices=[(0, '月曜日'), (1, '火曜日'), (2, '水曜日'), (3, '木曜日'),
                         (4, '金曜日'), (5, '土曜日'), (6, '日曜日')],
                default=0,
                verbose_name='繰り越しリセット曜日',
            ),
        ),
    ]