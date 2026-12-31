from rest_framework.throttling import SimpleRateThrottle


class EmailVerificationResendThrottle(SimpleRateThrottle):
    scope = 'resend_verification'

    def get_cache_key(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return None
        return self.cache_format % {
            'scope': self.scope,
            'ident': request.user.pk,
        }


class ProgressiveIPLoginThrottle(SimpleRateThrottle):
    scope = 'login'

    HARD_BLOCK_FAILURES = 10        # a partir de aquí, bloqueo duro
    FAILURE_WINDOW = 1800           # 30 min de memoria para el contador de fallos

    # ---------- identificación del cliente ----------
    def _client_ip(self, request):
        xff = request.META.get('HTTP_X_FORWARDED_FOR')
        if xff:
            return xff.split(',')[0].strip()
        return request.META.get('REMOTE_ADDR')

    def get_cache_key(self, request, view):
        ip = self._client_ip(request)
        if not ip:
            return None
        return f"throttle_login_{ip}"

    def _failures_key(self, request, view):
        ip = self._client_ip(request)
        if not ip:
            return None
        return f"login_failures_{ip}"

    # ---------- decisión en cada petición ----------
    def allow_request(self, request, view):
        fkey = self._failures_key(request, view)
        if fkey is None:
            return True

        failures = self.cache.get(fkey, 0) or 0

        # ---- 1. Bloqueo duro ----
        if failures >= self.HARD_BLOCK_FAILURES:
            self.hard_blocked = True
            return self.throttle_failure()

        # ---- 2. Rate dinámico ----
        if failures >= 5:
            self.rate = '1/min'
        elif failures >= 3:
            self.rate = '3/min'
        else:
            self.rate = '5/min'
        self.num_requests, self.duration = self.parse_rate(self.rate)

        # ---- 3. Ventana deslizante de DRF ----
        allowed = super().allow_request(request, view)

        # ---- 4. Martilleo: si fue bloqueado, cuenta como abuso ----
        if not allowed:
            self.cache.set(fkey, failures + 1, timeout=self.FAILURE_WINDOW)

        return allowed

    # ---------- cabecera Retry-After correcta cuando hay bloqueo duro ----------
    def wait(self):
        if getattr(self, 'hard_blocked', False):
            return self.FAILURE_WINDOW
        return super().wait()

    # ---------- registro de fallos  ----------
    def register_failure(self, request, view):
        fkey = self._failures_key(request, view)
        if fkey is None:
            return
        failures = (self.cache.get(fkey, 0) or 0) + 1
        self.cache.set(fkey, failures, timeout=self.FAILURE_WINDOW)
        return failures

    # ---------- reset al acertar ----------
    def reset_failures(self, request, view):
        fkey = self._failures_key(request, view)
        if fkey is None:
            return
        self.cache.delete(fkey)