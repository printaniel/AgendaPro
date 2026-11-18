from django.utils import timezone
from django.db.models import Q
from ..models import Appointment, DayOfWeek
from ..domain.exceptions import ConflictingWorkDays, WorkDayConflict

    # Mapa locale-independiente (strftime("%A") depende del locale del server → bug latente)
_WEEKDAY_TO_DAY = {
        0: DayOfWeek.MONDAY,    1: DayOfWeek.TUESDAY,
        2: DayOfWeek.WEDNESDAY, 3: DayOfWeek.THURSDAY,
        4: DayOfWeek.FRIDAY,    5: DayOfWeek.SATURDAY,
        6: DayOfWeek.SUNDAY,
}
    
class WorkDayService:
    
    
    @staticmethod
    def validate_work_day_conflicts(professional, new_work_days):
        """
        Valida si los nuevos días de trabajo del profesional generan conflictos con citas futuras.
        Devuelve una lista de conflictos encontrados.
        """
        
        conflicts = WorkDayService.find_conflicts(professional, new_work_days)
        if conflicts:
            raise WorkDayConflict(conflicts)

    @staticmethod
    def find_conflicts(professional, new_work_days):
        """
        Encuentra conflictos entre los días de trabajo nuevos y las citas futuras del profesional.
        Devuelve una lista de conflictos encontrados.
        """
        new_work_days_dict = {item["day"]: item for item in new_work_days}
        conflicts = []

        future_appointments = Appointment.objects.filter(
            professional=professional,
            start_at__gte=timezone.now(),
            status__in=["confirmed"],
        )

        for appt in future_appointments:
            # Convertir a la timezone del negocio antes de sacar día/hora.
            local = timezone.localtime(appt.start_at)
            day_key = _WEEKDAY_TO_DAY[local.weekday()]

            slot = new_work_days_dict.get(day_key)

            if slot is None:
                conflicts.append({
                    "appointment_id": appt.id,
                    "start_at":       local.isoformat(),
                    "reason":         "day_removed",
                })
                continue

            # Verificar si la hora cae dentro del intervalo semiabierto [start, end).
            if not (slot["start_time"] <= local.time() < slot["end_time"]):
                conflicts.append({
                    "appointment_id": appt.id,
                    "start_at":       local.isoformat(),
                    "reason":         "outside_hours",
                })

        return conflicts



