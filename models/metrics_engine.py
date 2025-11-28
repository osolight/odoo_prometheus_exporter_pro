import time
import logging

from odoo import api, models

_logger = logging.getLogger(__name__)


class MetricsEngine(models.AbstractModel):
    _name = "odoo.prometheus.metrics.engine"
    _description = "Odoo Prometheus Metrics Engine (PRO)"

    @api.model
    def _safe_env_search_count(self, model_name, domain):
        """Wrapper seguro para search_count."""
        try:
            model = self.env[model_name].sudo()
            return model.search_count(domain)
        except Exception as e:
            _logger.debug("MetricsEngine: error en search_count(%s): %s", model_name, e)
            return 0

    @api.model
    def _basic_metrics(self):
        """Métricas básicas: up, usuarios totales, activos."""
        lines = []

        # Odoo vivo
        lines.append("# HELP odoo_up 1 if Odoo is running")
        lines.append("# TYPE odoo_up gauge")
        lines.append("odoo_up 1")

        # Usuarios
        total = self._safe_env_search_count("res.users", [])
        active = self._safe_env_search_count("res.users", [("active", "=", True)])

        lines.append("# HELP odoo_users_total Total de usuarios")
        lines.append("# TYPE odoo_users_total gauge")
        lines.append(f"odoo_users_total {total}")

        lines.append("# HELP odoo_users_active Usuarios activos")
        lines.append("# TYPE odoo_users_active gauge")
        lines.append(f"odoo_users_active {active}")

        return lines

    @api.model
    def _cron_metrics(self):
        """Métricas relacionadas con ir.cron."""
        lines = []

        try:
            cron_model = self.env["ir.cron"].sudo()
        except Exception as e:
            _logger.debug("MetricsEngine: ir.cron no disponible: %s", e)
            return lines

        try:
            total = cron_model.search_count([])
            running = cron_model.search_count([("running", "=", True)])
            pending = cron_model.search_count([("nextcall", ">", fields.Datetime.now())])
        except Exception as e:
            _logger.debug("MetricsEngine: error consultando ir.cron: %s", e)
            total = running = pending = 0

        lines.append("# HELP odoo_cron_total Total de cron jobs")
        lines.append("# TYPE odoo_cron_total gauge")
        lines.append(f"odoo_cron_total {total}")

        lines.append("# HELP odoo_cron_running Cron jobs en ejecución")
        lines.append("# TYPE odoo_cron_running gauge")
        lines.append(f"odoo_cron_running {running}")

        lines.append("# HELP odoo_cron_pending Cron jobs pendientes (nextcall > ahora)")
        lines.append("# TYPE odoo_cron_pending gauge")
        lines.append(f"odoo_cron_pending {pending}")

        return lines

    @api.model
    def _workers_metrics(self):
        """Métricas relacionadas con workers (configurados vs esperados)."""
        lines = []

        try:
            icp = self.env["ir.config_parameter"].sudo()
            workers_raw = icp.get_param("workers", default="0") or "0"
        except Exception as e:
            _logger.debug("MetricsEngine: error leyendo workers: %s", e)
            workers_raw = "0"

        try:
            workers_configured = int(workers_raw)
        except Exception:
            workers_configured = 0

        # Por simplicidad: consideramos que si workers_configured == 0 usamos modo single worker
        # y marcamos alive=1
        workers_alive = 1 if workers_configured == 0 else workers_configured
        workers_expected = workers_configured if workers_configured > 0 else 1

        workers_lost = max(0, workers_expected - workers_alive)
        workers_zombie = 0  # Para evitar lógica compleja de inspección de procesos

        lines.append("# HELP odoo_workers_configured Workers configurados en Odoo")
        lines.append("# TYPE odoo_workers_configured gauge")
        lines.append(f"odoo_workers_configured {workers_configured}")

        lines.append("# HELP odoo_workers_alive Workers considerados vivos")
        lines.append("# TYPE odoo_workers_alive gauge")
        lines.append(f"odoo_workers_alive {workers_alive}")

        lines.append("# HELP odoo_workers_expected Workers esperados por configuración")
        lines.append("# TYPE odoo_workers_expected gauge")
        lines.append(f"odoo_workers_expected {workers_expected}")

        lines.append("# HELP odoo_workers_lost Workers faltantes (esperados - vivos)")
        lines.append("# TYPE odoo_workers_lost gauge")
        lines.append(f"odoo_workers_lost {workers_lost}")

        lines.append("# HELP odoo_workers_zombie Workers zombie detectados (placeholder)")
        lines.append("# TYPE odoo_workers_zombie gauge")
        lines.append(f"odoo_workers_zombie {workers_zombie}")

        return lines

    @api.model
    def _orm_latency_metrics(self):
        """Mide latencia interna del ORM haciendo una query mínima."""
        lines = []

        start = time.monotonic()
        try:
            # Operación mínima: buscar un usuario
            self.env["res.users"].sudo().search([], limit=1)
        except Exception as e:
            _logger.debug("MetricsEngine: error midiendo latencia ORM: %s", e)
        elapsed = (time.monotonic() - start) * 1000.0  # ms

        # Definimos un histograma manual con buckets fijos
        buckets = [1, 2, 5, 10, 25, 50, 100, 500]
        counts = {}
        for b in buckets:
            counts[b] = 1 if elapsed <= b else 0

        lines.append("# HELP odoo_internal_latency_ms Latencia de operación interna ORM en ms")
        lines.append("# TYPE odoo_internal_latency_ms histogram")
        cum = 0
        for b in buckets:
            cum = max(cum, counts[b])
            lines.append(f'odoo_internal_latency_ms_bucket{{le="{b}.0"}} {cum}')
        lines.append('odoo_internal_latency_ms_bucket{le="+Inf"} 1')
        lines.append(f"odoo_internal_latency_ms_count 1")
        lines.append(f"odoo_internal_latency_ms_sum {elapsed}")
        lines.append("# HELP odoo_internal_latency_ms_created Epoch de la última medición de latencia")
        lines.append("# TYPE odoo_internal_latency_ms_created gauge")
        lines.append(f"odoo_internal_latency_ms_created {int(time.time())}")

        return lines

    @api.model
    def _bus_metrics(self):
        """Métricas relacionadas con el bus (si existe)."""
        lines = []

        try:
            if "bus.bus" not in self.env:
                return lines
        except Exception:
            return lines

        try:
            Bus = self.env["bus.bus"].sudo()
            total_channels = Bus.search_count([])

            # Intentar obtener el último mensaje (depende del diseño, esto es best effort)
            last_msg_id = 0
            last = Bus.search([], order="id desc", limit=1)
            if last:
                last_msg_id = last.id

            errors = 0  # placeholder, a menos que quieras almacenar errores en algún lado
        except Exception as e:
            _logger.debug("MetricsEngine: error obteniendo métricas de bus: %s", e)
            total_channels = 0
            last_msg_id = 0
            errors = 1

        lines.append("# HELP odoo_bus_channels_total Total de canales en el bus")
        lines.append("# TYPE odoo_bus_channels_total gauge")
        lines.append(f"odoo_bus_channels_total {total_channels}")

        lines.append("# HELP odoo_bus_last_message_id Último ID de mensaje en el bus")
        lines.append("# TYPE odoo_bus_last_message_id gauge")
        lines.append(f"odoo_bus_last_message_id {last_msg_id}")

        lines.append("# HELP odoo_bus_errors_total Errores detectados al consultar el bus")
        lines.append("# TYPE odoo_bus_errors_total gauge")
        lines.append(f"odoo_bus_errors_total {errors}")

        # Latencia dummy 0 por ahora (sin ping activo)
        lines.append("# HELP odoo_bus_latency_ms Latencia estimada para el bus (placeholder)")
        lines.append("# TYPE odoo_bus_latency_ms histogram")
        lines.append('odoo_bus_latency_ms_bucket{le="1.0"} 0')
        lines.append('odoo_bus_latency_ms_bucket{le="2.0"} 0')
        lines.append('odoo_bus_latency_ms_bucket{le="5.0"} 0')
        lines.append('odoo_bus_latency_ms_bucket{le="10.0"} 0')
        lines.append('odoo_bus_latency_ms_bucket{le="20.0"} 0')
        lines.append('odoo_bus_latency_ms_bucket{le="50.0"} 0')
        lines.append('odoo_bus_latency_ms_bucket{le="100.0"} 0')
        lines.append('odoo_bus_latency_ms_bucket{le="200.0"} 0')
        lines.append('odoo_bus_latency_ms_bucket{le="+Inf"} 0')
        lines.append("odoo_bus_latency_ms_count 0")
        lines.append("odoo_bus_latency_ms_sum 0")
        lines.append("# HELP odoo_bus_latency_ms_created Epoch de la última medición de latencia de bus")
        lines.append("# TYPE odoo_bus_latency_ms_created gauge")
        lines.append(f"odoo_bus_latency_ms_created {int(time.time())}")

        return lines

    @api.model
    def _queue_metrics(self):
        """Métricas relacionadas con queue.job si el módulo está instalado."""
        lines = []

        try:
            if "queue.job" not in self.env:
                return lines
        except Exception:
            return lines

        try:
            Job = self.env["queue.job"].sudo()
            pending = Job.search_count([("state", "=", "pending")])
            done = Job.search_count([("state", "=", "done")])
            failed = Job.search_count([("state", "=", "failed")])
        except Exception as e:
            _logger.debug("MetricsEngine: error obteniendo métricas de queue.job: %s", e)
            pending = done = failed = 0

        lines.append("# HELP odoo_queue_jobs_pending Trabajos pendientes en queue.job")
        lines.append("# TYPE odoo_queue_jobs_pending gauge")
        lines.append(f"odoo_queue_jobs_pending {pending}")

        lines.append("# HELP odoo_queue_jobs_done Trabajos completados en queue.job")
        lines.append("# TYPE odoo_queue_jobs_done gauge")
        lines.append(f"odoo_queue_jobs_done {done}")

        lines.append("# HELP odoo_queue_jobs_failed Trabajos fallidos en queue.job")
        lines.append("# TYPE odoo_queue_jobs_failed gauge")
        lines.append(f"odoo_queue_jobs_failed {failed}")

        return lines

    @api.model
    def collect_all_metrics(self):
        """Construye todas las métricas como texto Prometheus."""
        lines = []
        try:
            lines.extend(self._basic_metrics())
            lines.extend(self._cron_metrics())
            lines.extend(self._workers_metrics())
            lines.extend(self._orm_latency_metrics())
            lines.extend(self._bus_metrics())
            lines.extend(self._queue_metrics())
        except Exception as e:
            _logger.exception("MetricsEngine: error inesperado generando métricas: %s", e)
            # Siempre devolver al menos odoo_up=0 si algo rompe muy duro
            lines = [
                "# HELP odoo_up 1 if Odoo is running",
                "# TYPE odoo_up gauge",
                "odoo_up 0",
            ]
        return "\n".join(lines)
