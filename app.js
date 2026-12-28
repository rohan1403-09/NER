  (function () {
    const signInSection = document.getElementById("signInSection");
    const signInForm = document.getElementById("signInForm");
    const openLoginButton = document.getElementById("openLoginButton");
    const loginSection = document.getElementById("loginSection");
    const backToSignInButton = document.getElementById("backToSignInButton");
    const loginForm = document.getElementById("loginForm");
    const loginEmailInput = document.getElementById("loginEmailInput");
    const signOutButton = document.getElementById("signOutButton");
    const dashboardSection = document.getElementById("dashboardSection");
    const otpSection = document.getElementById("otpSection");
    const otpHelp = document.getElementById("otpHelp");

    function showDashboard(session) {
        try {
            sessionStorage.setItem("token", session.token);
            sessionStorage.setItem("refreshToken", session.refreshToken);
            sessionStorage.removeItem("pendingEmail");
            sessionStorage.removeItem("pendingName");
            sessionStorage.removeItem("pendingFlow");
            sessionStorage.removeItem("pendingChallengeId");
        } catch (e) {
            throw new Error("Browser storage is unavailable. Enable session storage to sign in.");
        }
        signInSection.hidden = true;
        loginSection.hidden = true;
        otpSection.hidden = true;
        dashboardSection.hidden = false;
        document.dispatchEvent(new CustomEvent("trailsense:loggedin"));
    }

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

    function goToOtp(fromSection, email, name, flow, challengeId) {
        window.pendingOtp = {
            email: email,
            name: name || "",
            flow: flow || "signup",
            challengeId: challengeId || ""
        };
        try {
            sessionStorage.setItem("pendingEmail", email);
            sessionStorage.setItem("pendingName", name || "");
            sessionStorage.setItem("pendingFlow", flow || "signup");
            sessionStorage.setItem("pendingChallengeId", challengeId || "");
        } catch (e) { /* storage blocked; the flow still works for this page load */ }
        fromSection.hidden = true;
        otpSection.hidden = false;
        if (otpHelp) otpHelp.textContent = "Enter the 6-digit code sent to " + email + ".";
        const otpInput = document.querySelector("#reactCodeSlots .code-slots__input");
        if (otpInput) otpInput.focus();
    }

    async function submit(form, section, path, payload, name, flow) {
        const button = form.querySelector("button[type=submit]");
        formError(form, "");
        button.disabled = true;
        try {
            const data = await api(path, { method: "POST", json: payload });
            if (data.token) showDashboard(data);
            else if (data.otpSent) goToOtp(section, payload.email, name, data.otpFlow || flow, data.challengeId);
            else throw new Error("Could not start email verification. Try again.");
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
        }, name, "signup");
    });

    loginForm.addEventListener("submit", function (event) {
        event.preventDefault();
        const d = new FormData(loginForm);
        submit(loginForm, loginSection, "/api/auth/login", {
            email: String(d.get("email") || "").trim(),
            password: String(d.get("password") || "")
        }, "", "login");
    });

    signOutButton.addEventListener("click", async function () {
        signOutButton.disabled = true;
        try {
            await api("/api/auth/logout", {
                method: "POST",
                json: { refresh_token: sessionStorage.getItem("refreshToken") || "" }
            });
        } catch (e) {
            console.error("Could not invalidate the Supabase session.", e);
        } finally {
            try {
                sessionStorage.removeItem("token");
                sessionStorage.removeItem("refreshToken");
                sessionStorage.removeItem("pendingEmail");
                sessionStorage.removeItem("pendingName");
                sessionStorage.removeItem("pendingFlow");
                sessionStorage.removeItem("pendingChallengeId");
            } catch (e) {
                console.warn("Could not clear browser session data.", e);
            }
            dashboardSection.hidden = true;
            signInSection.hidden = false;
            signOutButton.disabled = false;
        }
    });
})();
