(function () {
    function mount(root) {
        const items = (root.dataset.items || "Map|Satellite|Terrain").split("|");
        const values = (root.dataset.values || "m|k|p").split("|");
        let active = Math.max(0, values.indexOf(root.dataset.defaultValue || values[0]));
        const existingButtons = Array.from(root.querySelectorAll(":scope > button"));
        const buttons = existingButtons.length ? existingButtons : items.map(function (label, index) {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "rubber-segment__item";
            button.textContent = label;
            button.dataset.value = values[index] || String(index);
            button.setAttribute("aria-checked", String(index === active));
            button.addEventListener("click", function () { select(index, true); });
            return button;
        });
        if (existingButtons.length) {
            buttons.forEach(function (button, index) {
                button.classList.add("rubber-segment__item");
                button.setAttribute("aria-checked", String(index === active));
                button.addEventListener("click", function () { select(index, true); });
            });
        }
        const thumb = document.createElement("span");
        thumb.className = "rubber-segment__thumb";
        thumb.setAttribute("aria-hidden", "true");
        root.appendChild(thumb);

        function position(animate) {
            const button = buttons[active];
            if (!button) return;
            if (root.classList.contains("sidebar-rubber-segment")) {
                root.style.setProperty("--rs-thumb-top", button.offsetTop + "px");
                root.style.setProperty("--rs-thumb-height", button.offsetHeight + "px");
            } else {
                root.style.setProperty("--rs-thumb-left", button.offsetLeft + "px");
                root.style.setProperty("--rs-thumb-width", button.offsetWidth + "px");
            }
            if (animate) {
                root.classList.add("is-moving");
                window.setTimeout(function () { root.classList.remove("is-moving"); }, 320);
            }
        }
        function select(index, notify) {
            if (index < 0 || index >= buttons.length) return;
            active = index;
            buttons.forEach(function (button, i) { button.setAttribute("aria-checked", String(i === active)); });
            position(true);
            if (notify) root.dispatchEvent(new CustomEvent("rubbersegmentchange", { detail: { value: values[active], index: active } }));
        }
        window.addEventListener("resize", function () { position(false); });
        window.requestAnimationFrame(function () { position(false); });
        root.rubberSegment = { select: select };
    }
    window.addEventListener("DOMContentLoaded", function () {
        document.querySelectorAll("[data-rubber-segment]").forEach(mount);
    });
})();
