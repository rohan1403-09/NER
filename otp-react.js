(function () {
    const h = React.createElement;
    const rootEl = document.getElementById("reactCodeSlots");
    if (!rootEl || !window.ReactDOM) return;

    function CodeSlots() {
        const state = React.useState("");
        const code = state[0], setCode = state[1];
        const statusState = React.useState("idle");
        const status = statusState[0], setStatus = statusState[1];
        const input = React.useRef(null);

        React.useEffect(function () {
            const error = function () { setCode(""); setStatus("error"); window.trailSenseOtp = ""; input.current && input.current.focus(); };
            const success = function () { setStatus("success"); };
            window.addEventListener("trailsense:otp-error", error);
            window.addEventListener("trailsense:otp-success", success);
            return function () { window.removeEventListener("trailsense:otp-error", error); window.removeEventListener("trailsense:otp-success", success); };
        }, []);

        function change(event) {
            const next = String(event.target.value).replace(/\D/g, "").slice(0, 6);
            setCode(next); setStatus("idle"); window.trailSenseOtp = next;
            if (next.length === 6) window.dispatchEvent(new CustomEvent("trailsense:otpcomplete", { detail: { code: next } }));
        }

        return h("div", { className: "code-slots", "data-status": status, onClick: function () { input.current && input.current.focus(); } },
            h("input", { ref: input, className: "code-slots__input", value: code, onChange: change, inputMode: "numeric", autoComplete: "one-time-code", maxLength: 6, "aria-label": "Six digit verification code" }),
            h("div", { className: "code-slots__row", "aria-hidden": "true" },
                [0, 1, 2, 3, 4, 5].map(function (i) { return h("span", { className: "code-slots__slot" + (code[i] ? " is-filled" : ""), key: i }, code[i] && h("span", { className: "code-slots__digit" }, code[i])); })
            ),
            status === "success" && h("span", { className: "code-slots__success", "aria-hidden": "true" }, "✓")
        );
    }
    ReactDOM.createRoot(rootEl).render(h(CodeSlots));
})();
