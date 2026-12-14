import { getCurrentUser, setToken, logout, clearUserCache } from '/static/js/auth.js';
import { getErrorMessage, showModal, hideModal } from '/static/js/utils.js';

export function showFeedbackModal(modalId, messageId, messageText) {
    if (messageId && messageText) {
        const messageElement = document.getElementById(messageId);
        if (messageElement) {
            messageElement.textContent = messageText;
        }
    }

    const openModalEl = document.querySelector('.modal.show');

    if (openModalEl && openModalEl.id !== modalId) {
        openModalEl.addEventListener('hidden.bs.modal', () => {
            document.querySelectorAll('.modal-backdrop').forEach(el => el.remove());
            document.body.classList.remove('modal-open');
            document.body.style.overflow = '';
            document.body.style.paddingRight = '';
            showModal(modalId);
        }, { once: true });

        const currentInstance = bootstrap.Modal.getInstance(openModalEl);
        if (currentInstance) {
            currentInstance.hide();
        }
    } else {
        showModal(modalId);
    }
}

document.addEventListener("DOMContentLoaded", async () => {
    const loginForm = document.getElementById("loginForm");
    const openModalBtn = document.getElementById("open-modal-btn");
    const accountBtn = document.getElementById("account-btn");
    const logoutBtn = document.getElementById("logout-btn");
    const loginBtn = document.getElementById("login-btn");

    const urlParams = new URLSearchParams(window.location.search);
    if (urlParams.get('login') === 'true') {
        showModal('loginModal');
        window.history.replaceState({}, document.title, window.location.pathname);
    }

    async function updateUI() {
        const user = await getCurrentUser();

        if (user) {
            if (loginBtn) loginBtn.style.display = "none";
            if (logoutBtn) logoutBtn.style.display = "inline-block";
            if (accountBtn) accountBtn.style.display = "inline-block";

            if (openModalBtn) {
                openModalBtn.style.display = (user.role === "admin" || user.is_admin === true)
                    ? "inline-block"
                    : "none";
            }
        } else {
            if (loginBtn) loginBtn.style.display = "inline-block";
            if (logoutBtn) logoutBtn.style.display = "none";
            if (accountBtn) accountBtn.style.display = "none";
            if (openModalBtn) openModalBtn.style.display = "none";
        }
    }

    await updateUI();

    if (logoutBtn) {
        logoutBtn.addEventListener("click", () => logout());
    }

    if (loginForm) {
        loginForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            const emailInput = document.getElementById("email");
            const passwordInput = document.getElementById("password");
            if (!emailInput || !passwordInput) return;

            const formData = new URLSearchParams();
            formData.append("username", emailInput.value);
            formData.append("password", passwordInput.value);

            try {
                const response = await fetch("/api/users/token", {
                    method: "POST",
                    headers: { "Content-Type": "application/x-www-form-urlencoded" },
                    body: formData
                });

                if (response.ok) {
                    const data = await response.json();
                    setToken(data.access_token);
                    clearUserCache();
                    hideModal('loginModal');
                    loginForm.reset();
                    await updateUI();
                } else {
                    const errorData = await response.json().catch(() => ({}));
                    let mensagem = errorData.detail ? getErrorMessage(errorData) : "Credenciais inválidas.";
                    if (response.status === 403) {
                        mensagem = "Seu e-mail ainda não foi confirmado. Acesse /verify-email para digitar o código de 6 dígitos ou solicitar um novo envio.";
                    }
                    showFeedbackModal('errorModal', 'errorMessage', mensagem);
                }
            } catch (error) {
                console.error("Erro na requisição de login:", error);
                showFeedbackModal('errorModal', 'errorMessage', 'Erro de comunicação com o servidor.');
            }
        });
    }
});
