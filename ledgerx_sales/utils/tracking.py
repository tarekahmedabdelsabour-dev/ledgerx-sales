"""Live tracking: positions sent by the salesman screen, the supervisor board, and the nightly purge."""
import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, get_datetime, getdate, now_datetime, nowdate

from ledgerx_sales.utils import logic, scope, sales

MAX_TRACK_POINTS = 400


def store_ping(salesman, lat, lng, accuracy=None):
	"""Store one phone position unless tracking is off or one was stored a moment ago. Returns a small status dict."""
	s = sales.settings()
	if not cint(s.track_location):
		return {"on": False}
	if not logic.valid_coords(lat, lng):
		frappe.throw(_("Invalid location"))
	last = frappe.db.get_value("Salesman Location", {"salesman": salesman.name}, "recorded_at", order_by="recorded_at desc")
	age = (now_datetime() - get_datetime(last)).total_seconds() if last else None
	if not logic.ping_due(age, s.ping_minutes):
		return {"on": True, "stored": False}
	frappe.get_doc({"doctype": "Salesman Location", "salesman": salesman.name, "recorded_at": now_datetime(), "latitude": flt(lat),
		"longitude": flt(lng), "accuracy_m": min(max(cint(flt(accuracy)), 0), 100000) if accuracy not in (None, "") else None,
		"company": sales.company_of(salesman, s)}).insert(ignore_permissions=True)
	return {"on": True, "stored": True}


def purge_old():
	"""Daily: delete location history older than the retention period (default 30 days), in chunks."""
	days = cint(frappe.db.get_single_value("Field Sales Settings", "keep_location_days")) or 30
	cutoff = add_days(now_datetime(), -days)
	while True:
		n = frappe.db.sql("DELETE FROM `tabSalesman Location` WHERE recorded_at < %s LIMIT 5000", cutoff)
		frappe.db.commit()
		if not frappe.db.sql("SELECT 1 FROM `tabSalesman Location` WHERE recorded_at < %s LIMIT 1", cutoff):
			break


def _vehicle_position(vehicle):
	"""Latest tracker position of the salesman's vehicle, if the Fleet app is installed."""
	if not vehicle or "ledgerx_fleet" not in frappe.get_installed_apps() or not frappe.db.table_exists("Fleet GPS Position"):
		return None
	r = frappe.db.sql("SELECT latitude, longitude, position_time FROM `tabFleet GPS Position` WHERE vehicle=%s ORDER BY position_time DESC LIMIT 1", vehicle, as_dict=True)
	return r[0] if r and logic.valid_coords(r[0].latitude, r[0].longitude) else None


def _minutes_ago(when):
	return None if not when else max(0, int((now_datetime() - get_datetime(when)).total_seconds() // 60))


def board_data(date=None, salesman=None):
	"""Everything the map needs: one row per visible salesman with the freshest position (phone or vehicle),
	the day's visits and, for one chosen salesman, the day's track."""
	frappe.has_permission("Salesman", "read", throw=True)
	day = getdate(date or nowdate())
	allowed = scope.own_salesmen()
	if salesman and allowed is not None and salesman not in allowed:
		frappe.throw(_("You are not one of this supervisor's salesmen"), frappe.PermissionError)
	filters = {"status": ["in", ["Active", "On Leave"]]}
	if allowed is not None:
		filters["name"] = ["in", allowed or ["-"]]
	rows = frappe.get_all("Salesman", filters=filters, fields=["name", "salesman_name", "vehicle", "mobile_no", "supervisor", "territory"], order_by="salesman_name")
	names = [r.name for r in rows]
	visits = {}
	if names:
		for v in frappe.db.sql("""SELECT salesman, customer, status, outcome, check_in, in_latitude, in_longitude, out_of_range
			FROM `tabRoute Visit` WHERE visit_date=%s AND salesman IN %s ORDER BY check_in""", (day, names), as_dict=True):
			visits.setdefault(v.salesman, []).append(v)
	out = []
	for r in rows:
		last = frappe.db.sql("""SELECT latitude, longitude, recorded_at, accuracy_m FROM `tabSalesman Location`
			WHERE salesman=%s AND recorded_at < %s ORDER BY recorded_at DESC LIMIT 1""", (r.name, add_days(day, 1)), as_dict=True)
		pos = {"lat": last[0].latitude, "lng": last[0].longitude, "at": str(last[0].recorded_at), "source": "Phone"} if last else None
		veh = _vehicle_position(r.vehicle) if day == getdate(nowdate()) else None
		if veh and (not pos or get_datetime(veh.position_time) > get_datetime(pos["at"])):
			pos = {"lat": veh.latitude, "lng": veh.longitude, "at": str(veh.position_time), "source": "Vehicle"}
		vs = visits.get(r.name, [])
		mins = _minutes_ago(pos["at"]) if pos else None
		out.append({"name": r.name, "salesman_name": r.salesman_name, "mobile_no": r.mobile_no, "territory": r.territory,
			"position": pos, "minutes_ago": mins, "freshness": logic.freshness(mins),
			"visits_total": len(vs), "visits_done": len([x for x in vs if x.status == "Completed"]),
			"visits": [{"customer": x.customer, "status": x.status, "outcome": x.outcome, "at": str(x.check_in) if x.check_in else None,
				"lat": x.in_latitude, "lng": x.in_longitude, "out_of_range": cint(x.out_of_range)} for x in vs if logic.valid_coords(x.in_latitude, x.in_longitude)]})
	track = []
	if salesman:
		pts = frappe.db.sql("""SELECT latitude, longitude, recorded_at FROM `tabSalesman Location`
			WHERE salesman=%s AND recorded_at >= %s AND recorded_at < %s ORDER BY recorded_at""", (salesman, day, add_days(day, 1)), as_dict=True)
		track = [{"lat": p.latitude, "lng": p.longitude, "at": str(p.recorded_at)} for p in logic.thin(pts, MAX_TRACK_POINTS)]
	return {"date": str(day), "tracking_on": cint(sales.settings().track_location), "salesmen": out, "track": track,
		"scoped": allowed is not None}
