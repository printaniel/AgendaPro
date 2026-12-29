from django.db import transaction
from django.utils import timezone
from ..models import Appointment, DayOfWeek, User, WorkTimeSlot
from ..domain.exceptions import WorkDayConflict

    # Mapa locale-independiente (strftime("%A") depende del locale del server → bug latente)
_WEEKDAY_TO_DAY = {
        0: DayOfWeek.MONDAY,    1: DayOfWeek.TUESDAY,
        2: DayOfWeek.WEDNESDAY, 3: DayOfWeek.THURSDAY,
        4: DayOfWeek.FRIDAY,    5: DayOfWeek.SATURDAY,
        6: DayOfWeek.SUNDAY,
}
    
class WorkTimeSlotService:

    @staticmethod
    def replace_work_days(professional, new_work_days):
        with transaction.atomic():
            User.objects.select_for_update().get(pk=professional.pk)
            WorkTimeSlotService.validate_work_day_conflicts(
                professional, new_work_days
            )
            WorkTimeSlot.objects.filter(professional=professional).delete()
            for work_day_data in new_work_days:
                WorkTimeSlot.objects.create(
                    professional=professional,
                    day=work_day_data['day'],
                    start_time=work_day_data['start_time'],
                    end_time=work_day_data['end_time'],
                )

    @staticmethod
    def validate_appointment_schedule(professional, start_at, end_at):
        local_start = timezone.localtime(start_at)
        local_end = timezone.localtime(end_at)
        day_key = _WEEKDAY_TO_DAY[local_start.weekday()]
        intervals = WorkTimeSlot.objects.filter(professional=professional, day=day_key)

        if not intervals.exists():
            raise WorkDayConflict("The professional does not work on this day")

        if (
            local_start.date() != local_end.date()
            or not intervals.filter(
                start_time__lte=local_start.time(),
                end_time__gte=local_end.time(),
            ).exists()
        ):
            raise WorkDayConflict(
                "The appointment time is outside of the professional's working hours"
            )

    @staticmethod
    def validate_work_day_conflicts(professional, new_work_days):
        """
        Valida si los nuevos días de trabajo del profesional generan conflictos con citas futuras.
        Devuelve una lista de conflictos encontrados.
        """
        
        conflicts = WorkTimeSlotService.find_conflicts(professional, new_work_days)
        if conflicts:
            raise WorkDayConflict(conflicts)

    @staticmethod
    def find_conflicts(professional, new_work_days):
        """
        Encuentra conflictos entre los días de trabajo nuevos y las citas futuras del profesional.
        Devuelve una lista de conflictos encontrados.
        """
        intervals_by_day = {}
        for item in new_work_days:
            intervals_by_day.setdefault(item["day"], []).append(item)

        conflicts = []

        future_appointments = Appointment.objects.filter(
            professional=professional,
            start_at__gte=timezone.now(),
            status=Appointment.Status.CONFIRMED,
        )

        for appt in future_appointments:
            local_start = timezone.localtime(appt.start_at)
            local_end = timezone.localtime(appt.end_at)
            day_key = _WEEKDAY_TO_DAY[local_start.weekday()]

            intervals = intervals_by_day.get(day_key)

            if not intervals:
                conflicts.append({
                    "appointment_id": appt.id,
                    "start_at":       local_start.isoformat(),
                    "reason":         "day_removed",
                })
                continue

            same_day = local_start.date() == local_end.date()
            covered = same_day and any(
                interval["start_time"] <= local_start.time()
                and local_end.time() <= interval["end_time"]
                for interval in intervals
            )

            if not covered:
                conflicts.append({
                    "appointment_id": appt.id,
                    "start_at":       local_start.isoformat(),
                    "reason":         "outside_hours",
                })

        return conflicts



