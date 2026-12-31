# admin.py
from django import forms
from django.contrib import admin, messages
from django.contrib.admin.options import ActionLocation
from django.contrib.admin.utils import unquote
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import path, reverse
from django.utils.html import format_html

from .api.serializers import WorkScheduleSerializer
from .domain.commands import CreateAppointmentCommand
from .domain.exceptions import DomainException, WorkDayConflict
from .models import (
    Appointment,
    CustomerProfile,
    DayOfWeek,
    ProfessionalBlockedTime,
    ProfessionalProfile,
    ProfessionalService,
    Service,
    User,
    WorkTimeSlot,
)
from .services.appointments_services import AppointmentService
from .services.blocked_times_services import BlockedTimeService
from .services.work_days_services import WorkTimeSlotService


def _domain_error_message(exc):
    if isinstance(exc, WorkDayConflict):
        conflicts = exc.conflicts
        if isinstance(conflicts, str):
            return conflicts
        if isinstance(conflicts, (list, tuple)) and conflicts:
            details = []
            for conflict in conflicts:
                if isinstance(conflict, dict):
                    parts = []
                    if conflict.get("appointment_id") is not None:
                        parts.append(f"cita #{conflict['appointment_id']}")
                    if conflict.get("start_at"):
                        parts.append(str(conflict["start_at"]))
                    if conflict.get("reason"):
                        parts.append(str(conflict["reason"]))
                    details.append(" ".join(parts))
                else:
                    details.append(str(conflict))
            return f"{exc}: {'; '.join(details)}"
    return str(exc)


def _flatten_errors(detail):
    if isinstance(detail, dict):
        parts = []
        for key, value in detail.items():
            inner = _flatten_errors(value)
            if not inner:
                continue
            parts.append(f"{key}: {inner}" if key else inner)
        return "; ".join(parts)
    if isinstance(detail, (list, tuple)):
        return "; ".join(
            value for value in (_flatten_errors(item) for item in detail) if value
        )
    return str(detail)


class AppointmentCreateForm(forms.Form):
    customer = forms.ModelChoiceField(queryset=User.objects.none())
    professional = forms.ModelChoiceField(queryset=User.objects.none())
    service = forms.ModelChoiceField(queryset=Service.objects.none())
    start_at = forms.DateTimeField(
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local"},
            format="%Y-%m-%dT%H:%M",
        )
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["customer"].queryset = User.objects.active_customers()
        self.fields["professional"].queryset = User.objects.active_professionals()
        self.fields["service"].queryset = Service.objects.all()


class AppointmentRescheduleForm(forms.Form):
    start_at = forms.DateTimeField(
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local"},
            format="%Y-%m-%dT%H:%M",
        )
    )


class BlockedTimeCreateForm(forms.Form):
    professional = forms.ModelChoiceField(
        queryset=User.objects.filter(role=User.Role.PROFESSIONAL)
    )
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    start_time = forms.TimeField(widget=forms.TimeInput(attrs={"type": "time"}))
    end_time = forms.TimeField(widget=forms.TimeInput(attrs={"type": "time"}))


