frappe.pages["salesman-tracking"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Live Tracking"), single_column: true });
	const LEAFLET = "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/";
	const COLORS = { live: "#1a7f4b", recent: "#c98a00", stale: "#7b8794", none: "#7b8794" };
	let map, layer, data = null, picked = null, timer = null;

	const date = page.add_field({ fieldname: "date", label: __("Date"), fieldtype: "Date", default: frappe.datetime.get_today(), change: () => refresh() });
	const who = page.add_field({ fieldname: "salesman", label: __("Salesman"), fieldtype: "Link", options: "Salesman", change: () => { picked = who.get_value() || null; refresh(); } });
	page.set_primary_action(__("Refresh"), () => refresh());

	$(wrapper).find(".layout-main-section").html(
		'<div class="lt-note text-muted" style="margin-bottom:8px"></div>' +
		'<div style="display:flex;gap:12px;flex-wrap:wrap">' +
		'<div class="lt-list" style="flex:1 1 280px;max-width:360px;max-height:70vh;overflow:auto"></div>' +
		'<div class="lt-map" style="flex:3 1 420px;height:70vh;min-height:360px;border:1px solid var(--border-color);border-radius:8px"></div></div>'
	);

	function ago(m) {
		if (m === null || m === undefined) return __("No position yet");
		if (m < 1) return __("Just now");
		if (m < 60) return __("{0} min ago", [m]);
		return m < 1440 ? __("{0} h ago", [Math.floor(m / 60)]) : __("{0} d ago", [Math.floor(m / 1440)]);
	}

	function draw() {
		if (!map || !data) return;
		layer.clearLayers();
		const pts = [];
		data.salesmen.forEach((s) => {
			if (picked && s.name !== picked) return;
			if (s.position) {
				const m = L.circleMarker([s.position.lat, s.position.lng], { radius: 9, color: "#fff", weight: 2, fillColor: COLORS[s.freshness], fillOpacity: 1 })
					.bindTooltip(frappe.utils.escape_html(s.salesman_name) + " - " + ago(s.minutes_ago) + " (" + __(s.position.source) + ")", { permanent: !!picked });
				m.on("click", () => { picked = s.name; who.set_value(s.name); });
				m.addTo(layer);
				pts.push([s.position.lat, s.position.lng]);
			}
			s.visits.forEach((v, i) => {
				L.circleMarker([v.lat, v.lng], { radius: 5, color: v.out_of_range ? "#b42318" : "#0b6e5c", weight: 2, fillColor: "#fff", fillOpacity: 1 })
					.bindTooltip(frappe.utils.escape_html(v.customer) + (v.at ? " - " + v.at.slice(11, 16) : "")).addTo(layer);
				pts.push([v.lat, v.lng]);
			});
		});
		if (picked && data.track.length > 1) {
			const line = data.track.map((p) => [p.lat, p.lng]);
			L.polyline(line, { color: "#2563eb", weight: 3, opacity: 0.8 }).addTo(layer);
			line.forEach((p) => pts.push(p));
		}
		if (pts.length) map.fitBounds(pts, { padding: [30, 30], maxZoom: 16 });
	}

	function list() {
		const $l = $(wrapper).find(".lt-list").empty();
		data.salesmen.forEach((s) => {
			const sel = s.name === picked;
			$('<div class="lt-row" style="padding:8px 10px;border:1px solid var(--border-color);border-radius:8px;margin-bottom:6px;cursor:pointer;' + (sel ? "background:var(--control-bg);" : "") + '"></div>')
				.html('<span style="display:inline-block;width:10px;height:10px;border-radius:50%;margin-inline-end:6px;background:' + COLORS[s.freshness] + '"></span><b>' + frappe.utils.escape_html(s.salesman_name) + "</b>" +
					'<div class="text-muted small">' + ago(s.minutes_ago) + (s.position ? " - " + __(s.position.source) : "") + " &middot; " + __("Visits") + " " + s.visits_done + "/" + s.visits_total + "</div>")
				.on("click", () => { picked = sel ? null : s.name; who.set_value(picked || ""); })
				.appendTo($l);
		});
		if (!data.salesmen.length) $l.html('<div class="text-muted">' + __("No salesmen to show.") + "</div>");
	}

	function refresh() {
		frappe.call({ method: "ledgerx_sales.api.tracking.board", args: { date: date.get_value(), salesman: picked || undefined } }).then((r) => {
			data = r.message;
			if (!data) return;
			$(wrapper).find(".lt-note").text(data.tracking_on ? "" : __("Location tracking is off. Visits still appear. Turn it on in Field Sales Settings."));
			list();
			draw();
		});
	}

	// another script may define a global `L` that is not Leaflet: test for the real thing
	function has_leaflet() { return !!(window.L && typeof window.L.map === "function" && typeof window.L.tileLayer === "function"); }

	function start() {
		if (map || !has_leaflet()) return;
		map = L.map($(wrapper).find(".lt-map")[0]).setView([30.04, 31.23], 6);
		L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "&copy; OpenStreetMap" }).addTo(map);
		layer = L.layerGroup().addTo(map);
		draw();
	}

	// The list and the numbers do not wait for the map: the map library comes from the internet and may be blocked.
	function map_unavailable() {
		if (map) return;
		$(wrapper).find(".lt-map").html('<div class="text-muted" style="padding:24px">' + __("The map could not be loaded (it needs internet access to cdnjs.cloudflare.com and tile.openstreetmap.org). The list on the side still works.") + "</div>");
	}

	$("<link rel='stylesheet'>").attr("href", LEAFLET + "leaflet.min.css").appendTo("head");
	refresh();
	timer = setInterval(() => { if (!document.hidden && date.get_value() === frappe.datetime.get_today()) refresh(); }, 60000);
	if (has_leaflet()) start();
	else {
		frappe.require(LEAFLET + "leaflet.min.js", start);
		setTimeout(() => { if (!has_leaflet()) map_unavailable(); }, 8000);
	}
	$(wrapper).on("hide", () => timer && clearInterval(timer));
	$(wrapper).on("show", () => { if (map) { setTimeout(() => map.invalidateSize(), 50); refresh(); } });
};
