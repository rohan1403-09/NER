(function () {
    const form = document.getElementById("otpForm");
    const error = document.getElementById("otpError");
    const otpSection = document.getElementById("otpSection");
    const dashboard = document.getElementById("dashboardSection");
    const help = document.getElementById("otpHelp");
    const resend = document.getElementById("resendOtpButton");
    let submitting = false;

    function showError(message) { error.textContent = message; error.hidden = false; }
    function clearError() { error.textContent = ""; error.hidden = true; }
    function usesSessionChallenge(flow) { return flow === "login" || flow === "session"; }
    function pendingAuth() {
        const fallback = window.pendingOtp || {};
        try {
            return {
                email: sessionStorage.getItem("pendingEmail") || fallback.email || "",
                name: sessionStorage.getItem("pendingName") || fallback.name || "",
                flow: sessionStorage.getItem("pendingFlow") || fallback.flow || "signup",
                challengeId: sessionStorage.getItem("pendingChallengeId") || fallback.challengeId || ""
            };
        } catch (e) {
            return {
                email: fallback.email || "",
                name: fallback.name || "",
                flow: fallback.flow || "signup",
                challengeId: fallback.challengeId || ""
            };
        }
    }

    async function verify(code) {
        if (submitting) return;
        if (!/^\d{6}$/.test(code)) { showError("Enter all 6 digits."); return; }
        const auth = pendingAuth();
        if (usesSessionChallenge(auth.flow) ? !auth.challengeId : !auth.email) {
            showError("Start again and request a new code.");
            return;
        }
        submitting = true;
        const button = form.querySelector("button[type=submit]");
        button.disabled = true;
        clearError();
        try {
            const data = usesSessionChallenge(auth.flow)
                ? await api("/api/auth/login/otp/verify", {
                    method: "POST",
                    json: { challenge_id: auth.challengeId, otp: code }
                })
                : await api("/api/auth/otp/verify", {
                    method: "POST",
                    json: { email: auth.email, otp: code, name: auth.name }
                });
            sessionStorage.setItem("token", data.token);
            sessionStorage.setItem("refreshToken", data.refreshToken);
            sessionStorage.removeItem("pendingEmail");
            sessionStorage.removeItem("pendingName");
            sessionStorage.removeItem("pendingFlow");
            sessionStorage.removeItem("pendingChallengeId");
            window.pendingOtp = null;
            window.dispatchEvent(new Event("trailsense:otp-success"));
            setTimeout(function () { otpSection.hidden = true; dashboard.hidden = false; document.dispatchEvent(new CustomEvent("trailsense:loggedin")); }, 350);
        } catch (e) {
            showError(e.message);
            window.dispatchEvent(new Event("trailsense:otp-error"));
        } finally {
            submitting = false;
            button.disabled = false;
        }
    }

    form.addEventListener("submit", function (event) { event.preventDefault(); verify(window.trailSenseOtp || ""); });
    window.addEventListener("trailsense:otpcomplete", function (event) { verify(event.detail.code); });
    resend.addEventListener("click", async function () {
        const auth = pendingAuth();
        if (usesSessionChallenge(auth.flow) ? !auth.challengeId : !auth.email) {
            showError("Start again to request a new code.");
            return;
        }
        resend.disabled = true;
        clearError();
        try {
            if (usesSessionChallenge(auth.flow)) {
                await api("/api/auth/login/otp/resend", {
                    method: "POST",
                    json: { challenge_id: auth.challengeId }
                });
            } else {
                await api("/api/auth/otp/resend", {
                    method: "POST",
                    json: { email: auth.email }
                });
            }
            help.textContent = "A new code was sent to " + auth.email + ".";
            window.dispatchEvent(new Event("trailsense:otp-error"));
        } catch (e) { showError(e.message); }
        finally { resend.disabled = false; }
    });
})();
