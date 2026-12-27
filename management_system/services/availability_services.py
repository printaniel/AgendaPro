from datetime import datetime, time, timedelta

from django.utils import timezone

from management_system.domain.exceptions import ProfessionalDoesNotOfferService
from management_system.models import (
    Appointment,
    DayOfWeek,
    ProfessionalBlockedTime,
    ProfessionalService,
    WorkTimeSlot,
)


WEEKDAYS = [
    DayOfWeek.MONDAY,
    DayOfWeek.TUESDAY,
    DayOfWeek.WEDNESDAY,
    DayOfWeek.THURSDAY,
    DayOfWeek.FRIDAY,
    DayOfWeek.SATURDAY,
    DayOfWeek.SUNDAY,
]


class AvailabilityService:

    @staticmethod
    def get_availability(professional, service, on_date):
        professional_service = ProfessionalService.objects.filter(
            professional=professional,
            service=service,
        ).first()

        if professional_service is None:
            raise ProfessionalDoesNotOfferService()

        duration = professional_service.duration
        day_key = WEEKDAYS[on_date.weekday()]
        intervals = WorkTimeSlot.objects.filter(
            professional=professional,
            day=day_key,
        ).order_by("start_time")

        slots = []

        if duration > timedelta(0):
            tz = timezone.get_current_timezone()
            day_start = timezone.make_aware(datetime.combine(on_date, time.min), tz)
            day_end = day_start + timedelta(days=1)
            appointments = Appointment.objects.filter(
                professional=professional,
                status=Appointment.Status.CONFIRMED,
                start_at__lt=day_end,
                end_at__gt=day_start,
            )
            blocked_times = ProfessionalBlockedTime.objects.filter(
                professional=professional,
                date=on_date,
            )
            now = timezone.now()

            for interval in intervals:
                free_segments = [(interval.start_time, interval.end_time)]
                for blocked in blocked_times:
                    free_segments = AvailabilityService._subtract_block(
                        free_segments,
                        blocked.start_time,
                        blocked.end_time,
                    )

                for free_start, free_end in free_segments:
                    cursor = datetime.combine(on_date, free_start)
                    interval_end = datetime.combine(on_date, free_end)

                    while cursor + duration <= interval_end:
                        start_at = timezone.make_aware(cursor, tz)
                        end_at = start_at + duration

                        if start_at >= now and not any(
                            appointment.start_at < end_at
                            and appointment.end_at > start_at
                            for appointment in appointments
                        ):
                            slots.append({
                                "start_time": start_at.strftime("%H:%M"),
                                "end_time": end_at.strftime("%H:%M"),
                            })

                        cursor += duration

        return slots

    @staticmethod
    def _subtract_block(segments, block_start, block_end):
        result = []
        for start, end in segments:
            if block_end <= start or block_start >= end:
                result.append((start, end))
                continue
            if start < block_start:
                result.append((start, block_start))
            if block_end < end:
                result.append((block_end, end))
        return result
