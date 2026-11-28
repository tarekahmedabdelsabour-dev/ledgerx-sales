"""Demo data for the Field Sales app: salesmen (with their own users, van warehouses and cash accounts), routes, shops with GPS
locations, a week of visits, van sales (cash and credit), collections, cash handovers, closed days (settlements) and today's open day.

    bench --site mysite.localhost execute ledgerx_sales.demo.run

Run ledgerx.demo.foundation first (company, employees, items, warehouses). Take a backup first.
Idempotent: every record is looked up by its natural key (or a request id) before it is created. Every step commits on its own and reports its
result; failures are logged in Error Log under titles starting 'Demo sales'. Run as Administrator (bench execute does).
Everything is posted in the company of Field Sales Settings (LedgerX Egypt when that is empty): the settings hold one company, one cash parent
account and one main warehouse, so the demo is a single-company one.
History: stock is received 20 days back, the vans are loaded 8 days back, and the last six working days are visits, sales, collections,
handovers and a closed day each; today is left open (cash in hand, a pending handover, a draft stock request, planned visits).

Demo users: three users are created (one per salesman) with the password below and the roles Field Salesman and Sales User. Open
/salesman as one of them for the phone screen, or the Field Sales reports (a salesman sees only his own figures). The password is only
set on users this script creates; existing users are never touched.
"""
import frappe
from frappe.utils import add_days, flt, get_datetime, getdate, nowdate

from ledgerx.shared import run_each
from ledgerx_sales.utils import logic, sales

EGYPT = "LedgerX Egypt"
DEMO_PASSWORD = "LedgerX@Demo2026"
DOMAIN = "ledgerx-demo.com"
PRICE_LIST = "Field Sales Price List"
HISTORY_DAYS = 6
LOAD_DAYS_BACK = 8
STOCK_DAYS_BACK = 20
MARK = "Demo field sales"

# item, price (company currency), cost
ITEMS = [("LX-PAPER", 250, 175), ("LX-INK", 420, 294), ("LX-CHAIR", 1800, 1260), ("LX-PRINTER", 6500, 4550), ("LX-DESK", 3200, 2240)]
MAIN_STOCK = {"LX-PAPER": 1200, "LX-INK": 500, "LX-CHAIR": 200, "LX-PRINTER": 100, "LX-DESK": 100}
VAN_LOAD = {"LX-PAPER": 200, "LX-INK": 80, "LX-CHAIR": 40, "LX-PRINTER": 20, "LX-DESK": 20}
TODAY_LOAD = {"LX-PAPER": 40, "LX-INK": 20}

# slot, branch (HR), route, salesman mobile, credit, max discount, target, commission %, basis, employee index in branch
SALESMEN = [
	dict(slot="cairo1", branch="Cairo", mobile="+201001234501", credit=1, disc=10, target=150000, comm=2, basis="Collected", route="Maadi and Nasr City Route"),
	dict(slot="giza1", branch="Giza", mobile="+201001234502", credit=1, disc=8, target=120000, comm=1.5, basis="Invoiced", route="Giza and Dokki Route"),
	dict(slot="alex1", branch="Alexandria", mobile="+201001234503", credit=0, disc=5, target=100000, comm=2.5, basis="Collected", route="Alexandria Corniche Route"),
]

