{
    "name": "Odoo Prometheus Exporter PRO",
    "version": "1.0.0",
    "summary": "Exporta métricas avanzadas de Odoo para Prometheus (seguro y compatible).",
    "description": """
Odoo Prometheus Exporter PRO
============================

Exporta métricas básicas y avanzadas de Odoo:

- odoo_up
- usuarios totales/activos
- cron jobs
- workers configurados y vivos
- latencia interna del ORM
- métricas de bus
- queue.job (si está disponible)

Diseñado para ser seguro:
- No usa server_wide_modules
- No modifica modelos core
- Maneja errores internamente para evitar 500
""",
    "author": "Baloo / IceTechnology",
    "license": "LGPL-3",
    "website": "https://github.com/osolight/odoo_prometheus_exporter_pro",
    "depends": ["base"],
    "data": [],
    "installable": True,
    "application": False,
}
