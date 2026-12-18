import { getCurrentUser, getToken, clearUserCache } from '/static/js/auth.js';
import { getErrorMessage } from '/static/js/utils.js';
import { showFeedbackModal } from '/static/js/main.js';

document.addEventListener("DOMContentLoaded", async () => {
    const updateProfileForm = document.getElementById('updateProfileForm');
    if (!updateProfileForm) return;

    const apiBaseUrl = '/api/users';
    const user = await getCurrentUser();

    if (!user) {
        window.location.href = "/?login=true";
        return;
    }

    const userId = user.id;
    const inputFullName = document.getElementById('full_name');
    const inputEmail = document.getElementById('email');
    const btnSalvar = document.getElementById('btn-salvar-perfil');

    if (inputFullName) inputFullName.value = user.full_name || user.username || '';
    if (inputEmail) inputEmail.value = user.email || '';

    updateProfileForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const token = getToken();
        const formData = new FormData(updateProfileForm);
        const payload = {
            username: formData.get("full_name"),
            email: formData.get("email")
        };

        try {
            if (btnSalvar) {
                btnSalvar.disabled = true;
                btnSalvar.textContent = 'Saving...';
            }

            const response = await fetch(`${apiBaseUrl}/${userId}`, {
                method: 'PATCH',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`
                },
                body: JSON.stringify(payload)
            });

            if (response.ok) {
                const updated = await response.json().catch(() => ({}));
                clearUserCache();
                if (updated.is_verified === false && updated.email) {
                    const msg = 'Profile updated! We sent a verification code to your new email address.';
                    showFeedbackModal('successModal', 'successMessage', msg);
                    const modalEl = document.getElementById('successModal');
                    if (modalEl) {
                        modalEl.addEventListener('hidden.bs.modal', () => {
                            window.location.href = `/verify-email?email=${encodeURIComponent(updated.email)}&sent=1`;
                        }, { once: true });
                    }
                } else {
                    showFeedbackModal('successModal', 'successMessage', 'Profile updated successfully!');
                }
            } else {
                const errorData = await response.json().catch(() => ({}));
                const mensagem = errorData.detail ? getErrorMessage(errorData) : "Error updating profile.";
                showFeedbackModal('errorModal', 'errorMessage', mensagem);
            }
        } catch (error) {
            console.error('Profile update error:', error);
            alert('Failed to communicate with the server.');
        } finally {
            if (btnSalvar) {
                btnSalvar.disabled = false;
                btnSalvar.textContent = 'Save changes';
            }
        }
    });

    const avatarContainer = document.getElementById('avatar-container');
    const btnAlterar = document.getElementById('btn-alterar-foto');
    const inputFicheiro = document.getElementById('avatar-upload');
    const btnRemover = document.getElementById('btn-remover-foto');

    if (avatarContainer && btnAlterar && inputFicheiro) {
        const avatarUrl = user.image_path || '/static/images/default.jpg';
        avatarContainer.innerHTML = `<img src="${avatarUrl}" alt="Avatar" class="photo-avatar" style="width: 100%; height: 100%; object-fit: cover; border-radius: 50%;">`;
        if (user.image_file && btnRemover) {
            btnRemover.style.display = "inline-block";
        }

        btnAlterar.addEventListener('click', () => inputFicheiro.click());

        inputFicheiro.addEventListener('change', async (event) => {
            const file = event.target.files[0];
            if (!file) return;

            const formData = new FormData();
            formData.append('file', file);
            const token = getToken();

            try {
                btnAlterar.disabled = true;
                btnAlterar.textContent = 'Uploading...';

                const response = await fetch(`${apiBaseUrl}/${userId}/picture`, {
                    method: 'PATCH',
                    headers: { "Authorization": `Bearer ${token}` },
                    body: formData
                });

                if (response.ok) {
                    window.location.reload();
                } else {
                    const errorData = await response.json().catch(() => ({}));
                    alert(errorData.detail ? getErrorMessage(errorData) : 'Error uploading image.');
                }
            } catch (error) {
                console.error('Error:', error);
                alert('Server connection error.');
            } finally {
                btnAlterar.disabled = false;
                btnAlterar.textContent = 'Change photo';
                inputFicheiro.value = '';
            }
        });

        if (btnRemover) {
            btnRemover.addEventListener('click', async () => {
                if (!confirm('Are you sure you want to remove your profile picture?')) return;
                const token = getToken();

                try {
                    btnRemover.disabled = true;
                    btnRemover.textContent = 'Removing...';

                    const response = await fetch(`${apiBaseUrl}/${userId}/picture`, {
                        method: 'DELETE',
                        headers: { "Authorization": `Bearer ${token}` }
                    });

                    if (response.ok) {
                        window.location.reload();
                    } else {
                        const errorData = await response.json().catch(() => ({}));
                        alert(errorData.detail ? getErrorMessage(errorData) : 'Error removing image.');
                        btnRemover.disabled = false;
                        btnRemover.textContent = 'Remove';
                    }
                } catch (error) {
                    console.error('Error:', error);
                    alert('Server connection error.');
                    btnRemover.disabled = false;
                    btnRemover.textContent = 'Remove';
                }
            });
        }
    }
});
