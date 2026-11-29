import frappe

from ledgerx_sales.utils import tracking


@frappe.whitelist()
def board(date=None, salesman=None):
	"""Live map data for the Live Tracking page (a supervisor gets only his own salesmen)."""
	return tracking.board_data(date, salesman)
