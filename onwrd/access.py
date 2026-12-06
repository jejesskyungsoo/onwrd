"""Row access for accounts with an explicit unit, portfolio, or person scope."""

from contextvars import ContextVar

from sqlalchemy import and_, exists, false, or_, select, true

from . import schema as s

actor = ContextVar("onwrd_actor", default=None)


def restriction(user=None):
    user = actor.get() if user is None else user
    if user and user["role"] != "admin" and (
        user.get("scope_unit_id") or user.get("scope_portfolio_id") or user.get("scope_personal")
    ):
        return user
    return None


def order_access(columns, user=None):
    user = restriction(user)
    if not user:
        return true()
    clauses = []
    if user.get("scope_unit_id"):
        clauses.append(columns.unit_id == user["scope_unit_id"])
    if user.get("scope_portfolio_id"):
        clauses.append(columns.portfolio_id == user["scope_portfolio_id"])
    if user.get("scope_personal"):
        person = user.get("employee_id")
        t = s.order_team.alias("access_team").c
        a = s.assignment.alias("access_assignment").c
        clauses.append(or_(
            columns.pic_id == person,
            exists(select(t.id).where(t.order_id == columns.id, t.employee_id == person)),
            exists(select(a.id).where(a.order_id == columns.id, a.employee_id == person, a.archived.is_(False))),
        ) if person else false())
    return and_(*clauses)


def order_links(column, user):
    o = s.order.alias("accessible_orders").c
    return exists(select(o.id).where(o.id == column, order_access(o, user)))


def employee_access(c, user):
    clauses = []
    person = user.get("employee_id") if user.get("scope_personal") else None
    if user.get("scope_personal"):
        clauses.append(c.id == person if person else false())
    if user.get("scope_unit_id"):
        clauses.append(c.unit_id == user["scope_unit_id"])
    if user.get("scope_portfolio_id"):
        clauses.append(c.portfolio_id == user["scope_portfolio_id"])
    return and_(*clauses)


def child_links(column, parent, user):
    return exists(select(parent.c.id).where(parent.c.id == column, visible(parent, user)).correlate_except(parent))


