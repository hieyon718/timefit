from datetime import date, datetime, time, timezone as datetime_timezone
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .models import Category, Todo, User


@override_settings(TIME_ZONE='Asia/Tokyo')
class TodoRolloverTests(SimpleTestCase):
	def assert_rollover(self, now, reset_time, reset_weekday, start, today):
		user = SimpleNamespace(reset_time=reset_time, reset_weekday=reset_weekday)
		with patch('django.utils.timezone.now', return_value=now), \
			 patch.object(Todo.objects, 'filter') as filter_todos:
			Todo.migrate_incomplete_todos(user)
		filter_todos.assert_called_once_with(
			user=user, is_completed=False, target_date__gte=start, target_date__lt=today,
		)
		filter_todos.return_value.update.assert_called_once_with(target_date=today)

	def test_default_week_moves_all_earlier_days(self):
		self.assert_rollover(datetime(2026, 12, 18, 3, tzinfo=datetime_timezone.utc),
							 time(0), 0, date(2026, 12, 14), date(2026, 12, 18))

	def test_reset_day_excludes_previous_week(self):
		self.assert_rollover(datetime(2026, 12, 14, 3, tzinfo=datetime_timezone.utc),
							 time(0), 0, date(2026, 12, 14), date(2026, 12, 14))

	def test_custom_reset_weekday(self):
		self.assert_rollover(datetime(2026, 12, 15, 3, tzinfo=datetime_timezone.utc),
							 time(0), 2, date(2026, 12, 9), date(2026, 12, 15))

	def test_before_reset_time_uses_previous_app_day(self):
		self.assert_rollover(datetime(2026, 12, 13, 16, tzinfo=datetime_timezone.utc),
							 time(3), 0, date(2026, 12, 7), date(2026, 12, 13))


@override_settings(TIME_ZONE='Asia/Tokyo')
class TodoRolloverIntegrationTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username='rollover', password='test-password')
		self.other_user = User.objects.create_user(username='other', password='test-password')
		self.client.force_login(self.user)

	def test_home_moves_only_incomplete_tasks_in_current_week(self):
		earlier = Todo.objects.create(user=self.user, content='earlier', estimated_time=45,
									  target_date=date(2026, 12, 14))
		same_content = Todo.objects.create(user=self.user, content='earlier',
										   target_date=date(2026, 12, 17))
		completed = Todo.objects.create(user=self.user, content='done', is_completed=True,
										target_date=date(2026, 12, 15))
		previous_week = Todo.objects.create(user=self.user, content='old',
											target_date=date(2026, 12, 13))
		future = Todo.objects.create(user=self.user, content='future',
									 target_date=date(2026, 12, 19))
		other = Todo.objects.create(user=self.other_user, content='other',
									target_date=date(2026, 12, 15))
		now = datetime(2026, 12, 18, 3, tzinfo=datetime_timezone.utc)
		with patch('django.utils.timezone.now', return_value=now):
			self.assertEqual(self.client.get(reverse('home')).status_code, 200)
			self.assertEqual(self.client.get(reverse('home_with_date', args=['2026-12-18'])).status_code, 200)
		earlier.refresh_from_db()
		same_content.refresh_from_db()
		completed.refresh_from_db()
		previous_week.refresh_from_db()
		future.refresh_from_db()
		other.refresh_from_db()
		self.assertEqual(earlier.target_date, date(2026, 12, 18))
		self.assertEqual(earlier.estimated_time, 45)
		self.assertEqual(same_content.target_date, date(2026, 12, 18))
		self.assertEqual(completed.target_date, date(2026, 12, 15))
		self.assertEqual(previous_week.target_date, date(2026, 12, 13))
		self.assertEqual(future.target_date, date(2026, 12, 19))
		self.assertEqual(other.target_date, date(2026, 12, 15))
		self.assertEqual(Todo.objects.count(), 6)

	def test_settings_save_and_validation(self):
		url = reverse('user-reset-time-update')
		response = self.client.patch(url, {'reset_time': '03:30', 'reset_weekday': 2},
									 content_type='application/json')
		self.assertEqual(response.status_code, 200)
		self.user.refresh_from_db()
		self.assertEqual(self.user.reset_time, time(3, 30))
		self.assertEqual(self.user.reset_weekday, 2)
		self.assertContains(self.client.get(reverse('category_setting')), 'value="2" selected')

		for data in ({'reset_weekday': 7}, {'reset_time': 'invalid'}, {}):
			response = self.client.patch(url, data, content_type='application/json')
			self.assertEqual(response.status_code, 400)
		self.user.refresh_from_db()
		self.assertEqual(self.user.reset_time, time(3, 30))
		self.assertEqual(self.user.reset_weekday, 2)

	def test_home_uses_app_date_before_reset_time(self):
		self.user.reset_time = time(3)
		self.user.save(update_fields=['reset_time'])
		todo = Todo.objects.create(user=self.user, content='weekend', target_date=date(2026, 12, 12))
		now = datetime(2026, 12, 13, 16, tzinfo=datetime_timezone.utc)
		with patch('django.utils.timezone.now', return_value=now):
			response = self.client.get(reverse('home'))
		self.assertEqual(response.context['init_date'], '2026-12-13')
		todo.refresh_from_db()
		self.assertEqual(todo.target_date, date(2026, 12, 13))

	def test_custom_reset_weekday_crosses_calendar_week(self):
		self.user.reset_weekday = 2
		self.user.save(update_fields=['reset_weekday'])
		current_period = Todo.objects.create(user=self.user, content='current', target_date=date(2026, 12, 9))
		previous_period = Todo.objects.create(user=self.user, content='previous', target_date=date(2026, 12, 8))
		now = datetime(2026, 12, 15, 3, tzinfo=datetime_timezone.utc)
		with patch('django.utils.timezone.now', return_value=now):
			self.client.get(reverse('home'))
		current_period.refresh_from_db()
		previous_period.refresh_from_db()
		self.assertEqual(current_period.target_date, date(2026, 12, 15))
		self.assertEqual(previous_period.target_date, date(2026, 12, 8))


class WeeklyCategoryDelayTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username='weekly-delay', password='test-password')
		self.category = Category.objects.create(user=self.user, name='test', color='#123456')
		self.client.force_login(self.user)

	def test_only_delayed_tasks_count_toward_category_average(self):
		for estimated, actual, completed in [(100, 120, True), (100, 140, True),
				(100, 90, True), (100, 110, True), (0, 100, True),
				(100, None, True), (100, 180, False)]:
			Todo.objects.create(user=self.user, category=self.category, content='task',
				target_date=date(2026, 12, 14), is_completed=completed,
				estimated_time=estimated, actual_time=actual)
		response = self.client.get(reverse('analysis-weekly'), {'start_date': '2026-12-14'})
		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data['category_stats'], [{
			'id': self.category.id, 'name': 'test', 'color': '#123456',
			'avg_delay': 30.0, 'delayed_count': 2,
		}])

	def test_empty_when_no_delayed_tasks(self):
		Todo.objects.create(user=self.user, category=self.category, content='on time',
			target_date=date(2026, 12, 14), is_completed=True, estimated_time=100, actual_time=110)
		response = self.client.get(reverse('analysis-weekly'), {'start_date': '2026-12-14'})
		self.assertEqual(response.data['category_stats'], [])


class WeeklyScoreTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username='weekly-score', password='test-password')
		self.client.force_login(self.user)

	def score_for(self, records):
		Todo.objects.filter(user=self.user).delete()
		for estimated, actual, completed in records:
			Todo.objects.create(user=self.user, content='task', target_date=date(2026, 12, 14),
				estimated_time=estimated, actual_time=actual, is_completed=completed)
		return self.client.get(reverse('analysis-weekly'), {'start_date': '2026-12-14'}).data

	def test_combines_success_rate_and_mean_absolute_difference(self):
		self.assertEqual(self.score_for([(60, 60, True)])['timefit_score'], 100)
		self.assertEqual(self.score_for([(60, 70, True)] * 2)['timefit_score'], 53)
		self.assertEqual(self.score_for([(60, 100, True)] * 2)['timefit_score'], 30)
		self.assertEqual(self.score_for([(60, 50, True), (60, 70, True)])['timefit_score'], 53)
		self.assertEqual(self.score_for([(60, 70, True)] * 4)['timefit_score'], 53)

	def test_success_threshold_includes_both_ten_percent_boundaries(self):
		result = self.score_for([(100, 90, True), (100, 110, True)])
		self.assertEqual(result['timefit_score'], 83)
		self.assertIn('2/2', result['score_coaching'])

	def test_excludes_missing_zero_estimate_and_incomplete_tasks(self):
		result = self.score_for([(0, 100, True), (None, 30, True),
			(60, None, True), (60, 100, False), (60, 60, True)])
		self.assertEqual(result['timefit_score'], 100)
		self.assertIn('1/1', result['score_coaching'])

	def test_no_eligible_tasks_returns_no_score(self):
		result = self.score_for([(0, 100, True), (60, None, True), (60, 60, False)])
		self.assertIsNone(result['timefit_score'])

	def test_recorded_zero_actual_time_is_a_valid_difference(self):
		self.assertEqual(self.score_for([(60, 0, True)])['timefit_score'], 23)
