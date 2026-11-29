from ledgerx_sales import __version__ as app_version  # noqa: F401

app_name = "ledgerx_sales"
app_title = "LedgerX Sales"
app_publisher = "LedgerX"
app_description = "Field sales for LedgerX: a mobile screen for the salesman with van stock, routes, collections, cash handover and day close"
app_email = "hello@ledgerx.local"
app_license = "mit"

required_apps = ["erpnext"]

app_include_icons = ["/assets/ledgerx_sales/icons/module-icons.svg"]

add_to_apps_screen = [
	{
		"name": "ledgerx_sales",
		"logo": "/assets/ledgerx_sales/images/sales.svg",
		"title": "Field Sales",
		"route": "/desk/field-sales",
		"has_permission": "ledgerx_sales.install.check_app_permission",
	}
]

# Customer form: shortcuts to the salesman's data
doctype_js = {"Customer": "public/js/customer.js"}
permission_query_conditions = {
	"Salesman": "ledgerx_sales.utils.scope.cond_salesman",
	"Sales Route": "ledgerx_sales.utils.scope.cond_sales_route",
	"Route Visit": "ledgerx_sales.utils.scope.cond_route_visit",
	"Van Stock Transfer": "ledgerx_sales.utils.scope.cond_van_stock_transfer",
	"Salesman Cash Handover": "ledgerx_sales.utils.scope.cond_salesman_cash_handover",
	"Salesman Settlement": "ledgerx_sales.utils.scope.cond_salesman_settlement",
	"Salesman Location": "ledgerx_sales.utils.scope.cond_salesman_location",
}
has_permission = {dt: "ledgerx_sales.utils.scope.has_permission" for dt in (
	"Salesman", "Sales Route", "Route Visit", "Van Stock Transfer", "Salesman Cash Handover", "Salesman Settlement", "Salesman Location")}

after_install = "ledgerx_sales.install.after_install"
after_migrate = "ledgerx_sales.install.after_migrate"

# On the 1st: last month's commission for each salesman as draft Additional Salary (HR reviews and submits)
scheduler_events = {
	"cron": {
		"0 4 1 * *": ["ledgerx_sales.utils.hr_link.monthly_commissions"],
		"30 3 * * *": ["ledgerx_sales.utils.tracking.purge_old"],
	},
}