class BlockedTimeUpdateForm(forms.Form):
    date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    start_time = forms.TimeField(
        required=False,
        widget=forms.TimeInput(attrs={"type": "time"}),
    )
    end_time = forms.TimeField(
        required=False,
        widget=forms.TimeInput(attrs={"type": "time"}),
    )


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "customer",
        "professional",
        "service",
        "start_at",
        "end_at",
        "status",
    )
    list_filter = ("status", "professional", "customer")
    search_fields = (
        "customer__username",
        "professional__username",
        "service__service_name",
    )
    readonly_fields = (
        "customer",
        "professional",
        "service",
        "start_at",
        "end_at",
        "duration",
        "price",
        "status",
        "cancelled_at",
        "create_at",
    )
    actions = ("cancel_appointments",)
    change_form_template = "admin/management_system/appointment/change_form.html"
    change_list_template = "admin/management_system/appointment/change_list.html"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if request.method == "POST":
            raise PermissionDenied
        return super().changeform_view(request, object_id, form_url, extra_context)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        extra_context = dict(extra_context or {})
        appointment = self.get_object(request, unquote(object_id))
        extra_context["appointment"] = appointment
        return super().change_view(request, object_id, form_url, extra_context)

    def get_urls(self):
        urls = [
            path(
                "create/",
                self.admin_site.admin_view(self.create_appointment_view),
                name="management_system_appointment_create",
            ),
            path(
                "<path:object_id>/reschedule/",
                self.admin_site.admin_view(self.reschedule_appointment_view),
                name="management_system_appointment_reschedule",
            ),
        ]
        return urls + super().get_urls()

    def create_appointment_view(self, request):
        if request.method == "POST":
            form = AppointmentCreateForm(request.POST)
            if form.is_valid():
                data = form.cleaned_data
                command = CreateAppointmentCommand(
                    customer=data["customer"],
                    professional=data["professional"],
                    service=data["service"],
                    start_at=data["start_at"],
                    created_by=request.user,
                )
                try:
                    AppointmentService.create_appointment(command)
                except DomainException as exc:
                    self.message_user(
                        request,
                        _domain_error_message(exc),
                        level=messages.ERROR,
                    )
                else:
                    self.message_user(
                        request,
                        "Cita creada correctamente.",
                        level=messages.SUCCESS,
                    )
                    return HttpResponseRedirect(
                        reverse("admin:management_system_appointment_changelist")
                    )
        else:
            form = AppointmentCreateForm()
        context = {
            **self.admin_site.each_context(request),
            "title": "Crear cita",
            "form": form,
            "opts": self.opts,
        }
        return render(
            request,
            "admin/management_system/appointment/create.html",
            context,
        )

    def reschedule_appointment_view(self, request, object_id):
        appointment = self.get_object(request, unquote(object_id))
        if appointment is None:
            raise Http404
        if request.method == "POST":
            form = AppointmentRescheduleForm(request.POST)
            if form.is_valid():
                try:
                    AppointmentService.edit_appointment(
                        appointment,
                        form.cleaned_data["start_at"],
                        request.user,
                    )
                except DomainException as exc:
                    self.message_user(
                        request,
                        _domain_error_message(exc),
                        level=messages.ERROR,
                    )
                else:
                    self.message_user(
                        request,
                        "Cita reprogramada correctamente.",
                        level=messages.SUCCESS,
                    )
                    return HttpResponseRedirect(
                        reverse(
                            "admin:management_system_appointment_change",
                            args=[appointment.pk],
                        )
                    )
        else:
            form = AppointmentRescheduleForm(initial={"start_at": appointment.start_at})
        context = {
            **self.admin_site.each_context(request),
            "title": "Reprogramar cita",
            "form": form,
            "appointment": appointment,
            "opts": self.opts,
        }
        return render(
            request,
            "admin/management_system/appointment/reschedule.html",
            context,
        )

    @admin.action(description="Cancelar citas seleccionadas")
    def cancel_appointments(self, request, queryset):
        for appointment in queryset:
            try:
                AppointmentService.cancel_appointment(appointment, request.user)
            except DomainException as exc:
                self.message_user(
                    request,
                    f"Cita #{appointment.pk}: {_domain_error_message(exc)}",
                    level=messages.ERROR,
                )
            else:
                self.message_user(
                    request,
                    f"Cita #{appointment.pk} cancelada.",
                    level=messages.SUCCESS,
                )


