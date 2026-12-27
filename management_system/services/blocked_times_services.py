from datetime import datetime, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from management_system.domain.exceptions import (
    AppointmentConflict,
    BlockedTimeAlreadyStarted,
    BlockedTimeConflict,
    BlockedTimeDayFullyBlocked,
    BlockedTimeInvalidInterval,
    BlockedTimeOverlap,
    BlockedTimePastDate,
    EntityNotFound,
    WorkDayConflict,
)
from management_system.models import Appointment, ProfessionalBlockedTime, User, WorkTimeSlot


_WEEKDAY_TO_DAY = {
    0: "monday",
    1: "tuesday",
    2: "wednesday",
    3: "thursday",
    4: "friday",
    5: "saturday",
    6: "sunday",
}


def _subtract_interval(segments, cut_start, cut_end):
    result = []
    for start, end in segments:
        if cut_end <= start or cut_start >= end:
            result.append((start, end))
            continue
        if start < cut_start:
            result.append((start, cut_start))
        if cut_end < end:
            result.append((cut_end, end))
    return result


class BlockedTimeService:

    @staticmethod
    def create_blocked_time(professional, on_date, start_time, end_time, now=None):
        with transaction.atomic():
            User.objects.select_for_update().get(pk=professional.pk)
            BlockedTimeService._validate_block(
                professional=professional,
                on_date=on_date,
                start_time=start_time,
                end_time=end_time,
                now=now,
            )
            try:
                with transaction.atomic():
                    return ProfessionalBlockedTime.objects.create(
                        professional=professional,
                        date=on_date,
                        start_time=start_time,
                        end_time=end_time,
                    )
            except IntegrityError:
                raise BlockedTimeOverlap()

    @staticmethod
    def update_blocked_time(
        blocked_time_id, actor, on_date=None, start_time=None, end_time=None, now=None
    ):
        with transaction.atomic():
            blocked_time = BlockedTimeService._lock_and_get(blocked_time_id, actor)
            if on_date is not None:
                blocked_time.date = on_date
            if start_time is not None:
                blocked_time.start_time = start_time
            if end_time is not None:
                blocked_time.end_time = end_time

            BlockedTimeService._validate_block(
                professional=blocked_time.professional,
                on_date=blocked_time.date,
                start_time=blocked_time.start_time,
                end_time=blocked_time.end_time,
                exclude_id=blocked_time.pk,
                now=now,
            )
            try:
                with transaction.atomic():
                    blocked_time.save()
            except IntegrityError:
                raise BlockedTimeOverlap()
            return blocked_time

    @staticmethod
    def delete_blocked_time(blocked_time_id, actor):
        with transaction.atomic():
            blocked_time = BlockedTimeService._lock_and_get(blocked_time_id, actor)
            blocked_time.delete()

    @staticmethod
    def _lock_and_get(blocked_time_id, actor):
        if actor.is_staff:
            owner = (
                ProfessionalBlockedTime.objects.filter(pk=blocked_time_id)
                .values_list("professional_id", flat=True)
                .first()
            )
            if owner is None:
                raise EntityNotFound("blocked time", blocked_time_id)
            User.objects.select_for_update().get(pk=owner)
            return ProfessionalBlockedTime.objects.get(pk=blocked_time_id)

        User.objects.select_for_update().get(pk=actor.pk)
        blocked_time = ProfessionalBlockedTime.objects.filter(
            pk=blocked_time_id,
            professional=actor,
        ).first()
        if blocked_time is None:
            raise EntityNotFound("blocked time", blocked_time_id)
        return blocked_time

    @staticmethod
    def _validate_block(
        professional, on_date, start_time, end_time, exclude_id=None, now=None
    ):
        if end_time <= start_time:
            raise BlockedTimeInvalidInterval()

        now = now or timezone.now()
        tz = timezone.get_current_timezone()
        local_now = timezone.localtime(now)
        today = local_now.date()

        if on_date < today:
            raise BlockedTimePastDate()

        if on_date == today:
            start_dt = timezone.make_aware(datetime.combine(on_date, start_time), tz)
            if start_dt <= now:
                raise BlockedTimeAlreadyStarted()

        day_key = _WEEKDAY_TO_DAY[on_date.weekday()]
        work_slots = list(
            WorkTimeSlot.objects.filter(
                professional=professional,
                day=day_key,
            ).values_list("start_time", "end_time")
        )
        if not work_slots:
            raise WorkDayConflict("The professional does not work on this day")

        overlaps_schedule = any(
            start_time < slot_end and end_time > slot_start
            for slot_start, slot_end in work_slots
        )
        if not overlaps_schedule:
            raise WorkDayConflict(
                "The blocked interval does not overlap the professional's working hours"
            )

        existing_blocks = ProfessionalBlockedTime.objects.filter(
            professional=professional,
            date=on_date,
        )
        if exclude_id is not None:
            existing_blocks = existing_blocks.exclude(pk=exclude_id)

        existing_intervals = list(
            existing_blocks.values_list("start_time", "end_time")
        )
        if any(
            start_time < block_end and end_time > block_start
            for block_start, block_end in existing_intervals
        ):
            raise BlockedTimeOverlap()

        free_segments = list(work_slots)
        for block_start, block_end in existing_intervals:
            free_segments = _subtract_interval(free_segments, block_start, block_end)
        if not free_segments:
            raise BlockedTimeDayFullyBlocked()

        block_start_dt = timezone.make_aware(datetime.combine(on_date, start_time), tz)
        block_end_dt = timezone.make_aware(datetime.combine(on_date, end_time), tz)
        if Appointment.objects.filter(
            professional=professional,
            status=Appointment.Status.CONFIRMED,
            start_at__lt=block_end_dt,
            end_at__gt=block_start_dt,
        ).exists():
            raise AppointmentConflict("The blocked time overlaps a confirmed appointment")

    @staticmethod
    def ensure_appointment_not_blocked(professional, start_at, end_at):
        tz = timezone.get_current_timezone()
        local_start = timezone.localtime(start_at, tz)
        local_end = timezone.localtime(end_at, tz)
        last_moment = local_end - timedelta(microseconds=1)
        dates = []
        current = local_start.date()
        last_date = last_moment.date()
        while current <= last_date:
            dates.append(current)
            current += timedelta(days=1)

        blocks = ProfessionalBlockedTime.objects.filter(
            professional=professional,
            date__in=dates,
        )
        for block in blocks:
            block_start = timezone.make_aware(
                datetime.combine(block.date, block.start_time), tz
            )
            block_end = timezone.make_aware(
                datetime.combine(block.date, block.end_time), tz
            )
            if block_start < end_at and block_end > start_at:
                raise BlockedTimeConflict()
