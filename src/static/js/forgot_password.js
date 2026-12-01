const form = document.getElementById("forgot-password-form");
const emailInput = document.getElementById("email");
const submitBtn = document.getElementById("submit-btn");
const feedback = document.getElementById("feedback-message");

form.addEventListener("submit", async (e) => {
    e.preventDefault();

    const email = emailInput.value.trim();
    if (!email) return;

    submitBtn.disabled = true;
    const originalText = submitBtn.querySelector("span").textContent;
    submitBtn.querySelector("span").textContent = "ENVIANDO...";
    feedback.textContent = "";
    feedback.classList.remove("error");

    try {
        const response = await fetch("/api/users/forgot-password", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({ email }),
        });

        const data = await response.json();

        if (!response.ok) {
            feedback.classList.add("error");
            feedback.textContent = data.detail || "Não foi possível processar a solicitação.";
            return;
        }

        feedback.textContent = "Se uma conta existir com este e-mail, você receberá as instruções para redefinir sua senha em instantes.";
        form.reset();
    } catch (error) {
        feedback.classList.add("error");
        feedback.textContent = "Erro de conexão com o servidor. Tente novamente.";
    } finally {
        submitBtn.disabled = false;
        submitBtn.querySelector("span").textContent = originalText;
    }
});