@admin.register(WorkTimeSlot)
class WorkTimeSlotAdmin(admin.ModelAdmin):
    list_display = (
        "professional",
        "day",
        "start_time",
        "end_time",
        "edit_schedule_link",
    )
    list_filter = ("day", "professional")
    search_fields = ("professional__username",)
    readonly_fields = ("professional", "day", "start_time", "end_time")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if request.method == "POST":
            raise PermissionDenied
        return super().changeform_view(request, object_id, form_url, extra_context)

    @admin.display(description="Jornada")
    def edit_schedule_link(self, obj):
        url = reverse(
            "admin:management_system_worktimeslot_edit_workdays",
            args=[obj.professional_id],
        )
        return format_html('<a href="{}">Editar jornada</a>', url)

    def get_urls(self):
        urls = [
            path(
                "<int:professional_id>/edit-workdays/",
                self.admin_site.admin_view(self.edit_workdays_view),
                name="management_system_worktimeslot_edit_workdays",
            ),
            path(
                "edit-workdays/",
                self.admin_site.admin_view(self.edit_workdays_view),
                name="management_system_worktimeslot_edit_workdays",
            ),
        ]
        return urls + super().get_urls()

    @staticmethod
    def _work_days_display_for(professional):
        slots = WorkTimeSlot.objects.filter(professional=professional).order_by(
            "day", "start_time", "pk"
        )
        slots_by_day = {}
        for slot in slots:
            slots_by_day.setdefault(slot.day, []).append(slot)

        days = []
        for day_value, day_label in DayOfWeek.choices:
            day_slots = slots_by_day.get(day_value)
            if not day_slots:
                days.append(
                    {
                        "key": day_value,
                        "name": day_label,
                        "start": "",
                        "end": "",
                    }
                )
                continue
            for slot in day_slots:
                days.append(
                    {
                        "key": day_value,
                        "name": day_label,
                        "start": slot.start_time.strftime("%H:%M"),
                        "end": slot.end_time.strftime("%H:%M"),
                    }
                )
        return days

    @staticmethod
    def _work_days_from_post(post_data):
        work_days = []
        days = []
        for day_value, day_label in DayOfWeek.choices:
            starts = post_data.getlist(f"start_{day_value}")
            ends = post_data.getlist(f"end_{day_value}")
            if not starts and not ends:
                days.append(
                    {
                        "key": day_value,
                        "name": day_label,
                        "start": "",
                        "end": "",
                    }
                )
                continue
            for index in range(max(len(starts), len(ends))):
                start = starts[index] if index < len(starts) else ""
                end = ends[index] if index < len(ends) else ""
                days.append(
                    {
                        "key": day_value,
                        "name": day_label,
                        "start": start,
                        "end": end,
                    }
                )
                if not start.strip() and not end.strip():
                    continue
                work_days.append(
                    {
                        "day": day_value,
                        "start_time": start,
                        "end_time": end,
                    }
                )
        return work_days, days

    def edit_workdays_view(self, request, professional_id=None):
        if professional_id is None:
            professional_id = (
                request.GET.get("professional")
                or request.POST.get("professional")
            )
        if professional_id is None:
            raise Http404
        professional = get_object_or_404(
            User,
            pk=professional_id,
            role=User.Role.PROFESSIONAL,
        )
        if request.method == "POST":
            work_days, days = self._work_days_from_post(request.POST)
            serializer = WorkScheduleSerializer(data={"work_days": work_days})
            if serializer.is_valid():
                try:
                    WorkTimeSlotService.replace_work_days(
                        professional,
                        serializer.validated_data["work_days"],
                    )
                except DomainException as exc:
                    self.message_user(
                        request,
                        _domain_error_message(exc),
                        level=messages.ERROR,
                    )
                else:
                    self.message_user(
                        request,
                        "Jornada actualizada correctamente.",
                        level=messages.SUCCESS,
                    )
                    return HttpResponseRedirect(
                        reverse("admin:management_system_worktimeslot_changelist")
                    )
            else:
                self.message_user(
                    request,
                    _flatten_errors(serializer.errors),
                    level=messages.ERROR,
                )
        else:
            days = self._work_days_display_for(professional)

        context = {
            **self.admin_site.each_context(request),
            "title": "Editar jornada",
            "professional": professional,
            "days": days,
            "opts": self.opts,
        }
        return render(
            request,
            "admin/management_system/worktimeslot/edit_workdays.html",
            context,
        )