# customer, slot, area, lat, lng
CUSTOMERS = [
	("Al Salam Supermarket", "cairo1", "Maadi", 29.9602, 31.2569),
	("Nile Fresh Grocery", "cairo1", "Maadi Degla", 29.9667, 31.2760),
	("Heliopolis Mini Market", "cairo1", "Heliopolis", 30.0912, 31.3223),
	("Nasr City Superstore", "cairo1", "Nasr City", 30.0561, 31.3300),
	("Zamalek Corner Shop", "cairo1", "Zamalek", 30.0626, 31.2197),
	("Dokki Family Market", "giza1", "Dokki", 30.0384, 31.2118),
	("Mohandessin Trade Center", "giza1", "Mohandessin", 30.0561, 31.2000),
	("Haram Office Supplies", "giza1", "Al Haram", 29.9870, 31.1620),
	("Sheikh Zayed Stationery", "giza1", "Sheikh Zayed", 30.0131, 30.9876),
	("Smouha Mart", "alex1", "Smouha", 31.2156, 29.9418),
	("Corniche Stationery", "alex1", "Corniche", 31.2001, 29.8970),
	("Gleem Office Center", "alex1", "Gleem", 31.2330, 29.9650),
	("Sidi Bishr Supplies", "alex1", "Sidi Bishr", 31.2615, 29.9900),
]

# what a visit sells (item, qty); picked by a rotating index
COMBOS = [
	[("LX-PAPER", 12), ("LX-INK", 4)],
	[("LX-CHAIR", 2)],
	[("LX-PRINTER", 1), ("LX-PAPER", 5)],
	[("LX-INK", 6), ("LX-PAPER", 8)],
	[("LX-DESK", 1), ("LX-CHAIR", 2)],
]


def _say(msg):
	print(msg)


def _insert(doc):
	return frappe.get_doc(doc).insert(ignore_permissions=True)


def _settings_doc():
	return frappe.get_doc("Field Sales Settings")


def _company():
	return _settings_doc().company or EGYPT


def _abbr():
	return frappe.get_cached_value("Company", _company(), "abbr")


def _slots():
	return [s["slot"] for s in SALESMEN]


def _cfg(slot):
	return next(s for s in SALESMEN if s["slot"] == slot)


def _email(slot):
	return f"sales.{slot}@{DOMAIN}"


def _salesman_name(slot):
	return frappe.db.get_value("Salesman", {"user": _email(slot)}, "name")


def _group(doctype, field, preferred):
	return preferred if frappe.db.exists(doctype, preferred) else frappe.db.get_value(doctype, {"is_group": 0}, "name")


def _territory():
	return "Egypt" if frappe.db.exists("Territory", "Egypt") else frappe.db.get_value("Territory", {"is_group": 0}, "name")


def _cost_center():
	s = _settings_doc()
	return s.cost_center or frappe.db.get_value("Company", _company(), "cost_center")


def _workdays():
	"""Dates (oldest first) of the history days, Fridays left out; each as (offset, date)."""
	out = []
	for off in range(HISTORY_DAYS + 1, 0, -1):
		d = getdate(add_days(nowdate(), -off))
		if d.weekday() != 4:
			out.append((off, d))
	return out


# ------------------------------------------------------------------ settings and masters
def _settings(_x):
	"""Fill Field Sales Settings only where empty."""
	s = _settings_doc()
	company = s.company or EGYPT
	if not frappe.db.exists("Company", company):
		frappe.throw(f"Company {company} is missing. Run ledgerx.demo.foundation first.")
	updates = {}
	if not s.company:
		updates["company"] = company
	abbr = frappe.get_cached_value("Company", company, "abbr")
	if not s.cost_center:
		cc = f"Cairo - {abbr}"
		updates["cost_center"] = cc if frappe.db.exists("Cost Center", cc) else frappe.db.get_value("Company", company, "cost_center")
	if not s.cash_parent_account:
		updates["cash_parent_account"] = frappe.db.get_value("Account", {"company": company, "account_name": "Cash In Hand", "is_group": 1})
	if not s.cashier_account:
		updates["cashier_account"] = frappe.db.get_value("Account", {"company": company, "account_name": "Cash", "is_group": 0})
	if not s.main_warehouse:
		wh = f"Cairo Store - {abbr}"
		if not frappe.db.exists("Warehouse", wh):
			wh = "Field Sales Main Store - " + abbr
			if not frappe.db.exists("Warehouse", wh):
				_insert({"doctype": "Warehouse", "warehouse_name": "Field Sales Main Store", "company": company})
		updates["main_warehouse"] = wh
	if not s.default_price_list:
		updates["default_price_list"] = PRICE_LIST
	if not s.max_visit_distance:
		updates["max_visit_distance"] = 150
	if not s.day_close_tolerance:
		updates["day_close_tolerance"] = 5
	if updates.get("default_price_list") and not frappe.db.exists("Price List", PRICE_LIST):
		_price_list(company)
	for k, v in updates.items():
		if v:
			frappe.db.set_single_value("Field Sales Settings", k, v)
	frappe.clear_document_cache("Field Sales Settings", "Field Sales Settings")


