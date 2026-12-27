// Photo / video report upload
(function () {
    const form = document.getElementById("reportForm");
    if (!form) return;
    const status = document.getElementById("reportStatus");
    const locationInput = form.elements.namedItem("location");
    const attachLocation = form.elements.namedItem("attachLocation");
    const MAX_FILES = 5;

    function say(msg, isError) {
        status.textContent = msg;
        status.className = isError ? "form-error" : "";
        status.hidden = false;
    }

    function updateLocationMode() {
        const useGps = attachLocation.checked;
        locationInput.disabled = useGps;
        locationInput.required = !useGps;
    }

    function getPosition() {
        return new Promise(function (resolve) {
            if (!navigator.geolocation) return resolve(null);
            navigator.geolocation.getCurrentPosition(
                function (position) { resolve(position.coords); },
                function () { resolve(null); },
                { timeout: 8000 }
            );
        });
    }

    async function resolveLocation() {
        if (attachLocation.checked) {
            const coords = await getPosition();
            if (!coords) throw new Error("Could not get GPS. Allow location access or uncheck GPS and enter a place.");
            return { location: "Current GPS location", lat: coords.latitude, lon: coords.longitude };
        }

        const query = locationInput.value.trim();
        if (!query) throw new Error("Enter the area where you saw the problem.");
        const matches = await api("/api/gis/geocode?q=" + encodeURIComponent(query));
        if (!Array.isArray(matches) || !matches.length) {
            throw new Error("No matching place found. Try a road, landmark, district or city.");
        }

        const match = matches[0];
        const lat = Number(match.lat);
        const lon = Number(match.lon);
        if (!Number.isFinite(lat) || lat < -90 || lat > 90 || !Number.isFinite(lon) || lon < -180 || lon > 180) {
            throw new Error("The selected place did not return valid coordinates. Try another location.");
        }
        return {
            location: String(match.name || query).slice(0, 300),
            lat: lat,
            lon: lon
        };
    }

    attachLocation.addEventListener("change", updateLocationMode);
    updateLocationMode();

    form.addEventListener("submit", async function (event) {
        event.preventDefault();
        const files = form.querySelector("input[type=file]").files;
        if (files.length > MAX_FILES) return say("Choose at most " + MAX_FILES + " files.", true);

        const button = form.querySelector("button[type=submit]");
        button.disabled = true;
        try {
            say("Finding the report location…", false);
            const place = await resolveLocation();
            const fd = new FormData();
            fd.append("category", form.elements.category.value);
            fd.append("location", place.location);
            fd.append("description", form.elements.description.value);
            fd.append("lat", place.lat);
            fd.append("lon", place.lon);
            Array.prototype.forEach.call(files, function (file) { fd.append("media", file); });

            say("Uploading report…", false);
            const response = await api("/api/reports", { method: "POST", form: fd });
            say(response.message, false);
            form.reset();
            updateLocationMode();
            window.dispatchEvent(new CustomEvent("trailsense:report-submitted", { detail: place }));
        } catch (error) {
            say(error.message, true);
        } finally {
            button.disabled = false;
        }
    });
})();
