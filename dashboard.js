(function () {
    const locationForm = document.getElementById("locationForm");
    const locationInput = document.getElementById("locationInput");
    const locationError = document.getElementById("locationError");
    const dashboardSection = document.getElementById("dashboardSection");
    const map = document.getElementById("map");
    const mapCard = document.getElementById("mapCard");
    const mapStatus = document.getElementById("mapStatus");
    const currentLocationBtn = document.getElementById("currentLocationBtn");
    const rainfallEl = document.getElementById("rainfallReading");
    const soilEl = document.getElementById("soilMoistureReading");
    const temperatureEl = document.getElementById("temperatureReading");
    const alertList = document.getElementById("alertList");
    const riskBadge = document.getElementById("riskBadge");
    const liveStatus = document.getElementById("liveStatus");
    const liveStatusText = document.getElementById("liveStatusText");
    const liveUpdatedAt = document.getElementById("liveUpdatedAt");

    const layerUrls = {
        m: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
        k: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        p: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}"
    };
    const ALERT_REFRESH_MS = 30_000;
    const WEATHER_REFRESH_MS = 10 * 60_000;
    const PLACES_REFRESH_MS = 15 * 60_000;
    const MAP_REPORT_RADIUS_KM = 25;
    const RISK_ZONE_RADIUS_METERS = 10_000;
    let stream = null;
    let liveMap;
    let baseLayer;
    let selectedMarker;
    let userMarker;
    let currentCoordinates = null;
    let locationRevision = 0;
    let alertsTimer;
    let weatherTimer;
    let placesTimer;
    let gisRequestId = 0;
    let weatherRequestId = 0;
    let alertsRequestId = 0;
    let placesRequestId = 0;
    let tileStatus = "Map loading…";
    let gisStatus = "GIS layers loading…";
    let poiStatus = "";
    let historyStatus = "";
    let mapResizeObserver;

    const hazardLayer = window.L ? L.layerGroup() : null;
    const reportLayer = window.L ? L.layerGroup() : null;
    const riskLayer = window.L ? L.layerGroup() : null;
    const poiLayer = window.L ? L.layerGroup() : null;
    const historyLayer = window.L ? L.layerGroup() : null;
    let historyLoaded = false;
    let historyLoadPromise = null;

    function showError(message) {
        locationError.textContent = message;
        locationError.hidden = false;
    }

    function clearError() {
        locationError.textContent = "";
        locationError.hidden = true;
    }

    function setLiveStatus(message, state) {
        if (!liveStatus || !liveStatusText) return;
        liveStatusText.textContent = message;
        liveStatus.dataset.state = state;
    }

    function returnToLogin() {
        try {
            sessionStorage.removeItem("token");
            sessionStorage.removeItem("refreshToken");
        }
        catch (error) { console.warn("Could not clear the expired session token.", error); }
        if (stream) {
            stream.close();
            stream = null;
        }
        if (alertsTimer) window.clearInterval(alertsTimer);
        if (weatherTimer) window.clearInterval(weatherTimer);
        if (placesTimer) window.clearInterval(placesTimer);
        alertsTimer = null;
        weatherTimer = null;
        placesTimer = null;
        currentCoordinates = null;
        document.getElementById("dashboardSection").hidden = true;
        document.getElementById("loginSection").hidden = false;
        const error = document.getElementById("loginError");
        error.textContent = "Your sign-in expired. Enter your email to request a new verification code.";
        error.hidden = false;
        document.getElementById("loginEmailInput").focus();
    }

    function renderMapStatus() {
        if (!mapStatus) return;
        mapStatus.textContent = [tileStatus, gisStatus, poiStatus, historyStatus].filter(Boolean).join(" · ");
    }

    function initMap() {
        if (!window.L || liveMap) return;
        liveMap = L.map(map, { zoomControl: false, attributionControl: true }).setView([28.6692, 77.4538], 11);
        liveMap.attributionControl.setPrefix(false);
        liveMap.attributionControl.addAttribution('&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>');
        L.control.zoom({ position: "topright" }).addTo(liveMap);
        if (window.ResizeObserver) {
            mapResizeObserver = new window.ResizeObserver(function () {
                if (map.clientWidth && map.clientHeight) liveMap.invalidateSize({ pan: false });
            });
            mapResizeObserver.observe(mapCard);
        }
        hazardLayer.addTo(liveMap);
        reportLayer.addTo(liveMap);
        riskLayer.addTo(liveMap);
        poiLayer.addTo(liveMap);
        setBaseLayer("m");
    }

    function setBaseLayer(type) {
        if (!liveMap || !window.L || !layerUrls[type]) return;
        if (baseLayer) liveMap.removeLayer(baseLayer);
        tileStatus = "Loading map tiles…";
        const attribution = "Tiles © Esri";
        const layer = L.tileLayer(layerUrls[type], {
            maxZoom: type === "p" ? 17 : 19,
            className: type === "k" ? "map-tiles-satellite" : "map-tiles-standard",
            attribution: attribution
        });
        let loadedTiles = 0;
        let failedTiles = 0;
        baseLayer = layer;
        layer.on("tileload", function () {
            if (baseLayer !== layer) return;
            loadedTiles += 1;
            tileStatus = failedTiles ? "Map partly loaded · some tiles unavailable" : "Map tiles ready";
            renderMapStatus();
        });
        layer.on("tileerror", function () {
            if (baseLayer !== layer) return;
            failedTiles += 1;
            if (loadedTiles) tileStatus = "Map partly loaded · some tiles unavailable";
            renderMapStatus();
        });
        layer.addTo(liveMap);
        renderMapStatus();
        window.setTimeout(function () {
            if (baseLayer !== layer || loadedTiles) return;
            if (type !== "m") {
                tileStatus = "Layer unavailable · switching to road map";
                renderMapStatus();
                setBaseLayer("m");
            } else {
                tileStatus = "Map tiles unavailable · check your internet connection";
                renderMapStatus();
            }
        }, 7000);
    }

    function showMap(point) {
        initMap();
        if (!liveMap || !point || point.some(Number.isNaN)) return;
        liveMap.setView(point, 12);
        if (selectedMarker) liveMap.removeLayer(selectedMarker);
        selectedMarker = L.circleMarker(point, {
            radius: 8,
            color: "#f4fbff",
            weight: 2,
            fillColor: "#38b8e8",
            fillOpacity: .96
        }).bindTooltip("Selected area").addTo(liveMap);
    }

    function levelStyle(level) {
        const colors = {
            critical: "#dc2626",
            high: "#ef4444",
            moderate: "#facc15",
            low: "#38bdf8"
        };
        const color = colors[String(level).toLowerCase()] || "#73d5ff";
        return { color: color, fillColor: color, fillOpacity: .2, weight: 2 };
    }

    function drawRiskZone(lat, lon, level, score) {
        if (!riskLayer || !window.L) return;
        riskLayer.clearLayers();
        const style = levelStyle(level);
        const popup = document.createElement("span");
        popup.textContent = "Estimated landslide risk: " + String(level).toUpperCase() +
            (score == null ? "" : " · " + score + "/50") +
            ". Approximate 10 km model zone, not an official hazard boundary.";
        L.circle([lat, lon], {
            radius: RISK_ZONE_RADIUS_METERS,
            color: style.color,
            fillColor: style.fillColor,
            fillOpacity: .1,
            weight: 2,
            dashArray: "6 6"
        }).bindPopup(popup).addTo(riskLayer);
    }

    function addHazard(feature) {
        if (!feature.geometry || !feature.geometry.coordinates) return;
        const properties = feature.properties || {};
        const [lon, lat] = feature.geometry.coordinates;
        const level = properties.level || (properties.category === "landslide" ? "moderate" : "low");
        const radius = Math.max(180, Number(properties.radius_km || .5) * 1000);
        const popup = document.createElement("div");
        const title = document.createElement("strong");
        title.textContent = String(properties.title || "Reported hazard");
        popup.append(title, document.createElement("br"), document.createTextNode(String(level).toUpperCase() + " risk region"));
        L.circle([lat, lon], { radius: radius, ...levelStyle(level) }).bindPopup(popup).addTo(hazardLayer);
    }

    function addHistoricalState(feature) {
        if (!feature.geometry || !feature.geometry.coordinates) return;
        const [lon, lat] = feature.geometry.coordinates;
        const properties = feature.properties || {};
        const state = String(properties.state || "Affected region");
        const records = Array.isArray(properties.records) ? properties.records : [];
        const roadDisruptionCount = Number(properties.road_disruption_count || 0);
        const marker = L.circleMarker([lat, lon], {
            radius: Math.min(16, 7 + Math.sqrt(records.length)),
            color: "#fff2df",
            fillColor: roadDisruptionCount ? "#ff6d78" : "#ff9a62",
            fillOpacity: .92,
            weight: 2
        });
        const popup = document.createElement("div");
        const title = document.createElement("strong");
        title.textContent = "Historical landslide and road-impact data — " + state;
        const note = document.createElement("p");
        note.textContent = String(properties.location_precision ||
            "Approximate state reference; not the event location or blocked road.") +
            ". Historical records only; they do not indicate a current closure.";
        const list = document.createElement("ul");
        records.forEach(function (record) {
            const data = record.data || {};
            const date = data.Date || data["Date / Period"] || "";
            const district = data.District || data["District / Affected Region"] || "";
            const location = data["Location / road"] || "";
            const impact = data["Road blocked / affected"] || data["Roads / Transport Impact"] ||
                data["Common Rainfall-Related Impacts"] ||
                data["Important affected districts/regions by landslide"] ||
                data["Main Affected Districts / Regions"] || "";
            const deaths = data.Deaths ? "Deaths: " + data.Deaths : "";
            const item = document.createElement("li");
            item.textContent = [
                date,
                district,
                location,
                impact,
                deaths,
                record.source_file
                    ? "Source: " + record.source_file +
                        (record.row_number ? ", row " + record.row_number : "")
                    : ""
            ].filter(Boolean).join(" · ");
            list.appendChild(item);
        });
        popup.append(title, note, list);
        marker.bindPopup(popup).bindTooltip(
            state + " · " + records.length + " historic records · " +
            roadDisruptionCount + " road/transport impacts"
        );
        marker.addTo(historyLayer);
    }

    function loadHistoricalReports() {
        if (historyLoaded || historyLoadPromise || !historyLayer) return historyLoadPromise;
        historyStatus = "Loading historical CSV data…";
        renderMapStatus();
        historyLoadPromise = api("/api/gis/geojson/history").then(function (collection) {
            historyLayer.clearLayers();
            const features = collection.features || [];
            features.forEach(addHistoricalState);
            const recordCount = features.reduce(function (total, feature) {
                return total + Number((feature.properties || {}).record_count || 0);
            }, 0);
            const roadDisruptionCount = features.reduce(function (total, feature) {
                return total + Number((feature.properties || {}).road_disruption_count || 0);
            }, 0);
            historyLoaded = true;
            historyStatus = recordCount
                ? recordCount + " historical CSV records across " + features.length +
                    " approximate state markers · " + roadDisruptionCount +
                    " mention road/transport impacts · no live closures"
                : "No mappable historical event rows found in the supplied CSVs";
        }).catch(function (error) {
            console.warn("Could not load historical CSV map data.", error);
            historyStatus = "Historical CSV data unavailable: " + error.message;
        }).finally(function () {
            historyLoadPromise = null;
            renderMapStatus();
        });
        return historyLoadPromise;
    }

    async function loadHazardLayers(lat, lon, revision) {
        if (!hazardLayer || !reportLayer || !Number.isFinite(lat) || !Number.isFinite(lon)) return;
        const requestId = ++gisRequestId;
        const nearby = "?lat=" + lat + "&lon=" + lon + "&radius_km=" + MAP_REPORT_RADIUS_KM;
        gisStatus = "Loading nearby hazards…";
        renderMapStatus();
        try {
            const results = await Promise.all([
                api("/api/gis/geojson/alerts" + nearby),
                api("/api/gis/geojson/reports" + nearby)
            ]);
            if (revision !== locationRevision || requestId !== gisRequestId) return;
            const alerts = results[0];
            const reports = results[1];
            hazardLayer.clearLayers();
            reportLayer.clearLayers();
            (alerts.features || []).forEach(addHazard);
            (reports.features || []).forEach(function (feature) {
                if (!feature.geometry || !feature.geometry.coordinates) return;
                const [lon, lat] = feature.geometry.coordinates;
                const properties = feature.properties || {};
                const isRoadBlockage = properties.category === "road_blockage";
                const isPending = properties.status === "pending";
                const marker = L.circleMarker([lat, lon], {
                    radius: isPending || isRoadBlockage ? 7 : 5,
                    color: isPending ? "#754000" : isRoadBlockage ? "#fff0ed" : "#eaf8ff",
                    fillColor: isPending ? "#ffbf47" : isRoadBlockage ? "#ff6d78" : "#38b8e8",
                    fillOpacity: 1,
                    weight: 2,
                    dashArray: isPending ? "3 3" : null
                });
                const popup = document.createElement("span");
                popup.textContent = (isPending ? "Unverified " : "Verified ") +
                    (isRoadBlockage ? "road blockage" : "community report") +
                    (properties.location ? " near " + String(properties.location) : "") +
                    (properties.description ? " — " + String(properties.description) : "");
                marker.bindPopup(popup);
                marker.addTo(reportLayer);
            });
            const alertCount = (alerts.features || []).length;
            const reportFeatures = reports.features || [];
            const pendingCount = reportFeatures.filter(function (feature) {
                return feature.properties && feature.properties.status === "pending";
            }).length;
            gisStatus = `${alertCount} recent hazard area${alertCount === 1 ? "" : "s"} · ` +
                `${reportFeatures.length} recent report${reportFeatures.length === 1 ? "" : "s"} ` +
                `(${pendingCount} unverified) within ${MAP_REPORT_RADIUS_KM} km`;
        } catch (error) {
            if (revision === locationRevision && requestId === gisRequestId) {
                gisStatus = "Nearby GIS layers unavailable";
            }
        } finally {
            if (requestId === gisRequestId) renderMapStatus();
        }
    }

    function poiIcon(category) {
        const isHospital = category === "hospital";
        const className = isHospital ? "poi-hospital" : "poi-fire-station";
        const symbol = isHospital ? "H" : "F";
        return L.divIcon({
            className: "poi-div-icon",
            html: '<span class="poi-marker ' + className + '">' + symbol + "</span>",
            iconSize: [28, 28],
            iconAnchor: [14, 14]
        });
    }

    async function loadNearbyPlaces(lat, lon, revision) {
        if (!poiLayer || !Number.isFinite(lat) || !Number.isFinite(lon)) return;
        const requestId = ++placesRequestId;
        poiStatus = "Loading nearby hospitals and fire stations…";
        renderMapStatus();
        try {
            const data = await api("/api/gis/geojson/places?lat=" + lat + "&lon=" + lon +
                "&radius_km=" + MAP_REPORT_RADIUS_KM);
            if (revision !== locationRevision || requestId !== placesRequestId) return;
            poiLayer.clearLayers();
            const features = data.features || [];
            features.forEach(function (feature) {
                if (!feature.geometry || !feature.geometry.coordinates) return;
                const [placeLon, placeLat] = feature.geometry.coordinates;
                const properties = feature.properties || {};
                if (properties.category !== "hospital" && properties.category !== "fire_station") return;
                const marker = L.marker([placeLat, placeLon], { icon: poiIcon(properties.category) });
                const popup = document.createElement("div");
                const title = document.createElement("strong");
                title.textContent = String(properties.name || (properties.category === "hospital" ? "Hospital" : "Fire station"));
                popup.append(title, document.createElement("br"), document.createTextNode(
                    (properties.category === "hospital" ? "Hospital" : "Fire station") +
                    (properties.distance_km == null ? "" : " · " + properties.distance_km + " km away")
                ));
                if (properties.address) {
                    popup.append(document.createElement("br"), document.createTextNode(String(properties.address)));
                }
                marker.bindPopup(popup).addTo(poiLayer);
            });
            const hospitals = features.filter(function (feature) {
                return feature.properties && feature.properties.category === "hospital";
            }).length;
            const fireStations = features.filter(function (feature) {
                return feature.properties && feature.properties.category === "fire_station";
            }).length;
            poiStatus = `${hospitals} hospitals · ${fireStations} fire stations within ${MAP_REPORT_RADIUS_KM} km`;
        } catch (error) {
            if (revision === locationRevision && requestId === placesRequestId) {
                console.warn("Could not load nearby places.", error);
                poiStatus = "Nearby places unavailable: " + error.message;
            }
        } finally {
            if (requestId === placesRequestId) renderMapStatus();
        }
    }

    function displayTime(value) {
        const date = value ? new Date(value) : new Date();
        return Number.isNaN(date.getTime())
            ? new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
            : date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    }

    async function loadWeather(lat, lon, revision) {
        const requestId = ++weatherRequestId;
        try {
            const data = await api("/api/weather/dashboard?lat=" + lat + "&lon=" + lon);
            if (revision !== locationRevision || requestId !== weatherRequestId) return;
            if (rainfallEl) rainfallEl.textContent = data.rainfallMmPerHr == null ? "n/a" : data.rainfallMmPerHr + " mm/hr";
            if (soilEl) soilEl.textContent = data.soilMoisturePct == null ? "n/a" : data.soilMoisturePct + "%";
            if (temperatureEl) temperatureEl.textContent = data.temperatureC == null ? "n/a" : data.temperatureC + "°C";
            if (riskBadge) {
                const risk = data.risk || {};
                riskBadge.textContent = "Landslide risk: " + String(risk.level || "unknown").toUpperCase() +
                    (risk.score == null ? "" : " · " + risk.score + "/50");
                riskBadge.dataset.level = risk.level || "unknown";
                if (revision === locationRevision && risk.level) {
                    drawRiskZone(currentCoordinates.lat, currentCoordinates.lon, risk.level, risk.score);
                }
            }
            if (liveUpdatedAt) {
                liveUpdatedAt.textContent = "Weather observed " + displayTime(data.observedAt) +
                    " · refreshed " + displayTime();
            }
        } catch (error) {
            if (revision === locationRevision && requestId === weatherRequestId && liveUpdatedAt) {
                liveUpdatedAt.textContent = "Weather unavailable: " + error.message;
            }
        }
    }

    function addAlert(alert, prepend) {
        if (!alertList) return;
        const alertId = alert.id == null ? "" : String(alert.id);
        if (alertId && Array.from(alertList.children).some(function (item) { return item.dataset.alertId === alertId; })) return;

        const empty = alertList.querySelector(".alert-empty");
        if (empty) empty.remove();
        const item = document.createElement("li");
        item.dataset.level = alert.level || "info";
        if (alertId) item.dataset.alertId = alertId;
        const title = document.createElement("strong");
        title.textContent = "[" + String(alert.level || "info").toUpperCase() + "] " + String(alert.title || "New alert");
        const body = document.createElement("span");
        body.textContent = alert.body ? " — " + alert.body : "";
        item.append(title, body);
        if (prepend) alertList.prepend(item); else alertList.append(item);
        while (alertList.children.length > 20) alertList.lastElementChild.remove();
    }

    async function loadAlerts(lat, lon, revision) {
        const requestId = ++alertsRequestId;
        try {
            const rows = await api("/api/alerts?lat=" + lat + "&lon=" + lon);
            if (revision !== locationRevision || requestId !== alertsRequestId) return;
            alertList.textContent = "";
            if (!rows.length) {
                const empty = document.createElement("li");
                empty.className = "alert-empty";
                empty.textContent = "No active alerts in this area.";
                alertList.appendChild(empty);
                return;
            }
            rows.forEach(function (alert) { addAlert(alert, false); });
        } catch (error) {
            if (revision === locationRevision && requestId === alertsRequestId) {
                const empty = document.createElement("li");
                empty.className = "alert-empty";
                empty.textContent = "Unable to load alerts. Live updates will reconnect automatically.";
                alertList.replaceChildren(empty);
            }
        }
    }

    async function refreshData(includeWeather) {
        if (!currentCoordinates) {
            setLiveStatus("Choose a location to load live conditions.", "error");
            return;
        }
        const location = currentCoordinates;
        const revision = locationRevision;
        const requests = [
            loadAlerts(location.lat, location.lon, revision),
            loadHazardLayers(location.lat, location.lon, revision)
        ];
        if (includeWeather) {
            requests.push(loadWeather(location.lat, location.lon, revision));
            requests.push(loadNearbyPlaces(location.lat, location.lon, revision));
        }
        await Promise.all(requests);
    }

    function startRefreshers() {
        if (!alertsTimer) {
            alertsTimer = window.setInterval(function () {
                if (document.visibilityState !== "visible" || !currentCoordinates) return;
                refreshData(false);
            }, ALERT_REFRESH_MS);
        }
        if (!weatherTimer) {
            weatherTimer = window.setInterval(function () {
                if (document.visibilityState !== "visible" || !currentCoordinates) return;
                const location = currentCoordinates;
                loadWeather(location.lat, location.lon, locationRevision);
            }, WEATHER_REFRESH_MS);
        }
        if (!placesTimer) {
            placesTimer = window.setInterval(function () {
                if (document.visibilityState !== "visible" || !currentCoordinates) return;
                loadNearbyPlaces(currentCoordinates.lat, currentCoordinates.lon, locationRevision);
            }, PLACES_REFRESH_MS);
        }
    }

    function updateLocation(lat, lon, addUserMarker) {
        currentCoordinates = { lat: Number(lat), lon: Number(lon) };
        locationRevision += 1;
        if (riskLayer) riskLayer.clearLayers();
        if (poiLayer) poiLayer.clearLayers();
        poiStatus = "Loading nearby hospitals and fire stations…";
        showMap([currentCoordinates.lat, currentCoordinates.lon]);
        if (addUserMarker && liveMap) {
            if (userMarker) liveMap.removeLayer(userMarker);
            userMarker = L.circle([currentCoordinates.lat, currentCoordinates.lon], {
                radius: 250,
                color: "#73d5ff",
                fillColor: "#38b8e8",
                fillOpacity: .16,
                weight: 2
            }).bindTooltip("You are here").addTo(liveMap);
        }
        if (liveMap) window.setTimeout(function () { liveMap.invalidateSize(); }, 80);
        if (!stream || stream.readyState !== EventSource.OPEN) {
            setLiveStatus("Loading live alerts and local weather…", "connecting");
        }
        refreshData(true);
        startRefreshers();
    }

    window.addEventListener("trailsense:report-submitted", function (event) {
        const detail = event.detail || {};
        const lat = Number(detail.lat);
        const lon = Number(detail.lon);
        if (!Number.isFinite(lat) || lat < -90 || lat > 90 || !Number.isFinite(lon) || lon < -180 || lon > 180) return;
        if (detail.location) locationInput.value = String(detail.location);
        updateLocation(lat, lon, false);
    });

    function openStream() {
        if (stream) return;
        const controller = new AbortController();
        const connection = {
            readyState: 0,
            close: function () {
                controller.abort();
                this.readyState = 2;
                if (stream === connection) stream = null;
            }
        };
        stream = connection;

        function handleMessage(message) {
            const dataLine = message.split(/\r?\n/).find(function (line) {
                return line.startsWith("data:");
            });
            if (!dataLine) return;
            try {
                const alert = JSON.parse(dataLine.slice(5).trim());
                if (alert.type === "map_update") {
                    if (currentCoordinates) {
                        loadHazardLayers(currentCoordinates.lat, currentCoordinates.lon, locationRevision);
                    }
                    return;
                }
                addAlert(alert, true);
                const notificationDot = document.querySelector(".notification-dot");
                if (notificationDot) notificationDot.classList.add("is-visible");
                const notificationButton = document.querySelector(".dashboard-header > .notification-button");
                if (notificationButton) notificationButton.setAttribute("aria-pressed", "true");
                if (currentCoordinates) {
                    loadHazardLayers(currentCoordinates.lat, currentCoordinates.lon, locationRevision);
                    loadAlerts(currentCoordinates.lat, currentCoordinates.lon, locationRevision);
                }
            } catch (error) {
                setLiveStatus("Received an unreadable alert update.", "error");
            }
        }

        fetch(window.API_BASE + "/api/alerts/stream", {
            headers: { Authorization: "Bearer " + window.getToken() },
            signal: controller.signal
        }).then(async function (response) {
            if (!response.ok) {
                const error = new Error("Live alert connection failed (" + response.status + ")");
                error.status = response.status;
                throw error;
            }
            connection.readyState = 1;
            setLiveStatus("Live alerts connected", "connected");
            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = "";
            while (true) {
                const chunk = await reader.read();
                if (chunk.done) break;
                buffer += decoder.decode(chunk.value, { stream: true }).replace(/\r\n/g, "\n");
                let boundary = buffer.indexOf("\n\n");
                while (boundary !== -1) {
                    handleMessage(buffer.slice(0, boundary));
                    buffer = buffer.slice(boundary + 2);
                    boundary = buffer.indexOf("\n\n");
                }
            }
            throw new Error("Live alert stream closed");
        }).catch(function (error) {
            if (controller.signal.aborted) return;
            connection.readyState = 0;
            if (error.status === 401) {
                returnToLogin();
                return;
            }
            setLiveStatus("Reconnecting to live alerts…", "connecting");
            if (stream === connection) stream = null;
            window.setTimeout(openStream, 5000);
        });
    }

    document.addEventListener("trailsense:loggedin", async function () {
        initMap();
        if (window.initGradientText) window.initGradientText();
        if (liveMap) window.setTimeout(function () { liveMap.invalidateSize(); }, 80);
        try {
            const user = await api("/api/auth/me");
            const dashboardUser = document.getElementById("dashboardUser");
            if (dashboardUser) dashboardUser.textContent = user.name || user.email || "";
            const adminNotice = document.getElementById("adminAccessNotice");
            if (adminNotice) {
                adminNotice.hidden = user.role === "admin";
                adminNotice.textContent = user.role === "admin"
                    ? ""
                    : "Read-only map access. Alert publishing and report review are restricted to administrators.";
            }
            await loadHistoricalReports();
            if (user.role === "admin") openStream();
            if (user.location) locationInput.value = user.location;

            if (user.lat != null && user.lon != null) {
                updateLocation(user.lat, user.lon, false);
            } else if (user.location) {
                const matches = await api("/api/gis/geocode?q=" + encodeURIComponent(user.location));
                if (matches.length) {
                    updateLocation(matches[0].lat, matches[0].lon, false);
                } else {
                    setLiveStatus("Location not found. Search for a nearby town or city.", "error");
                }
            } else {
                setLiveStatus("Search for a location to load live conditions.", "connecting");
            }
        } catch (error) {
            const needsLogin = /Login required|Invalid or expired token/i.test(error.message);
            if (needsLogin) returnToLogin();
            else setLiveStatus("Dashboard unavailable: " + error.message, "error");
        }
    });

    locationInput.addEventListener("input", clearError);

    locationForm.addEventListener("submit", async function (event) {
        event.preventDefault();
        clearError();
        const location = locationInput.value.trim();
        if (!location) return;
        const button = locationForm.querySelector("button[type=submit]");
        button.disabled = true;
        try {
            const matches = await api("/api/gis/geocode?q=" + encodeURIComponent(location));
            if (!matches.length) {
                showError("No matching place found. Check the spelling or add the region and country.");
                return;
            }
            locationInput.value = matches[0].name || location;
            updateLocation(matches[0].lat, matches[0].lon, false);
        } catch (error) {
            showError(error.message);
        } finally {
            button.disabled = false;
        }
    });

    currentLocationBtn.addEventListener("click", function () {
        clearError();
        if (!navigator.geolocation) {
            showError("Geolocation is not supported by your browser.");
            return;
        }
        currentLocationBtn.disabled = true;
        navigator.geolocation.getCurrentPosition(
            function (position) {
                currentLocationBtn.disabled = false;
                const lat = position.coords.latitude;
                const lon = position.coords.longitude;
                locationInput.value = lat.toFixed(4) + ", " + lon.toFixed(4);
                updateLocation(lat, lon, true);
            },
            function (error) {
                currentLocationBtn.disabled = false;
                if (error.code === error.PERMISSION_DENIED) showError("Location permission was denied. Allow it in your browser settings.");
                else if (error.code === error.TIMEOUT) showError("Finding your location took too long. Please try again.");
                else showError("Your location is currently unavailable. Please try again.");
            },
            { enableHighAccuracy: false, timeout: 10000, maximumAge: 60000 }
        );
    });


    document.getElementById("mapFullscreenButton").addEventListener("click", function () {
        if (document.fullscreenElement === mapCard) document.exitFullscreen();
        else if (mapCard.requestFullscreen) mapCard.requestFullscreen();
    });

    document.querySelectorAll(".map-layer-button[data-map-type]").forEach(function (button) {
        button.addEventListener("click", function () {
            document.querySelectorAll(".map-layer-button[data-map-type]").forEach(function (item) {
                item.classList.remove("active");
                item.setAttribute("aria-pressed", "false");
            });
            button.classList.add("active");
            button.setAttribute("aria-pressed", "true");
            setBaseLayer(button.dataset.mapType);
        });
    });

    const historyToggle = document.querySelector("[data-history-toggle]");
    historyToggle.addEventListener("click", async function () {
        const shouldShow = historyToggle.getAttribute("aria-pressed") !== "true";
        historyToggle.setAttribute("aria-pressed", String(shouldShow));
        historyToggle.classList.toggle("active", shouldShow);
        if (shouldShow) {
            initMap();
            historyLayer.addTo(liveMap);
            await loadHistoricalReports();
            const bounds = historyLayer.getBounds();
            if (bounds.isValid()) liveMap.fitBounds(bounds, { padding: [30, 30], maxZoom: 6 });
        } else if (liveMap.hasLayer(historyLayer)) {
            liveMap.removeLayer(historyLayer);
        }
    });

    document.querySelector(".dashboard-header > .notification-button").addEventListener("click", function () {
        this.setAttribute("aria-pressed", "false");
        document.querySelector(".notification-dot").classList.remove("is-visible");
        document.querySelector(".notification-section").scrollIntoView({ behavior: "smooth", block: "center" });
    });

    document.querySelector('[data-dashboard-action="report"]').addEventListener("click", function () {
        document.getElementById("reportForm").scrollIntoView({ behavior: "smooth", block: "center" });
        document.getElementById("reportCategory").focus({ preventScroll: true });
    });

    document.querySelector('[data-dashboard-action="update"]').addEventListener("click", async function (event) {
        const button = event.currentTarget;
        button.disabled = true;
        try {
            await refreshData(true);
            setLiveStatus(stream && stream.readyState === EventSource.OPEN ? "Live alerts connected" : "Data refreshed", "connected");
        } finally {
            button.disabled = false;
        }
    });

    document.querySelector('[data-dashboard-action="suggestions"]').addEventListener("click", function () {
        document.querySelector(".safety-message").textContent =
            "If conditions worsen, move away from unstable slopes and blocked roads, and follow official local guidance.";
        document.querySelector(".safety-message").scrollIntoView({ behavior: "smooth", block: "center" });
    });

    document.getElementById("uploadPhotoButton").addEventListener("click", function () {
        const mediaInput = document.querySelector('#reportForm input[type="file"]');
        document.getElementById("reportForm").scrollIntoView({ behavior: "smooth", block: "center" });
        mediaInput.click();
    });

    document.querySelectorAll("[data-dashboard-nav]").forEach(function (button) {
        button.addEventListener("click", function () {
            document.querySelectorAll("[data-dashboard-nav]").forEach(function (item) { item.classList.remove("active"); });
            button.classList.add("active");
            const destinations = {
                "Home": document.getElementById("dashboardHome"),
                "Alerts": document.querySelector(".notification-section"),
                "Safety Tips": document.querySelector(".safety-message"),
                "Profile": document.querySelector(".dashboard-header")
            };
            const destination = destinations[button.dataset.dashboardNav];
            if (destination) destination.scrollIntoView({ behavior: "smooth", block: "center" });
        });
    });

    document.addEventListener("visibilitychange", function () {
        if (document.visibilityState === "visible" && currentCoordinates) refreshData(true);
    });

    initMap();
})();