def _price_list(company):
	if not frappe.db.exists("Price List", PRICE_LIST):
		_insert({"doctype": "Price List", "price_list_name": PRICE_LIST, "currency": frappe.get_cached_value("Company", company, "default_currency"),
			"selling": 1, "buying": 0, "enabled": 1})


def _prices(code):
	_price_list(_company())
	rate = next(i[1] for i in ITEMS if i[0] == code)
	if not frappe.db.exists("Item", code):
		frappe.throw(f"Item {code} is missing. Run ledgerx.demo.foundation first.")
	if not frappe.db.exists("Item Price", {"item_code": code, "price_list": PRICE_LIST, "selling": 1}):
		_insert({"doctype": "Item Price", "item_code": code, "price_list": PRICE_LIST, "selling": 1, "price_list_rate": rate,
			"currency": frappe.get_cached_value("Company", _company(), "default_currency")})


def _receipt(doc_args, remark):
	"""One submitted Stock Entry, looked up by its remark. doc_args: type, from/to warehouse, items {code: qty}, days back, time."""
	if frappe.db.exists("Stock Entry", {"remarks": remark, "docstatus": 1}):
		return
	company = _company()
	cc = _cost_center()
	se = frappe.new_doc("Stock Entry")
	se.stock_entry_type = doc_args["type"]
	se.company = company
	se.posting_date = add_days(nowdate(), -doc_args["days"])
	se.posting_time = doc_args["time"]
	se.set_posting_time = 1
	se.remarks = remark
	if doc_args.get("from"):
		se.from_warehouse = doc_args["from"]
	if doc_args.get("to"):
		se.to_warehouse = doc_args["to"]
	account = frappe.db.get_value("Company", company, "stock_adjustment_account")
	for code, qty in doc_args["items"].items():
		cost = next(i[2] for i in ITEMS if i[0] == code)
		row = {"item_code": code, "qty": qty, "uom": "Nos", "stock_uom": "Nos", "conversion_factor": 1, "basic_rate": cost, "cost_center": cc}
		if doc_args.get("from"):
			row["s_warehouse"] = doc_args["from"]
		if doc_args.get("to"):
			row["t_warehouse"] = doc_args["to"]
		if doc_args["type"] == "Material Receipt":
			if not account:
				frappe.throw(f"Set the stock adjustment account on {company}")
			row["expense_account"] = account
		se.append("items", row)
	se.insert(ignore_permissions=True)
	se.submit()


def _main_stock(_x):
	"""Opening stock of the demo items in the main warehouse, received 20 days back."""
	main = _settings_doc().main_warehouse
	_receipt({"type": "Material Receipt", "to": main, "items": MAIN_STOCK, "days": STOCK_DAYS_BACK, "time": "07:00:00"}, f"{MARK}: opening stock - {main}")