def visible(table, user=None):
    from .common import can_access, policy_allows

    principal = actor.get() if user is None else user
    resource = s.RESOURCES.get(table.name)
    if principal and resource and not policy_allows(resource, principal):
        return false()
    if table in (s.customer_legal_document, s.task_letter):
        parent, key = (s.customer, "customer_id") if table is s.customer_legal_document else (s.order, "order_id")
        if principal and not can_access(s.RESOURCES[parent.name], principal):
            return false()
        return exists(select(parent.c.id).where(
            parent.c.id == table.c[key], parent.c.archived.is_(False), visible(parent, principal),
        ).correlate_except(parent))
    if table is s.action_item:
        if principal is None:
            return true()
        c = table.c
        parents = (s.order, s.certificate, s.employee, s.competency, s.prospect, s.invoice, s.revenue_target, s.ledger)
        allowed_entities = [and_(c.entity == parent.name, child_links(c.entity_id, parent, principal))
                            for parent in parents if can_access(s.RESOURCES[parent.name], principal)]
        return or_(*allowed_entities) if allowed_entities else false()
    user = restriction(principal)
    if not user:
        return true()
    c = table.c
    port = user.get("scope_portfolio_id")
    unit = user.get("scope_unit_id")
    personal = user.get("scope_personal")
    if table is s.order:
        return order_access(c, user)
    if table is s.employee:
        return employee_access(c, user)
    if table is s.unit:
        return c.id == unit if unit else true()
    if table is s.portfolio:
        return c.id == port if port else true()
    if table in (s.service, s.subportfolio, s.account):
        return c.portfolio_id == port if port else true()
    if table in (s.work_catalog, s.service_requirement, s.workflow):
        return child_links(c.service_id, s.service, user)
    if table in (s.workflow_step, s.document_master):
        return child_links(c.workflow_id, s.workflow, user)
    if table in (s.calendar, s.workload_policy):
        return true()
    if table is s.customer:
        o = s.order.alias("accessible_customers").c
        linked = exists(select(o.id).where(o.customer_id == c.id, order_access(o, user)))
        return or_(linked, c.unit_id == unit) if unit and not (personal or port) else linked
    if table in (s.contact, s.customer_site):
        customer = child_links(c.customer_id, s.customer, user)
        return and_(customer, or_(c.unit_id.is_(None), c.unit_id == unit)) if table is s.customer_site and unit else customer
    if table in (s.sector, s.expiry_rule, s.forecast_scenario):
        return true()
    if table is s.forecast_snapshot:
        return and_(*([c.scope_unit_id == unit] if unit else []), *([c.scope_portfolio_id == port] if port else []),
                    *([c.user_id == user["id"]] if personal else []))
    if table is s.account_plan:
        return child_links(c.customer_id, s.customer, user)
    if table is s.service_eligibility:
        return child_links(c.service_id, s.service, user)
    if table is s.customer_service_review:
        return and_(child_links(c.customer_id, s.customer, user), child_links(c.rule_id, s.service_eligibility, user))
    if table is s.customer_identity_review:
        return and_(child_links(c.customer_id, s.customer, user), child_links(c.candidate_id, s.customer, user))
    if table is s.workload_allocation:
        return and_(child_links(c.estimate_id, s.workload_estimate, user), child_links(c.assignment_id, s.assignment, user))
    if table is s.ledger:
        from .biu import ledger_order_match

        clauses = []
        if unit:
            clauses.append(c.unit_id == unit)
        if port:
            mapping = s.account.alias("accessible_account_mappings").c
            clauses.append(exists(select(mapping.id).where(
                mapping.account_code == c.account_code, mapping.source_type == c.kind,
                mapping.portfolio_id == port, mapping.archived.is_(False),
            )))
        if personal:
            o = s.order.alias("accessible_ledger_orders").c
            clauses.append(exists(select(o.id).where(ledger_order_match(c, o), order_access(o, user))))
        return and_(*clauses)
    if table in (s.revenue_target, s.annual_target):
        return c.portfolio_id == port if port and not (unit or personal) else false()
    if table in (s.revenue_actual, s.revenue_forecast):
        linked = order_links(c.order_id, user)
        return or_(linked, and_(c.order_id.is_(None), c.portfolio_id == port)) if port and not (unit or personal) else linked
    if table is s.certificate:
        return or_(order_links(c.order_id, user), child_links(c.product_id, s.product, user))
    if table is s.assignment:
        linked = order_links(c.order_id, user)
        return and_(linked, c.employee_id == user.get("employee_id")) if personal else linked
    if table is s.prospect:
        linked = or_(order_links(c.converted_order_id, user), child_links(c.customer_id, s.customer, user))
        service = child_links(c.service_id, s.service, user)
        return and_(linked, service, c.pic_id == user.get("employee_id")) if personal else and_(linked, service)
    if table is s.fte_observation:
        f = s.fte_order_link.c
        order_link = exists(select(f.observation_id).where(
            f.observation_id == c.id, order_links(f.order_id, user),
        ))
        if personal:
            return and_(c.employee_id == user.get("employee_id"), order_link) if (port or unit) else c.employee_id == user.get("employee_id")
        return order_link
    if table is s.source_reference:
        return order_links(c.source_data["order_id"].as_integer(), user)
    if table is s.ledger_review:
        return child_links(c.ledger_id, s.ledger, user)
    for field, parent in (
        ("assignment_id", s.assignment), ("certificate_id", s.certificate),
        ("document_id", s.document), ("stage_id", s.stage),
        ("invoice_id", s.invoice), ("pad_id", s.pad), ("prospect_id", s.prospect),
    ):
        if field in c and "order_id" not in c:
            return child_links(c[field], parent, user)
    if "order_id" in c:
        return order_links(c.order_id, user)
    if "employee_id" in c and table is not s.users:
        return child_links(c.employee_id, s.employee, user)
    return false()
