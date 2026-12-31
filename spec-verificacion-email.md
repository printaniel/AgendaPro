# Spec: verificación de email

Repositorio: AgendaPro (revisado en el commit 2ce9d0f). Stack: Django, DRF, PostgreSQL, PyTest.

## Objetivo
Un cliente no puede crear citas hasta demostrar que lee los correos de su dirección.

## Fuera de alcance
Límite de citas por cliente (otra spec), proveedor real de email, pantallas o botones, throttling de registro y reservas, CAPTCHA.

## Requisitos

### 1. Modelo (`management_system/models.py`)
- `User.email_verified = BooleanField(default=False)`, con migración. No hace falta migración de datos: no hay usuarios que conservar.
- Email único por tipo de usuario, sin distinguir mayúsculas: `UniqueConstraint(Lower("email"), "role", condition=~Q(email=""), name="unique_email_per_role")`.
- `UserRegisterSerilizer` y `UserUpdateSerializer` rechazan con 400 un email ya usado por otro usuario del mismo `role` (cliente con cliente, profesional con profesional). Un profesional sí puede usar su email para crear además una cuenta de cliente, y viceversa.
- En el registro, el `role` lo fija la vista (`serializer.save(role=...)`), así que hay que pasárselo al serializer (por ejemplo en `context`) para validarlo.
- Cada cuenta se verifica por separado: verificar una no verifica la otra.

### 2. Token
- `django.core.signing.dumps({"uid": user.pk, "email": user.email}, salt="email-verification")`.
- Se lee con `signing.loads(..., max_age=EMAIL_VERIFICATION_TIMEOUT)`; nuevo setting con valor de 20 minutos.
- El token solo vale si el email que contiene es el email actual del usuario.
- No usar ni cambiar `PASSWORD_RESET_TIMEOUT`.

### 3. Envío
- Reutilizar `send_email` de `services/email_services.py`, con plantilla `templates/emails/email_verification.txt`.
- El enlace se arma con un setting `BACKEND_BASE_URL` (por defecto `http://localhost:8000`), no con la cabecera Host.
- Se envía al registrarse, tanto en `CustomerCreateView` como en `ProfessionalCreateView`.
- Si el envío falla (`EmailSendError`), el registro se completa igual.
- Se mantiene el backend de consola.

### 4. Endpoints (`management_system/urls.py`)
| Método y ruta | Permiso | Respuesta |
|---|---|---|
| `GET /api/auth/verify-email/<token>/` | `AllowAny` | 200 y `email_verified=True`; también 200 si ya estaba verificado. 400 si el token es inválido, caducó, el email cambió o el usuario está inactivo |
| `POST /api/auth/resend-verification/` | `IsAuthenticated` | 204 y envía un enlace nuevo al email actual. 204 sin enviar nada si ya está verificado |

El reenvío usa un throttle propio por usuario de `1/min` (429 al superarlo). El throttle por defecto solo limita anónimos.

### 5. Bloqueo de la reserva
- Permiso nuevo en `api/permissions.py`, aplicado a `AppointmentCreateView` junto con `IsAuthenticated`.
- Si `role == customer`, no es staff y `email_verified` es falso: 403 con un mensaje claro.
- No afecta a: citas creadas por un profesional, iniciar sesión, ver, editar o cancelar citas.

### 6. Cambio de email
- En `UserUpdateSerializer.update`, si el email cambia de verdad (comparando sin mayúsculas), `email_verified=False`.
- Enviar el mismo email no cambia nada.
- En el admin de Django, cambiar el email también pone `email_verified=False`. El campo se muestra como solo lectura.
- Al cambiar el email, desde la API o desde el admin, se envía automáticamente el correo de verificación a la nueva dirección.
- Si el envío falla (`EmailSendError`), el cambio se guarda igual y el usuario puede usar el reenvío.

## Tests
- `UserFactory` debe crear usuarios con `email_verified=True`, para no romper los tests de citas.
- El registro de cliente y de profesional envía un correo con enlace (`mail.outbox`).
- Token válido verifica; token alterado, caducado o de un email anterior devuelve 400.
- Cliente sin verificar recibe 403 al reservar y no se crea la cita; verificado recibe 201.
- Un profesional sin verificar puede crear citas.
- Cambiar el email quita la verificación y envía un correo a la nueva dirección (`mail.outbox`), tanto para cliente como para profesional.
- El enlace de ese correo verifica el email nuevo; el enlace anterior devuelve 400.
- Enviar el mismo email, aunque cambien las mayúsculas, no quita la verificación ni envía correo.
- Cambiar el email desde el admin también envía el correo.
- Si el envío falla al cambiar el email, el cambio se guarda y la cuenta queda sin verificar.
- Reenvío: envía, respeta el throttle y no envía si ya está verificado.
- Email duplicado dentro del mismo tipo, incluso con otras mayúsculas, devuelve 400 al registrar y al editar.
- El mismo email en una cuenta de cliente y otra de profesional se acepta.

## Criterios de aceptación
- Toda la suite pasa contra PostgreSQL.
- El flujo registro → enlace en consola → verificación → reserva funciona en local.