# ------------------------------------------------------------------ salesmen
def _employee_for(cfg):
	"""An active employee of the branch not yet linked to a salesman (the foundation data has three per branch)."""
	taken = set(frappe.get_all("Salesman", filters={"employee": ["is", "set"]}, pluck="employee"))
	rows = frappe.get_all("Employee", filters={"company": _company(), "status": "Active", "branch": f"{cfg['branch']} ({_abbr()})"},
		fields=["name", "first_name", "last_name", "employee_name"], order_by="name asc")
	for r in rows:
		if r.name not in taken:
			return r
	rows = frappe.get_all("Employee", filters={"company": _company(), "status": "Active"}, fields=["name", "first_name", "last_name", "employee_name"], order_by="name asc")
	for r in rows:
		if r.name not in taken:
			return r
	frappe.throw("No free employee found. Run ledgerx.demo.foundation first.")


def _salesman(slot):
	cfg = _cfg(slot)
	email = _email(slot)
	emp = None
	if not frappe.db.exists("User", email):
		emp = _employee_for(cfg)
		_insert({"doctype": "User", "email": email, "first_name": emp.first_name or emp.employee_name, "last_name": emp.last_name or "", "enabled": 1,
			"send_welcome_email": 0, "user_type": "System User", "new_password": DEMO_PASSWORD,
			"roles": [{"role": "Field Salesman"}, {"role": "Sales User"}]})
	if frappe.db.exists("Salesman", {"user": email}):
		return
	emp = emp or _employee_for(cfg)
	if not frappe.db.exists("Price List", PRICE_LIST):
		_price_list(_company())
	sm = _insert({"doctype": "Salesman", "salesman_name": emp.employee_name, "user": email, "status": "Active", "mobile_no": cfg["mobile"], "employee": emp.name,
		"company": _company(), "price_list": PRICE_LIST, "territory": _territory(), "cost_center": _cost_center(), "can_sell_on_credit": cfg["credit"],
		"max_discount_percent": cfg["disc"], "monthly_target": cfg["target"], "commission_percent": cfg["comm"], "commission_basis": cfg["basis"]})
	sm.create_accounts()


# ------------------------------------------------------------------ customers and routes
def _customer(name):
	_n, slot, area, lat, lng = next(c for c in CUSTOMERS if c[0] == name)
	if frappe.db.exists("Customer", name):
		return
	_insert({"doctype": "Customer", "customer_name": name, "customer_type": "Company", "customer_group": _group("Customer Group", "customer_group_name", "Commercial"),
		"territory": _territory(), "default_salesman": _salesman_name(slot), "fs_latitude": lat, "fs_longitude": lng})


def _route(slot):
	cfg = _cfg(slot)
	name = cfg["route"]
	sm = _salesman_name(slot)
	if not sm:
		frappe.throw(f"Salesman for {slot} is missing")
	if not frappe.db.exists("Sales Route", name):
		_insert({"doctype": "Sales Route", "route_name": name, "salesman": sm, "weekday": logic.weekday_name(getdate(nowdate())), "is_active": 1, "company": _company(),
			"customers": [{"customer": c[0], "sequence": i, "area": c[2], "latitude": c[3], "longitude": c[4],
				"notes": "Ring the shop manager before arriving" if i == 1 else None}
				for i, c in enumerate([c for c in CUSTOMERS if c[1] == slot], start=1)]})
	if not frappe.db.get_value("Salesman", sm, "default_route"):
		frappe.db.set_value("Salesman", sm, "default_route", name)


# ------------------------------------------------------------------ stock
def _opening_load(slot):
	sm = frappe.get_doc("Salesman", _salesman_name(slot))
	main = _settings_doc().main_warehouse
	_receipt({"type": "Material Transfer", "from": main, "to": sm.warehouse, "items": VAN_LOAD, "days": LOAD_DAYS_BACK, "time": "07:30:00"},
		f"{MARK}: opening van load - {sm.name}")


