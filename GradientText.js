(function () {
    const TAU = Math.PI * 2;
    const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

    function mountGradientText(root) {
        if (root.dataset.gradientMounted === "true") return;
        root.dataset.gradientMounted = "true";
        const colors = (root.dataset.colors || "#06b6d4,#95bcb1,#40ffaa").split(",");
        const speed = Math.max(.2, Number(root.dataset.animationSpeed || 8));
        const scale = clamp(Number(root.dataset.scale || 3), 1, 6);
        const glow = clamp(Number(root.dataset.glow || .4), 0, 1);
        const staticMode = window.matchMedia(
            "(max-width: 700px), (prefers-reduced-motion: reduce)"
        ).matches;
        const state = { time: 0, visible: true, raf: 0, last: 0 };
        const label = root.textContent;
        root.textContent = "";
        const inner = document.createElement("span");
        inner.className = "gradient-text__inner";
        const content = document.createElement("span");
        content.className = "gradient-text__content";
        content.textContent = label;
        inner.appendChild(content);
        if (staticMode) {
            root.appendChild(inner);
            root.style.setProperty("--gt-glow", "0");
            root.style.setProperty("--gt-gradient", `linear-gradient(90deg, ${colors.join(", ")})`);
            return;
        }
        const glowLayer = document.createElement("span");
        glowLayer.className = "gradient-text__glow";
        glowLayer.setAttribute("aria-hidden", "true");
        glowLayer.textContent = label;
        inner.appendChild(glowLayer);
        root.appendChild(inner);
        root.style.setProperty("--gt-glow", glow);

        function paint() {
            const cycle = state.time / speed;
            const blobs = colors.map((color, index) => {
                const spin = cycle * TAU;
                const rate = .55 + ((index * .618) % 1) * .5;
                const x = 50 + 44 * Math.sin(spin * rate + index * 2.1);
                const y = 50 + 40 * Math.sin(spin * (rate * .83 + .21) + index * 1.3);
                return `radial-gradient(ellipse ${(22 + 12 * scale).toFixed(1)}% ${(60 + 30 * scale).toFixed(1)}% at ${x.toFixed(2)}% ${y.toFixed(2)}%, ${color} 0%, transparent 100%)`;
            });
            root.style.setProperty("--gt-gradient", `${blobs.join(", ")}, linear-gradient(90deg, ${colors.join(", ")})`);
        }

        function tick(now) {
            state.raf = 0;
            const dt = Math.min(.05, Math.max(0, (now - state.last) / 1000));
            state.last = now;
            state.time += dt;
            paint();
            if (state.visible) state.raf = requestAnimationFrame(tick);
        }

        const observer = "IntersectionObserver" in window ? new IntersectionObserver(entries => {
            state.visible = entries.some(entry => entry.isIntersecting);
            if (state.visible && !state.raf) {
                state.last = performance.now();
                state.raf = requestAnimationFrame(tick);
            }
        }) : null;
        if (observer) observer.observe(root);
        state.last = performance.now();
        state.raf = requestAnimationFrame(tick);
    }

    window.initGradientText = function () {
        document.querySelectorAll("[data-gradient-text]").forEach(mountGradientText);
    };
    window.addEventListener("DOMContentLoaded", window.initGradientText);
})();
