"""Database-side task statistics for dashboards.

Dashboards used to load every visible task into Python and count in loops,
which grows with the whole task history. These helpers push the counting into
a handful of aggregate queries and only load *open* tasks (plus the last
couple of days of completed work) as objects for the lists that need them.
"""
from datetime import timedelta

from django.db.models import Count, Q
from django.db.models.functions import TruncDate, TruncMonth
from django.utils import timezone

from tasks.models import Task


def flatten(task_qs):
    """Re-select visible tasks by primary key.

    Visibility querysets join through project members and use DISTINCT; grouping
    or counting over those joins would count a task once per matching row.
    """
    return Task.objects.filter(pk__in=task_qs.values('pk'))


def _grouped_counts(qs, field):
    return {row[field]: row['n'] for row in qs.order_by().values(field).annotate(n=Count('pk'))}


class TaskStats:
    """Counts for one set of tasks, computed in the database."""

    def __init__(self, task_qs, *, trend_months=6, chart_days=14, week_days=7):
        self.qs = flatten(task_qs)
        self.now = timezone.now()
        # Both follow the active (workspace) timezone, as do TruncDate/TruncMonth
        # and __date lookups below, so day boundaries line up everywhere.
        self.today = timezone.localdate(self.now)
        w1, w2 = self.now - timedelta(days=7), self.now - timedelta(days=14)

        totals = self.qs.aggregate(
            total=Count('pk'),
            new_curr=Count('pk', filter=Q(created_at__gte=w1, created_at__lt=self.now)),
            new_prev=Count('pk', filter=Q(created_at__gte=w2, created_at__lt=w1)),
            done_curr=Count('pk', filter=Q(completed_at__gte=w1, completed_at__lt=self.now)),
            done_prev=Count('pk', filter=Q(completed_at__gte=w2, completed_at__lt=w1)),
        )
        self.total = totals['total']
        self.new_curr, self.new_prev = totals['new_curr'], totals['new_prev']
        self.done_curr, self.done_prev = totals['done_curr'], totals['done_prev']

        self.by_status = _grouped_counts(self.qs, 'status')
        self.by_priority = _grouped_counts(self.qs, 'priority')
        self.by_category = _grouped_counts(self.qs, 'category')
        self.done = self.by_status.get(Task.Status.DONE, 0)
        self.in_progress = self.by_status.get(Task.Status.IN_PROGRESS, 0)

        # Completed per month, for the last N calendar months.
        self.month_keys = self._month_keys(trend_months)
        first_year, first_month = self.month_keys[0]
        month_start = timezone.localtime(self.now).replace(
            year=first_year, month=first_month, day=1,
            hour=0, minute=0, second=0, microsecond=0,
        )
        self.completed_by_month = {
            (row['m'].year, row['m'].month): row['n']
            for row in self.qs.filter(completed_at__gte=month_start).order_by()
            .annotate(m=TruncMonth('completed_at')).values('m').annotate(n=Count('pk'))
        }

        # Completed per day (covers both the 7-day and 14-day charts) and created per day.
        day_span = max(chart_days, week_days)
        since = self.today - timedelta(days=day_span - 1)
        self.completed_by_day = {
            row['d']: row['n']
            for row in self.qs.filter(completed_at__date__gte=since).order_by()
            .annotate(d=TruncDate('completed_at')).values('d').annotate(n=Count('pk'))
        }
        week_since = self.today - timedelta(days=week_days - 1)
        self.created_by_day = {
            row['d']: row['n']
            for row in self.qs.filter(created_at__date__gte=week_since).order_by()
            .annotate(d=TruncDate('created_at')).values('d').annotate(n=Count('pk'))
        }

    def _month_keys(self, months):
        y, m = self.today.year, self.today.month
        seq = []
        for _ in range(months):
            seq.append((y, m))
            m -= 1
            if m == 0:
                m, y = 12, y - 1
        seq.reverse()
        return seq

    def open_tasks(self, *related):
        """Open tasks as objects, in the model's default board ordering."""
        return list(self.qs.exclude(status=Task.Status.DONE).select_related(*related))

    def recently_completed(self, days=1, *related):
        return list(self.qs.filter(
            status=Task.Status.DONE,
            completed_at__date__gte=self.today - timedelta(days=days),
        ).select_related(*related))

    def per_project(self):
        """{project_id: {'total', 'done', 'overdue'}} for these tasks."""
        return {
            row['project_id']: row for row in self.qs.order_by().values('project_id').annotate(
                total=Count('pk'),
                done=Count('pk', filter=Q(status=Task.Status.DONE)),
                overdue=Count('pk', filter=~Q(status=Task.Status.DONE) & Q(due_date__lt=self.today)),
            )
        }

    def per_assignee(self):
        """{assignee_id: {'total', 'done', 'overdue'}} for these tasks."""
        return {
            row['assignee_id']: row for row in self.qs.exclude(assignee=None).order_by()
            .values('assignee_id').annotate(
                total=Count('pk'),
                done=Count('pk', filter=Q(status=Task.Status.DONE)),
                overdue=Count('pk', filter=~Q(status=Task.Status.DONE) & Q(due_date__lt=self.today)),
            )
        }