def _today_load(slot):
	"""A real Van Stock Transfer (Load), submitted today, and one draft request as the phone screen would send it."""
	sm = _salesman_name(slot)
	rows = [{"item_code": c, "qty": q, "uom": frappe.db.get_value("Item", c, "stock_uom")} for c, q in TODAY_LOAD.items()]
	if not frappe.db.exists("Van Stock Transfer", {"salesman": sm, "remarks": f"{MARK}: morning load", "docstatus": 1}):
		_insert({"doctype": "Van Stock Transfer", "transfer_type": "Load", "salesman": sm, "posting_date": nowdate(), "remarks": f"{MARK}: morning load", "items": rows}).submit()
	if slot == "alex1" and not frappe.db.exists("Van Stock Transfer", {"salesman": sm, "remarks": f"{MARK}: requested from the phone"}):
		_insert({"doctype": "Van Stock Transfer", "transfer_type": "Load", "salesman": sm, "posting_date": nowdate(), "remarks": f"{MARK}: requested from the phone",
			"requested_from_app": 1, "request_id": f"demo-fs-req-{slot}",
			"items": [{"item_code": "LX-CHAIR", "qty": 10, "uom": frappe.db.get_value("Item", "LX-CHAIR", "stock_uom")}]})


# ------------------------------------------------------------------ the days
def _rid(slot, off, k, what):
	return f"demo-fs-{slot}-{off}-{k}-{what}"


def _invoice(sm, customer, lines, d, paid_note, rid, visit, discount):
	"""A van sale as the phone screen makes it: stock out of the van warehouse, dated d. Returns the submitted invoice name."""
	name = frappe.db.get_value("Sales Invoice", {"fs_request_id": rid}, "name")
	if name:
		return name
	company = _company()
	si = frappe.new_doc("Sales Invoice")
	si.customer = customer
	si.company = company
	si.posting_date = d
	si.posting_time = "11:00:00"
	si.set_posting_time = 1
	si.due_date = add_days(d, 15)
	si.update_stock = 1
	si.set_warehouse = sm.warehouse
	si.cost_center = sm.cost_center
	si.selling_price_list = sm.price_list
	si.ignore_pricing_rule = 1
	si.salesman = sm.name
	si.route_visit = visit
	si.fs_request_id = rid
	si.remarks = f"{MARK}: {sm.salesman_name} - {paid_note}"
	for code, qty in lines:
		base = sales.price_list_rate(code, sm.price_list)
		si.append("items", {"item_code": code, "qty": qty, "rate": round(base * (1 - discount / 100.0), 2), "warehouse": sm.warehouse, "cost_center": sm.cost_center})
	si.run_method("set_missing_values")
	si.insert(ignore_permissions=True)
	si.submit()
	return si.name


def _pay(sm, customer, amount, d, rid, visit, allocations):
	if frappe.db.exists("Payment Entry", {"fs_request_id": rid}):
		return
	pe = sales.make_payment_entry(sm.name, customer, amount, "Cash", allocations, posting_date=d, route_visit=visit, request_id=rid)
	return pe


def _visit_doc(sm, route, customer, d, status, outcome, k, lat, lng, off_deg, sales_total, collected, notes=None):
	vname = frappe.db.get_value("Route Visit", {"salesman": sm.name, "customer": customer, "visit_date": d}, "name")
	if vname:
		return vname, False
	clat, clng = lat, lng
	in_lat, in_lng = clat + off_deg, clng + off_deg
	dist = logic.haversine_m(in_lat, in_lng, clat, clng)
	day = str(d)
	doc = {"doctype": "Route Visit", "salesman": sm.name, "route": route, "customer": customer, "visit_date": d, "status": status, "outcome": outcome,
		"check_in": get_datetime(f"{day} {9 + k}:{10 + 5 * k:02d}:00"), "in_latitude": in_lat, "in_longitude": in_lng, "distance_m": dist,
		"out_of_range": 1 if dist and dist > 150 else 0, "sales_total": sales_total, "collected_total": collected, "company": _company(), "notes": notes}
	if status in ("Completed", "Skipped"):
		doc["check_out"] = get_datetime(f"{day} {9 + k}:{40 + 5 * k:02d}:00")
	return _insert(doc).name, True


