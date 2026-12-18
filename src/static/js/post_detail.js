import { getCurrentUser, getToken } from './auth.js';

function formatCommentDate(isoString) {
    if (!isoString) return "";
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleString("en-US", {
        month: "short",
        day: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
    });
}

function createCommentElement(comment, isAdmin, postId, onDeleted) {
    const item = document.createElement("article");
    item.className = "comment-card";
    item.dataset.commentId = String(comment.id);

    const topRow = document.createElement("div");
    topRow.className = "comment-card-header";

    const authorWrap = document.createElement("div");
    authorWrap.className = "comment-author-wrap";

    const avatar = document.createElement("img");
    avatar.className = "comment-avatar";
    avatar.src = (comment.author && comment.author.image_path) || "/static/profile_pics/default.jpg";
    avatar.alt = (comment.author && comment.author.username) || "User";

    const meta = document.createElement("div");
    meta.className = "comment-author-meta";

    const authorName = document.createElement("span");
    authorName.className = "comment-author-name";
    authorName.textContent = (comment.author && comment.author.username) || "User";

    const dateEl = document.createElement("span");
    dateEl.className = "comment-date";
    dateEl.textContent = formatCommentDate(comment.date_posted);

    meta.appendChild(authorName);
    meta.appendChild(dateEl);
    authorWrap.appendChild(avatar);
    authorWrap.appendChild(meta);
    topRow.appendChild(authorWrap);

    if (isAdmin) {
        const deleteBtn = document.createElement("button");
        deleteBtn.type = "button";
        deleteBtn.className = "comment-delete-btn";
        deleteBtn.textContent = "Delete";
        deleteBtn.title = "Delete comment";

        deleteBtn.addEventListener("click", async () => {
            if (!confirm("Are you sure you want to delete this comment?")) return;

            deleteBtn.disabled = true;
            deleteBtn.textContent = "Deleting...";

            try {
                const token = getToken();
                const response = await fetch(`/api/posts/${postId}/comments/${comment.id}`, {
                    method: "DELETE",
                    headers: { Authorization: `Bearer ${token}` },
                });

                if (response.ok || response.status === 204) {
                    item.remove();
                    onDeleted();
                } else {
                    const data = await response.json().catch(() => ({}));
                    alert(data.detail || "Could not delete the comment.");
                    deleteBtn.disabled = false;
                    deleteBtn.textContent = "Delete";
                }
            } catch (error) {
                alert("Failed to communicate with the server.");
                deleteBtn.disabled = false;
                deleteBtn.textContent = "Delete";
            }
        });

        topRow.appendChild(deleteBtn);
    }

    const body = document.createElement("p");
    body.className = "comment-content";
    body.textContent = comment.content;

    item.appendChild(topRow);
    item.appendChild(body);
    return item;
}

