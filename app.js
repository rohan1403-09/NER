  (function () {
    const signInSection = document.getElementById("signInSection");
    const signInForm = document.getElementById("signInForm");
    const openLoginButton = document.getElementById("openLoginButton");
    const loginSection = document.getElementById("loginSection");
    const backToSignInButton = document.getElementById("backToSignInButton");
    const loginForm = document.getElementById("loginForm");
      const loginEmailInput = document.getElementById("loginEmailInput");
    const otpSection = document.getElementById("otpSection");
    const otpInput = document.getElementById("otpInput");
      const otpHelp = document.getElementById("otpHelp");
    const localHost = ["localhost", "127.0.0.1", "::1"].includes(window.location.hostname);

    document.querySelectorAll("[data-local-preview]").forEach(function (button) {
        if (!localHost) {
            button.remove();
            return;
        }
        button.addEventListener("click", function () {
            window.localPreview = true;
            signInSection.hidden = true;
            loginSection.hidden = true;
            otpSection.hidden = true;
            document.getElementById("dashboardSection").hidden = false;
            document.dispatchEvent(new CustomEvent("trailsense:loggedin"));
        });
    });

    function formError(form, message) {
        let p = form.querySelector(".form-error");
        if (!p) {
            p = document.createElement("p");
            p.className = "form-error";
            p.setAttribute("role", "alert");
            form.appendChild(p);
        }
        p.textContent = message;
        p.hidden = !message;
    }

    function goToOtp(fromSection, email, name) {
        window.pendingOtp = { email: email, name: name || "" };
        try {
            sessionStorage.setItem("pendingEmail", email);
            sessionStorage.setItem("pendingName", name || "");
        } catch (e) { /* storage blocked; the flow still works for this page load */ }
        fromSection.hidden = true;
        otpSection.hidden = false;
        if (otpHelp) otpHelp.textContent = "Enter the 6-digit code sent to " + email + ".";
        otpInput.focus();
    }

    async function submit(form, section, path, payload, name) {
        const button = form.querySelector("button[type=submit]");
        formError(form, "");
        button.disabled = true;
        try {
            const data = await api(path, { method: "POST", json: payload });
            if (data.devOtp) console.info("DEV OTP (console email provider):", data.devOtp);
            goToOtp(section, payload.email, name);
        } catch (e) {
            formError(form, e.message);
        } finally {
            button.disabled = false;
        }
    }

    openLoginButton.addEventListener("click", function () {
        signInSection.hidden = true;
        loginSection.hidden = false;
        loginEmailInput.focus();
    });

    backToSignInButton.addEventListener("click", function () {
        loginSection.hidden = true;
        signInSection.hidden = false;
    });

    signInForm.addEventListener("submit", function (event) {
        event.preventDefault();
        const d = new FormData(signInForm);
        const name = String(d.get("name") || "").trim();
        submit(signInForm, signInSection, "/api/auth/register", {
            name: name,
            email: String(d.get("email") || "").trim(),
            password: String(d.get("password") || ""),
            location: String(d.get("location") || "").trim()
        }, name);
    });

    loginForm.addEventListener("submit", function (event) {
        event.preventDefault();
        const d = new FormData(loginForm);
        submit(loginForm, loginSection, "/api/auth/login", {
            email: String(d.get("email") || "").trim()
        }, "");
    });
})();
