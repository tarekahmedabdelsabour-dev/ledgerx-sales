"""Row-level scope for the salesman reports: a plain salesman sees only himself; managers and accountants see everyone."""
import frappe
from frappe import _

SEE_ALL = {"System Manager", "Sales Manager", "Accounts User", "Accounts Manager"}


SUPERVISOR = "Sales Supervisor"
# DocTypes that carry a `salesman` link and are limited for a supervisor (Salesman itself is limited by name)
SCOPED = ("Salesman", "Sales Route", "Route Visit", "Van Stock Transfer", "Salesman Cash Handover", "Salesman Settlement", "Salesman Location")


def _sees_all(user=None):
	user = user or frappe.session.user
	return user == "Administrator" or bool(SEE_ALL & set(frappe.get_roles(user)))


def supervised(user=None):
	"""Salesman records whose supervisor is this user."""
	return frappe.get_all("Salesman", filters={"supervisor": user or frappe.session.user}, pluck="name")


def own_salesmen():
	"""None = no restriction. Otherwise the Salesman records the current user may see: his own, plus his supervised salesmen
	when he holds the Sales Supervisor role (possibly empty)."""
	if _sees_all():
		return None
	names = frappe.get_all("Salesman", filters={"user": frappe.session.user}, pluck="name")
	if SUPERVISOR in frappe.get_roles():
		names = list(dict.fromkeys(names + supervised()))
	return names


def _is_limited_supervisor(user):
	return not _sees_all(user) and SUPERVISOR in frappe.get_roles(user)


def query_conditions(user=None, doctype=None):
	"""permission_query_conditions for the scoped DocTypes: a supervisor lists only his salesmen's rows."""
	user = user or frappe.session.user
	if not _is_limited_supervisor(user):
		return ""
	names = supervised(user)
	col = "name" if doctype == "Salesman" else "salesman"
	if not names:
		return "1=0"
	return "`tab{0}`.`{1}` in ({2})".format(doctype, col, ", ".join(frappe.db.escape(n) for n in names))


def has_permission(doc, ptype=None, user=None, **kwargs):
	"""Deny a supervisor access to a row of a salesman he does not supervise. Never grants anything.
	Frappe 16 treats None as a denial: True means "no objection", the role permissions still decide."""
	user = user or frappe.session.user
	if not _is_limited_supervisor(user):
		return True
	salesman = doc.name if doc.doctype == "Salesman" else doc.get("salesman")
	if salesman and salesman in supervised(user):
		return True
	return False


def _cond(doctype):
	def f(user=None):
		return query_conditions(user, doctype)
	return f


def check_filter(filters):
	"""Reject a salesman filter that is not the user's own; return the user's own names (or None)."""
	own = own_salesmen()
	if own is not None and filters.get("salesman") and filters.salesman not in own:
		frappe.throw(_("You can only see your own figures"), frappe.PermissionError)
	return own


cond_salesman = _cond("Salesman")
cond_sales_route = _cond("Sales Route")
cond_route_visit = _cond("Route Visit")
cond_van_stock_transfer = _cond("Van Stock Transfer")
cond_salesman_cash_handover = _cond("Salesman Cash Handover")
cond_salesman_settlement = _cond("Salesman Settlement")
cond_salesman_location = _cond("Salesman Location")