document.addEventListener("DOMContentLoaded", async () => {
    const deletePostBtn = document.getElementById("delete-post-btn");
    const commentSection = document.getElementById("comment-section");

    const user = await getCurrentUser();
    const isAdmin = Boolean(user && (user.role === "admin" || user.is_admin === true));

    if (deletePostBtn) {
        if (user) {
            const authorId = deletePostBtn.getAttribute("data-author-id");
            const isOwner = String(user.id) === String(authorId);

            if (isOwner && isAdmin) {
                deletePostBtn.style.display = "inline-block";
            }
        }

        deletePostBtn.addEventListener("click", async () => {
            const confirmacao = confirm("Are you sure you want to delete this post?");
            if (!confirmacao) return;

            deletePostBtn.disabled = true;
            deletePostBtn.innerText = "Deleting...";

            const postId = deletePostBtn.getAttribute("data-post-id");
            const token = getToken();

            try {
                const response = await fetch(`/api/posts/${postId}`, {
                    method: "DELETE",
                    headers: { Authorization: `Bearer ${token}` },
                });

                if (response.ok || response.status === 204) {
                    window.location.href = "/posts";
                } else {
                    alert("Error deleting post. Please check your permissions.");
                    deletePostBtn.disabled = false;
                    deletePostBtn.innerText = "×";
                }
            } catch (error) {
                alert("Failed to communicate with the server.");
                deletePostBtn.disabled = false;
                deletePostBtn.innerText = "×";
            }
        });
    }

    if (!commentSection) return;

    const postId = commentSection.getAttribute("data-post-id");
    const loginPrompt = document.getElementById("comment-login-prompt");
    const commentForm = document.getElementById("comment-form");
    const commentInput = document.getElementById("comment-input");
    const commentSubmitBtn = document.getElementById("comment-submit-btn");
    const commentCharCount = document.getElementById("comment-char-count");
    const commentFeedback = document.getElementById("comment-feedback");
    const commentsList = document.getElementById("comments-list");
    const commentsCount = document.getElementById("comments-count");

    if (user) {
        if (loginPrompt) loginPrompt.style.display = "none";
        if (commentForm) commentForm.style.display = "flex";
    } else {
        if (loginPrompt) loginPrompt.style.display = "flex";
        if (commentForm) commentForm.style.display = "none";
    }

    function updateCountAndEmptyState() {
        const cards = commentsList.querySelectorAll(".comment-card");
        if (commentsCount) commentsCount.textContent = String(cards.length);
        if (cards.length === 0) {
            commentsList.innerHTML = "";
            const empty = document.createElement("p");
            empty.className = "comments-empty";
            empty.textContent = "No comments yet. Be the first to comment!";
            commentsList.appendChild(empty);
        }
    }

    async function loadComments() {
        try {
            const response = await fetch(`/api/posts/${postId}/comments`);
            if (!response.ok) {
                throw new Error("Error loading comments");
            }
            const comments = await response.json();
            commentsList.innerHTML = "";

            if (comments.length === 0) {
                updateCountAndEmptyState();
                return;
            }

            for (const comment of comments) {
                const el = createCommentElement(comment, isAdmin, postId, updateCountAndEmptyState);
                commentsList.appendChild(el);
            }
            if (commentsCount) commentsCount.textContent = String(comments.length);
        } catch (error) {
            commentsList.innerHTML = "";
            const err = document.createElement("p");
            err.className = "comments-empty";
            err.textContent = "Unable to load comments at this time.";
            commentsList.appendChild(err);
        }
    }

    if (commentInput && commentCharCount) {
        commentInput.addEventListener("input", () => {
            commentCharCount.textContent = `${commentInput.value.length} / 2000 characters`;
        });
    }

    if (commentForm && commentInput) {
        commentForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            const content = commentInput.value.trim();

            commentFeedback.textContent = "";
            commentFeedback.classList.remove("error", "success");

            if (!content) {
                commentFeedback.classList.add("error");
                commentFeedback.textContent = "Write a comment before submitting.";
                return;
            }

            commentSubmitBtn.disabled = true;
            commentSubmitBtn.textContent = "SENDING...";

            try {
                const token = getToken();
                const response = await fetch(`/api/posts/${postId}/comments`, {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        Authorization: `Bearer ${token}`,
                    },
                    body: JSON.stringify({ content }),
                });

                const data = await response.json().catch(() => ({}));

                if (response.ok) {
                    const emptyMsg = commentsList.querySelector(".comments-empty");
                    if (emptyMsg) emptyMsg.remove();

                    const newCard = createCommentElement(data, isAdmin, postId, updateCountAndEmptyState);
                    commentsList.prepend(newCard);
                    updateCountAndEmptyState();

                    commentInput.value = "";
                    if (commentCharCount) commentCharCount.textContent = "0 / 2000 characters";
                    commentFeedback.classList.add("success");
                    commentFeedback.textContent = "Comment posted!";
                } else {
                    commentFeedback.classList.add("error");
                    commentFeedback.textContent = data.detail || "Could not submit your comment.";
                }
            } catch (error) {
                commentFeedback.classList.add("error");
                commentFeedback.textContent = "Server connection error. Please try again.";
            } finally {
                commentSubmitBtn.disabled = false;
                commentSubmitBtn.textContent = "SEND →";
            }
        });
    }

    await loadComments();
});