def _day(key):
	"""One salesman, one past working day: visits, invoices, collections, handover and the closed day."""
	slot, off = key.split("|")
	off = int(off)
	d = getdate(add_days(nowdate(), -off))
	si_idx = _slots().index(slot)
	sm = frappe.get_doc("Salesman", _salesman_name(slot))
	custs = [c for c in CUSTOMERS if c[1] == slot]
	route = _cfg(slot)["route"]
	n = len(custs)
	for j in range(3):
		cname, _s, _area, lat, lng = custs[(off + j) % n]
		kind = (off + j + si_idx) % 7
		k = j + 1
		if kind == 5:
			_visit_doc(sm, route, cname, d, "Skipped", "Shop Closed", k, lat, lng, 0.0003, 0, 0, "Shop closed, come back next week")
			continue
		if kind == 0:
			_visit_doc(sm, route, cname, d, "Completed", "No Order", k, lat, lng, 0.0004, 0, 0, "Stock is enough for now")
			continue
		vname, new = _visit_doc(sm, route, cname, d, "Completed", "Sale", k, lat, lng, 0.004 if (off == 3 and j == 2) else 0.0004, 0, 0)
		combo = COMBOS[(off * 3 + j + si_idx) % len(COMBOS)]
		pattern = (off + j) % 4
		inv = _invoice(sm, cname, combo, d, "van sale", _rid(slot, off, k, "si"), vname, 3 if j == 2 else 0)
		total = flt(frappe.db.get_value("Sales Invoice", inv, "grand_total"))
		paid = total
		if sm.can_sell_on_credit and pattern == 2:
			paid = round(total / 2, 2)
		elif sm.can_sell_on_credit and pattern == 3:
			paid = 0
		collected = 0
		if paid > 0:
			_pay(sm, cname, paid, d, _rid(slot, off, k, "pay"), vname, [(inv, paid)])
			collected += paid
		outcome = "Sale"
		if j == 1 and off % 2 == 1 and sm.can_sell_on_credit:
			old = [i for i in sales.open_invoices(cname, _company()) if getdate(i.posting_date) < d]
			if old:
				amt = flt(old[0].outstanding_amount)
				_pay(sm, cname, amt, d, _rid(slot, off, k, "col"), vname, [(old[0].name, amt)])
				collected += amt
				outcome = "Sale and Collection"
		frappe.db.set_value("Route Visit", vname, {"sales_total": total, "collected_total": collected, "outcome": outcome}, update_modified=False)
	_close(sm, slot, off, d)


def _close(sm, slot, off, d):
	"""Hand the day's cash to the cashier (confirmed) and close the day. The first salesman is 20 short one day, with the reason written."""
	short = 20 if (slot == "giza1" and off == 1) else 0
	rid = _rid(slot, off, 0, "ho")
	ho = frappe.db.get_value("Salesman Cash Handover", {"request_id": rid}, ["name", "status"], as_dict=True)
	if not ho:
		amount = round(sales.cash_in_hand(sm.name, d) - short, 2)
		if amount > 0:
			doc = _insert({"doctype": "Salesman Cash Handover", "salesman": sm.name, "posting_date": d, "method": "Cash to Cashier", "amount": amount,
				"status": "Pending", "request_id": rid, "company": _company()})
			doc.confirm()
	elif ho.status == "Pending":
		frappe.get_doc("Salesman Cash Handover", ho.name).confirm()
	if frappe.db.exists("Salesman Settlement", {"salesman": sm.name, "settlement_date": d, "docstatus": 1}):
		return
	counted = sales.cash_in_hand(sm.name, d) - short
	stock = sales.van_stock(sm.warehouse)
	doc = {"doctype": "Salesman Settlement", "salesman": sm.name, "settlement_date": d, "company": _company(), "cash_counted": round(counted, 2),
		"remarks": "Short by 20: change given to a customer, to be recovered" if short else "Day closed, cash handed to the cashier",
		"stock_lines": [{"item_code": i, "counted_qty": q} for i, q in stock.items()]}
	_insert(doc).submit()


