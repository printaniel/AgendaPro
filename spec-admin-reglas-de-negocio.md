# Especificación: el admin de Django respeta las reglas de negocio

Repositorio: AgendaPro. Base revisada: commit 2ce9d0f.

## Objetivo
El admin (usuario `is_staff`) puede resolver problemas, pero **nunca** puede saltarse una regla de negocio. Todo cambio en citas, jornadas y bloqueos hecho desde `/admin` pasa por los mismos servicios que la API.

## 1. Citas (`AppointmentAdmin`)
- Listado y detalle de solo lectura. Sin edición directa.
- Sin borrado, ni individual ni masivo (`has_delete_permission` devuelve `False`). El historial se conserva.
- Sin el alta estándar de Django.
- Operaciones disponibles:
  - **Crear:** formulario (cliente, profesional, servicio, inicio) que llama a `AppointmentService.create_appointment` con un `CreateAppointmentCommand`. Los selectores solo ofrecen clientes y profesionales activos según su `role`; el servicio no lo comprueba.
  - **Reprogramar:** formulario con la nueva fecha que llama a `AppointmentService.edit_appointment`.
  - **Cancelar:** acción que llama a `AppointmentService.cancel_appointment`. Se mantiene la regla actual: con menos de 2 h queda `late_cancelled`. No se registra quién canceló ni por qué.
- No se puede cambiar cliente, profesional ni servicio de una cita: se cancela y se crea otra.

## 2. Cambios en `AppointmentService`
- `edit_appointment` acepta usuarios `is_staff`, además de `customer` y `professional`.
- `edit_appointment` rechaza una fecha nueva en el pasado, para todos los usuarios.
- `create_appointment` aplica la misma validación de fecha pasada. Hoy solo la hace el serializer, así que el admin podría saltársela.
- Nueva excepción de dominio para la fecha pasada, registrada como 400 en `exception_handler.py`.

## 3. Restricción en la base de datos
- `ExclusionConstraint` en `Appointment`: mismo `professional` y rangos `TSTZRANGE(start_at, end_at, '[)')` solapados, solo con `status='confirmed'`.
- Migración solo para PostgreSQL, como `AddExclusionConstraintPostgresOnly` en la 0016. `btree_gist` ya está instalado.
- Antes de aplicarla, comprobar que no haya citas confirmadas solapadas. Si las hay, informar y **no** modificarlas automáticamente.
- En crear y reprogramar, traducir el `IntegrityError` de esta restricción a `AppointmentConflict` (con `transaction.atomic()` anidado, como en los bloqueos).
- El manejador de la API no debe devolver `str(exc)` ante un `IntegrityError`.

## 4. Jornadas (`WorkTimeSlot`)
- Sin alta, edición ni borrado directos en el admin.
- Operación **Editar jornada** por profesional: reemplaza la semana completa llamando a `WorkTimeSlotService.replace_work_days`.
- Validar la entrada con `WorkScheduleSerializer`: los intervalos solapados solo se comprueban ahí, no en el servicio.
- Si hay citas futuras confirmadas en conflicto, rechazar y mostrar cuáles (`WorkDayConflict.conflicts`).

## 5. Bloqueos (`ProfessionalBlockedTime`)
- Sin alta, edición ni borrado directos en el admin.
- Operaciones que llaman a `BlockedTimeService.create_blocked_time`, `update_blocked_time` y `delete_blocked_time`. El borrado masivo de Django queda desactivado.

## 6. Errores en el admin
Toda `DomainException` se muestra como mensaje legible en el formulario o la acción, nunca como error 500. En acciones sobre varias filas, un fallo no detiene las demás.

## 7. Pruebas (PostgreSQL, `docker compose`)
- El admin no puede editar ni borrar citas, jornadas ni bloqueos por las vías estándar, incluido el envío directo por POST.
- Crear, reprogramar y cancelar desde el admin funcionan y respetan jornada, bloqueos y solapamientos.
- Fecha pasada rechazada al crear y al reprogramar, desde la API y desde el admin.
- Un usuario staff puede reprogramar.
- Cambiar la jornada con citas pendientes se rechaza desde el admin.
- La base de datos rechaza dos citas confirmadas solapadas creadas directamente con el ORM, y acepta citas consecutivas o sobre una cancelada.
- Toda la suite existente sigue pasando.

## Fuera de alcance
Excepciones autorizadas a las reglas, auditoría de cancelaciones, marcar `completed` o `no_show`, emails al reprogramar o cancelar, y la gestión de usuarios y servicios en el admin.
