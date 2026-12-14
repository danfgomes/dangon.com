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
    statusMessage.textContent = "E-mail confirmado com sucesso! Sua conta está ativa e você já pode entrar.";
    descriptionEl.textContent = "Tudo certo! Seu endereço de e-mail foi validado e sua conta foi criada.";
    goToLoginBtn.style.display = "flex";
    verifyCodeForm.style.display = "none";
    resendSection.style.display = "none";
}

async function verifyToken(verificationToken) {
    verifyCodeForm.style.display = "none";
    resendSection.style.display = "none";
    statusMessage.style.display = "block";
    statusMessage.classList.remove("error");
    statusMessage.textContent = "Verificando seu e-mail...";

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
            statusMessage.textContent = data.detail || "Link de verificação inválido ou expirado.";
            descriptionEl.textContent = "Não foi possível confirmar pelo link. Você pode digitar o código de 6 dígitos ou solicitar um novo envio.";
            verifyCodeForm.style.display = "block";
            resendSection.style.display = "block";
        }
    } catch (error) {
        statusMessage.classList.add("error");
        statusMessage.textContent = "Erro de conexão com o servidor. Tente novamente.";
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
    statusMessage.textContent = `Enviamos um código de 6 dígitos e um link de confirmação para ${emailParam}.`;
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
            codeFeedback.textContent = "Informe o seu e-mail.";
            return;
        }

        if (!/^\d{6}$/.test(code)) {
            codeFeedback.classList.add("error");
            codeFeedback.textContent = "Digite os 6 dígitos do código enviado para o seu e-mail.";
            return;
        }

        verifyCodeBtn.disabled = true;
        const span = verifyCodeBtn.querySelector("span");
        const originalText = span.textContent;
        span.textContent = "VERIFICANDO...";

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
                codeFeedback.textContent = data.detail || "Código inválido ou expirado.";
            }
        } catch (error) {
            codeFeedback.classList.add("error");
            codeFeedback.textContent = "Erro de conexão com o servidor. Tente novamente.";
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
            resendFeedback.textContent = "Informe seu e-mail acima para reenviar o código.";
            verifyEmailInput.focus();
            return;
        }

        resendCodeBtn.disabled = true;
        const originalText = resendCodeBtn.textContent;
        resendCodeBtn.textContent = "ENVIANDO...";

        try {
            const response = await fetch("/api/users/resend-verification", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                },
                body: JSON.stringify({ email }),
            });

            if (response.ok) {
                resendFeedback.textContent = "Se houver um cadastro pendente para este e-mail, enviamos um novo código e link de confirmação.";
                if (verifyCodeInput) {
                    verifyCodeInput.value = "";
                    verifyCodeInput.focus();
                }
            } else {
                const data = await response.json().catch(() => ({}));
                resendFeedback.classList.add("error");
                resendFeedback.textContent = data.detail || "Não foi possível reenviar o código.";
            }
        } catch (error) {
            resendFeedback.classList.add("error");
            resendFeedback.textContent = "Erro de conexão com o servidor. Tente novamente.";
        } finally {
            resendCodeBtn.disabled = false;
            resendCodeBtn.textContent = originalText;
        }
    });
}
