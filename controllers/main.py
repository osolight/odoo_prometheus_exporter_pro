from odoo import http
from odoo.http import Response, request
import logging

_logger = logging.getLogger(__name__)


class PrometheusExporterPro(http.Controller):

    @http.route("/metrics", auth="public", type="http", methods=["GET"], csrf=False)
    def metrics(self, **kwargs):
        """Endpoint principal para Prometheus."""
        try:
            engine = request.env["odoo.prometheus.metrics.engine"].sudo()
            payload = engine.collect_all_metrics()
        except Exception as e:
            _logger.exception("Error en /metrics: %s", e)
            payload = "# HELP odoo_up 1 if Odoo is running\n# TYPE odoo_up gauge\nodoo_up 0\n"

        return Response(payload, content_type="text/plain; charset=utf-8")
