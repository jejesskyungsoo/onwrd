"""Browser imports use ONWRD record validation and explicit business keys."""

from .schema import f

UPDATE_ONLY = {"project_stages"}


def import_fields(resource):
    fields = [field for field in resource.fields if field.visible and field.editable]
    if resource.table.name in UPDATE_ONLY:
        return [
            f("id", "ID tahap", "integer", required=True), f("version", "Versi", "integer", required=True),
            *fields,
        ]
    return fields


IMPORT_KEYS = {
    "portfolios": ("code",),
    "subportfolios": ("portfolio_id", "code"),
    "org_units": ("code",),
    "industry_sectors": ("code",),
    "services": ("code",),
    "customers": (),
    "customer_sites": ("customer_id", "name"),
    "contacts": (),
    "employees": ("npp",),
    "competencies": (),
    "training_records": ("employee_id", "title", "start_on"),
    "service_requirements": (),
    "calendar_days": ("day",),
    "work_catalog": ("service_id", "kind", "name"),
    "orders": ("erp_no",),
    "products": (),
    "assignments": (),
    "project_stages": ("id",),
    "activities": (),
    "workload_plans": ("assignment_id", "work_day"),
    "workload_estimates": (),
    "workload_allocations": ("estimate_id", "assignment_id", "work_day"),
    "certificates": ("number",),
    "prospects": (),
    "expiry_rules": ("days",),
    "account_plans": (),
    "service_eligibility": ("service_id", "sector_id", "stage"),
    "customer_service_reviews": ("customer_id", "rule_id"),
    "followups": (),
    "quotations": ("number",),
    "revenue_targets": ("portfolio_id", "month"),
    "annual_revenue_targets": ("portfolio_id", "year"),
    "revenue_actuals": ("reference",),
    "revenue_forecasts": ("reference",),
    "pad": ("reference",),
    "project_costs": ("reference",),
    "project_cost_reviews": ("order_id", "month"),
    "backlog_recognition": ("order_id",),
    "forecast_scenarios": ("name",),
    "invoices": ("number",),
    "payments": ("reference",),
    "invoice_allocations": ("invoice_id", "pad_id"),
}
