const statusMessage = document.getElementById("verify-status-message");
const descriptionEl = document.getElementById("verify-description");
const goToLoginBtn = document.getElementById("go-to-login-btn");

const verifyCodeForm = document.getElementById("verify-code-form");
const verifyEmailInput = document.getElementById("verify-email-input");
const verifyCodeInput = document.getElementById("verify-code-input");
const verifyCodeBtn = document.getElementById("verify-code-btn");
const codeFeedback = document.getElementById("code-feedback");

const resendSection = document.getElementById("resend-section");
const resendCodeBtn = document.getElementById("resend-code-btn");
const resendFeedback = document.getElementById("resend-feedback");

const urlParams = new URLSearchParams(window.location.search);
const token = urlParams.get("token");
const emailParam = urlParams.get("email");
const justSent = urlParams.get("sent") === "1";

function showVerifiedSuccess() {
    statusMessage.style.display = "block";
    statusMessage.classList.remove("error");
    statusMessage.textContent = "Email verified successfully! Your account is active and you can now sign in.";
    descriptionEl.textContent = "All set! Your email address has been verified and your account has been created.";
    goToLoginBtn.style.display = "flex";
    verifyCodeForm.style.display = "none";
    resendSection.style.display = "none";
}

async function verifyToken(verificationToken) {
    verifyCodeForm.style.display = "none";
    resendSection.style.display = "none";
    statusMessage.style.display = "block";
    statusMessage.classList.remove("error");
    statusMessage.textContent = "Verifying your email...";

    try {
        const response = await fetch("/api/users/verify-email", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({ token: verificationToken }),
        });

        const data = await response.json().catch(() => ({}));

        if (response.ok) {
            showVerifiedSuccess();
        } else {
            statusMessage.classList.add("error");
            statusMessage.textContent = data.detail || "Invalid or expired verification link.";
            descriptionEl.textContent = "Could not verify using the link. You can enter the 6-digit code or request a new one.";
            verifyCodeForm.style.display = "block";
            resendSection.style.display = "block";
        }
    } catch (error) {
        statusMessage.classList.add("error");
        statusMessage.textContent = "Server connection error. Please try again.";
        verifyCodeForm.style.display = "block";
        resendSection.style.display = "block";
    }
}

if (emailParam && verifyEmailInput) {
    verifyEmailInput.value = emailParam;
}

if (token) {
    verifyToken(token);
} else if (justSent && emailParam) {
    statusMessage.style.display = "block";
    statusMessage.classList.remove("error");
    statusMessage.textContent = `We sent a 6-digit code and a confirmation link to ${emailParam}.`;
    if (verifyCodeInput) verifyCodeInput.focus();
}

if (verifyCodeInput) {
    verifyCodeInput.addEventListener("input", () => {
        verifyCodeInput.value = verifyCodeInput.value.replace(/\D/g, "").slice(0, 6);
    });
}

if (verifyCodeForm) {
    verifyCodeForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const email = verifyEmailInput.value.trim();
        const code = verifyCodeInput.value.trim();

        codeFeedback.textContent = "";
        codeFeedback.classList.remove("error");

        if (!email) {
            codeFeedback.classList.add("error");
            codeFeedback.textContent = "Please enter your email address.";
            return;
        }

        if (!/^\d{6}$/.test(code)) {
            codeFeedback.classList.add("error");
            codeFeedback.textContent = "Enter the 6-digit code sent to your email.";
            return;
        }

        verifyCodeBtn.disabled = true;
        const span = verifyCodeBtn.querySelector("span");
        const originalText = span.textContent;
        span.textContent = "VERIFYING...";

        try {
            const response = await fetch("/api/users/verify-email", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                },
                body: JSON.stringify({ email, code }),
            });

            const data = await response.json().catch(() => ({}));

            if (response.ok) {
                showVerifiedSuccess();
            } else {
                codeFeedback.classList.add("error");
                codeFeedback.textContent = data.detail || "Invalid or expired code.";
            }
        } catch (error) {
            codeFeedback.classList.add("error");
            codeFeedback.textContent = "Server connection error. Please try again.";
        } finally {
            verifyCodeBtn.disabled = false;
            span.textContent = originalText;
        }
    });
}

if (resendCodeBtn) {
    resendCodeBtn.addEventListener("click", async () => {
        const email = verifyEmailInput.value.trim();
        resendFeedback.textContent = "";
        resendFeedback.classList.remove("error");

        if (!email) {
            resendFeedback.classList.add("error");
            resendFeedback.textContent = "Enter your email above to resend the code.";
            verifyEmailInput.focus();
            return;
        }

        resendCodeBtn.disabled = true;
        const originalText = resendCodeBtn.textContent;
        resendCodeBtn.textContent = "SENDING...";

        try {
            const response = await fetch("/api/users/resend-verification", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                },
                body: JSON.stringify({ email }),
            });

            if (response.ok) {
                resendFeedback.textContent = "If there is a pending registration for this email, we have sent a new verification code and confirmation link.";
                if (verifyCodeInput) {
                    verifyCodeInput.value = "";
                    verifyCodeInput.focus();
                }
            } else {
                const data = await response.json().catch(() => ({}));
                resendFeedback.classList.add("error");
                resendFeedback.textContent = data.detail || "Could not resend the code.";
            }
        } catch (error) {
            resendFeedback.classList.add("error");
            resendFeedback.textContent = "Server connection error. Please try again.";
        } finally {
            resendCodeBtn.disabled = false;
            resendCodeBtn.textContent = originalText;
        }
    });
}