@admin.register(ProfessionalBlockedTime)
class ProfessionalBlockedTimeAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "professional",
        "date",
        "start_time",
        "end_time",
        "operation_links",
    )
    list_filter = ("date", "professional")
    search_fields = ("professional__username",)
    readonly_fields = ("professional", "date", "start_time", "end_time")
    actions = ("delete_blocked_times",)
    change_list_template = (
        "admin/management_system/professionalblockedtime/change_list.html"
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_actions(self, request, action_location=ActionLocation.CHANGE_LIST):
        actions = super().get_actions(
            request, action_location=action_location
        )
        actions.pop("delete_selected", None)
        return actions

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if request.method == "POST":
            raise PermissionDenied
        return super().changeform_view(request, object_id, form_url, extra_context)

    @admin.display(description="Operaciones")
    def operation_links(self, obj):
        update_url = reverse(
            "admin:management_system_professionalblockedtime_update",
            args=[obj.pk],
        )
        delete_url = reverse(
            "admin:management_system_professionalblockedtime_delete_block",
            args=[obj.pk],
        )
        return format_html(
            '<a href="{}">Editar</a> | <a href="{}">Eliminar</a>',
            update_url,
            delete_url,
        )

    def get_urls(self):
        urls = [
            path(
                "create/",
                self.admin_site.admin_view(self.create_blocked_time_view),
                name="management_system_professionalblockedtime_create",
            ),
            path(
                "<path:object_id>/update/",
                self.admin_site.admin_view(self.update_blocked_time_view),
                name="management_system_professionalblockedtime_update",
            ),
            path(
                "<path:object_id>/delete-block/",
                self.admin_site.admin_view(self.delete_blocked_time_view),
                name="management_system_professionalblockedtime_delete_block",
            ),
        ]
        return urls + super().get_urls()

    def create_blocked_time_view(self, request):
        if request.method == "POST":
            form = BlockedTimeCreateForm(request.POST)
            if form.is_valid():
                data = form.cleaned_data
                try:
                    BlockedTimeService.create_blocked_time(
                        professional=data["professional"],
                        on_date=data["date"],
                        start_time=data["start_time"],
                        end_time=data["end_time"],
                    )
                except DomainException as exc:
                    self.message_user(
                        request,
                        _domain_error_message(exc),
                        level=messages.ERROR,
                    )
                else:
                    self.message_user(
                        request,
                        "Bloqueo creado correctamente.",
                        level=messages.SUCCESS,
                    )
                    return HttpResponseRedirect(
                        reverse(
                            "admin:management_system_professionalblockedtime_changelist"
                        )
                    )
        else:
            form = BlockedTimeCreateForm()
        context = {
            **self.admin_site.each_context(request),
            "title": "Crear bloqueo",
            "form": form,
            "opts": self.opts,
        }
        return render(
            request,
            "admin/management_system/professionalblockedtime/create.html",
            context,
        )

    def update_blocked_time_view(self, request, object_id):
        blocked_time = self.get_object(request, unquote(object_id))
        if blocked_time is None:
            raise Http404
        if request.method == "POST":
            form = BlockedTimeUpdateForm(request.POST)
            if form.is_valid():
                data = form.cleaned_data
                try:
                    blocked_time = BlockedTimeService.update_blocked_time(
                        blocked_time_id=blocked_time.pk,
                        actor=request.user,
                        on_date=data.get("date"),
                        start_time=data.get("start_time"),
                        end_time=data.get("end_time"),
                    )
                except DomainException as exc:
                    self.message_user(
                        request,
                        _domain_error_message(exc),
                        level=messages.ERROR,
                    )
                else:
                    self.message_user(
                        request,
                        "Bloqueo actualizado correctamente.",
                        level=messages.SUCCESS,
                    )
                    return HttpResponseRedirect(
                        reverse(
                            "admin:management_system_professionalblockedtime_changelist"
                        )
                    )
        else:
            form = BlockedTimeUpdateForm(
                initial={
                    "date": blocked_time.date,
                    "start_time": blocked_time.start_time,
                    "end_time": blocked_time.end_time,
                }
            )
        context = {
            **self.admin_site.each_context(request),
            "title": "Editar bloqueo",
            "form": form,
            "blocked_time": blocked_time,
            "opts": self.opts,
        }
        return render(
            request,
            "admin/management_system/professionalblockedtime/update.html",
            context,
        )

    def delete_blocked_time_view(self, request, object_id):
        blocked_time = self.get_object(request, unquote(object_id))
        if blocked_time is None:
            raise Http404
        if request.method == "POST":
            try:
                BlockedTimeService.delete_blocked_time(
                    blocked_time.pk,
                    request.user,
                )
            except DomainException as exc:
                self.message_user(
                    request,
                    _domain_error_message(exc),
                    level=messages.ERROR,
                )
            else:
                self.message_user(
                    request,
                    "Bloqueo eliminado correctamente.",
                    level=messages.SUCCESS,
                )
                return HttpResponseRedirect(
                    reverse(
                        "admin:management_system_professionalblockedtime_changelist"
                    )
                )
        context = {
            **self.admin_site.each_context(request),
            "title": "Eliminar bloqueo",
            "blocked_time": blocked_time,
            "opts": self.opts,
        }
        return render(
            request,
            "admin/management_system/professionalblockedtime/delete.html",
            context,
        )

    @admin.action(description="Eliminar bloqueos seleccionados")
    def delete_blocked_times(self, request, queryset):
        for blocked_time in list(queryset):
            try:
                BlockedTimeService.delete_blocked_time(
                    blocked_time.pk,
                    request.user,
                )
            except DomainException as exc:
                self.message_user(
                    request,
                    f"Bloqueo #{blocked_time.pk}: {_domain_error_message(exc)}",
                    level=messages.ERROR,
                )
            else:
                self.message_user(
                    request,
                    f"Bloqueo #{blocked_time.pk} eliminado.",
                    level=messages.SUCCESS,
                )
from .services import email_services


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    # Columnas que ves en el listado
    list_display = ('username', 'email', 'first_name', 'last_name', 'role', 'is_staff')
    list_filter = BaseUserAdmin.list_filter + ('role',)
    readonly_fields = ('email_verified',)

    fieldsets = BaseUserAdmin.fieldsets + (
        ('Rol', {'fields': ('role', 'email_verified')}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('Rol', {'fields': ('role',)}),
    )

    def save_model(self, request, obj, form, change):
        old_email = None
        if change and obj.pk:
            old_email = User.objects.filter(pk=obj.pk).values_list('email', flat=True).first()
        email_changed = change and (
            (old_email or '').strip().casefold() != (obj.email or '').strip().casefold()
        )
        if email_changed:
            obj.email_verified = False
        super().save_model(request, obj, form, change)
        if email_changed:
            email_services.send_verification_email_safely(obj)

admin.site.register([
    ProfessionalProfile,
    CustomerProfile,
    Service,
    ProfessionalService,
])