def _today(slot):
	"""Today is open: two completed sales, one visit in progress, the rest planned, cash in hand and a pending handover."""
	sm = frappe.get_doc("Salesman", _salesman_name(slot))
	d = getdate(nowdate())
	si_idx = _slots().index(slot)
	custs = [c for c in CUSTOMERS if c[1] == slot]
	route = _cfg(slot)["route"]
	for j in range(2):
		cname, _s, _a, lat, lng = custs[j]
		k = j + 1
		vname, _new = _visit_doc(sm, route, cname, d, "Completed", "Sale", k, lat, lng, 0.0004, 0, 0)
		combo = COMBOS[(j * 2 + si_idx) % len(COMBOS)]
		inv = _invoice(sm, cname, combo, d, "van sale today", _rid(slot, 0, k, "si"), vname, 0)
		total = flt(frappe.db.get_value("Sales Invoice", inv, "grand_total"))
		paid = total if (j == 0 or not sm.can_sell_on_credit) else round(total / 2, 2)
		_pay(sm, cname, paid, d, _rid(slot, 0, k, "pay"), vname, [(inv, paid)])
		frappe.db.set_value("Route Visit", vname, {"sales_total": total, "collected_total": paid}, update_modified=False)
	cname, _s, _a, lat, lng = custs[2]
	if not frappe.db.exists("Route Visit", {"salesman": sm.name, "customer": cname, "visit_date": d}):
		_insert({"doctype": "Route Visit", "salesman": sm.name, "route": route, "customer": cname, "visit_date": d, "status": "Checked In", "check_in": get_datetime(f"{d} 11:05:00"),
			"in_latitude": lat + 0.0003, "in_longitude": lng + 0.0003, "distance_m": logic.haversine_m(lat + 0.0003, lng + 0.0003, lat, lng), "company": _company()})
	rid = _rid(slot, 0, 0, "ho")
	if not frappe.db.exists("Salesman Cash Handover", {"request_id": rid}):
		half = round(sales.cash_in_hand(sm.name) / 2, 2)
		if half > 0:
			_insert({"doctype": "Salesman Cash Handover", "salesman": sm.name, "posting_date": d, "method": "Cash to Cashier", "amount": half, "status": "Pending",
				"request_id": rid, "company": _company()})


def _today_step(slot):
	_today_load(slot)
	_today(slot)


def _day_keys():
	return [f"{s}|{off}" for off, _d in _workdays() for s in _slots()]


STEPS = [
	("Settings", _settings, [1]),
	("Price list and prices", _prices, [i[0] for i in ITEMS]),
	("Main warehouse stock", _main_stock, [1]),
	("Salesmen, users, vans, cash accounts", _salesman, _slots()),
	("Customers with locations", _customer, [c[0] for c in CUSTOMERS]),
	("Routes", _route, _slots()),
	("Opening van loads", _opening_load, _slots()),
	("Visits, sales, collections, closed days", _day, _day_keys()),
	("Today (open day), morning loads, requests", _today_step, _slots()),
]


def run():
	_say("Field sales demo data")
	failed_any = False
	for label, fn, items in STEPS:
		done, failed = run_each(items, fn, f"Demo sales: {label}")
		failed_any = failed_any or bool(failed)
		_say(f"  {label}: {len(done)} ok, {len(failed)} failed")
	if failed_any:
		_say("Some steps failed. Open Error Log (titles start with 'Demo sales') and send me the errors.")
	else:
		_say("Done. Open the Field Sales workspace; reports: Salesman Performance, Cash Position, Receivables.")
	_say(f"Demo salesman logins (password {DEMO_PASSWORD}, set only on users this demo created):")
	for s in _slots():
		_say(f"  {_email(s)}  ->  /salesman")
