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
    submitBtn.querySelector("span").textContent = "SENDING...";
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
            feedback.textContent = data.detail || "Could not process the request.";
            return;
        }

        feedback.textContent = "If an account exists with this email, you will receive instructions to reset your password shortly.";
        form.reset();
    } catch (error) {
        feedback.classList.add("error");
        feedback.textContent = "Server connection error. Please try again.";
    } finally {
        submitBtn.disabled = false;
        submitBtn.querySelector("span").textContent = originalText;
    }
});
