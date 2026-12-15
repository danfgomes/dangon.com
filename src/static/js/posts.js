import { getToken } from '/static/js/auth.js';
import { getErrorMessage } from '/static/js/utils.js';
import { showFeedbackModal } from '/static/js/main.js';

const MAX_TITLE_CHARS = 100;
const MAX_CONTENT_CHARS = 4000;
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
const ALLOWED_IMAGE_TYPES = new Set(['image/png', 'image/jpeg', 'image/webp']);

const ALLOWED_TAGS = new Set([
    'A',
    'B',
    'BLOCKQUOTE',
    'BR',
    'CODE',
    'DIV',
    'EM',
    'H2',
    'H3',
    'I',
    'LI',
    'OL',
    'P',
    'PRE',
    'S',
    'STRONG',
    'U',
    'UL',
]);

function formatFileSize(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1).replace('.', ',')} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2).replace('.', ',')} MB`;
}

function normalizeUrl(rawUrl) {
    const trimmed = rawUrl.trim();
    if (!trimmed) return null;

    if (/^(javascript|data|vbscript):/i.test(trimmed)) {
        return null;
    }

    if (/^(https?:\/\/|mailto:|\/)/i.test(trimmed)) {
        return trimmed;
    }

    return `https://${trimmed}`;
}

function sanitizeDomNode(node) {
    if (node.nodeType === Node.TEXT_NODE) {
        return document.createTextNode(node.textContent || '');
    }

    if (node.nodeType !== Node.ELEMENT_NODE) {
        return document.createDocumentFragment();
    }

    const tag = node.tagName.toUpperCase();
    const fragment = document.createDocumentFragment();

    const appendChildrenTo = (target) => {
        for (const child of Array.from(node.childNodes)) {
            target.appendChild(sanitizeDomNode(child));
        }
    };

    if (tag === 'BR') {
        return document.createElement('br');
    }

    if (tag === 'SPAN') {
        const style = node.getAttribute('style') || '';
        const isBold = /font-weight\s*:\s*(bold|[6-9]00)/i.test(style);
        const isItalic = /font-style\s*:\s*italic/i.test(style);
        const isUnderline = /text-decoration[^;]*underline/i.test(style);

        let wrapper = fragment;
        const wrap = (elName) => {
            const el = document.createElement(elName);
            wrapper.appendChild(el);
            wrapper = el;
        };

        if (isBold) wrap('strong');
        if (isItalic) wrap('em');
        if (isUnderline) wrap('u');

        appendChildrenTo(wrapper);
        return fragment;
    }

    if (!ALLOWED_TAGS.has(tag)) {
        appendChildrenTo(fragment);
        return fragment;
    }

    let outputTag = tag.toLowerCase();
    if (outputTag === 'b') outputTag = 'strong';
    if (outputTag === 'i') outputTag = 'em';

    if (outputTag === 'a') {
        const href = normalizeUrl(node.getAttribute('href') || '');
        if (!href) {
            appendChildrenTo(fragment);
            return fragment;
        }
        const link = document.createElement('a');
        link.setAttribute('href', href);
        if (/^https?:\/\//i.test(href)) {
            link.setAttribute('target', '_blank');
            link.setAttribute('rel', 'noopener noreferrer');
        }
        appendChildrenTo(link);
        return link;
    }

    const cleanEl = document.createElement(outputTag);
    appendChildrenTo(cleanEl);
    return cleanEl;
}

function getCleanEditorHtml(editorEl) {
    const container = document.createElement('div');
    for (const child of Array.from(editorEl.childNodes)) {
        container.appendChild(sanitizeDomNode(child));
    }

    const plainText = (container.textContent || '').replace(/\u00A0/g, ' ').trim();
    if (!plainText) {
        return '';
    }

    return container.innerHTML.trim();
}

function getEditorPlainTextLength(editorEl) {
    const text = (editorEl.innerText || editorEl.textContent || '')
        .replace(/\r/g, '')
        .replace(/\n$/, '');
    return text.trim().length === 0 ? 0 : text.length;
}

function findAncestorLink(node, rootEl) {
    let current = node && node.nodeType === Node.TEXT_NODE ? node.parentElement : node;
    while (current && current !== rootEl) {
        if (current.tagName === 'A') return current;
        current = current.parentElement;
    }
    return null;
}

document.addEventListener('DOMContentLoaded', () => {
    const createPostForm = document.getElementById('createPostForm');
    if (!createPostForm) return;

    const titleInput = document.getElementById('postTitle');
    const titleCharCount = document.getElementById('titleCharCount');
    const editorEl = document.getElementById('postContentEditor');
    const hiddenContentInput = document.getElementById('postContentHidden');
    const contentCharCount = document.getElementById('contentCharCount');
    const postFormError = document.getElementById('postFormError');
    const publishBtn = document.getElementById('publishPostBtn');
    const publishBtnLabel = publishBtn?.querySelector('.publish-btn__label');

    // Toolbar & Link Popover
    const toolButtons = Array.from(createPostForm.querySelectorAll('.tool-btn[data-command]'));
    const linkToolBtn = document.getElementById('linkToolBtn');
    const linkPopover = document.getElementById('linkPopover');
    const linkUrlInput = document.getElementById('linkUrlInput');
    const applyLinkBtn = document.getElementById('applyLinkBtn');
    const removeLinkBtn = document.getElementById('removeLinkBtn');
    const cancelLinkBtn = document.getElementById('cancelLinkBtn');

    // Upload / Attachment
    const uploadDropzone = document.getElementById('uploadDropzone');
    const imageInput = document.getElementById('postImage');
    const uploadEmptyState = document.getElementById('uploadEmptyState');
    const uploadPreviewState = document.getElementById('uploadPreviewState');
    const selectImageBtn = document.getElementById('selectImageBtn');
    const changeImageBtn = document.getElementById('changeImageBtn');
    const removeImageBtn = document.getElementById('removeImageBtn');
    const imagePreviewThumb = document.getElementById('imagePreviewThumb');
    const imageFileName = document.getElementById('imageFileName');
    const imageFileSize = document.getElementById('imageFileSize');
    const uploadError = document.getElementById('uploadError');

    let savedRange = null;
    let activeEditingLink = null;
    let selectedImageFile = null;
    let previewObjectUrl = null;

    function showFormError(message) {
        if (!postFormError) return;
        postFormError.textContent = message;
        postFormError.hidden = !message;
    }

    function showUploadError(message) {
        if (!uploadError) return;
        uploadError.textContent = message;
        uploadError.hidden = !message;
    }

    function updateTitleCounter() {
        if (!titleInput || !titleCharCount) return;
        const len = titleInput.value.length;
        titleCharCount.textContent = `${len} / ${MAX_TITLE_CHARS}`;
        titleCharCount.classList.toggle('is-warning', len >= 85 && len < MAX_TITLE_CHARS);
        titleCharCount.classList.toggle('is-over', len >= MAX_TITLE_CHARS);
    }

    function syncEditorState() {
        if (!editorEl) return;
        const len = getEditorPlainTextLength(editorEl);
        editorEl.classList.toggle('is-empty', len === 0);

        if (contentCharCount) {
            contentCharCount.textContent = `${len.toLocaleString('pt-BR')} / ${MAX_CONTENT_CHARS.toLocaleString('pt-BR')}`;
            contentCharCount.classList.toggle('is-warning', len >= 3500 && len <= MAX_CONTENT_CHARS);
            contentCharCount.classList.toggle('is-over', len > MAX_CONTENT_CHARS);
        }

        if (hiddenContentInput) {
            hiddenContentInput.value = getCleanEditorHtml(editorEl);
        }

        if (len > 0 && len <= MAX_CONTENT_CHARS) {
            showFormError('');
        }
    }

    function isSelectionInsideEditor() {
        const selection = window.getSelection();
        if (!selection || selection.rangeCount === 0 || !editorEl) return false;
        const range = selection.getRangeAt(0);
        return editorEl.contains(range.commonAncestorContainer);
    }

    function updateToolbarStates() {
        if (!editorEl) return;
        const inside = isSelectionInsideEditor();
        const selection = window.getSelection();
        const currentLink = inside && selection?.anchorNode
            ? findAncestorLink(selection.anchorNode, editorEl)
            : null;

        for (const btn of toolButtons) {
            const cmd = btn.dataset.command;
            let active = false;

            if (inside) {
                if (cmd === 'link') {
                    active = Boolean(currentLink) || (linkPopover && !linkPopover.hidden);
                } else if (cmd !== 'removeFormat') {
                    try {
                        active = document.queryCommandState(cmd);
                    } catch {
                        active = false;
                    }
                }
            }

            btn.classList.toggle('is-active', active);
            btn.setAttribute('aria-pressed', active ? 'true' : 'false');
        }
    }

    function runEditorCommand(command) {
        if (!editorEl) return;
        editorEl.focus();
        try {
            document.execCommand('styleWithCSS', false, false);
        } catch {
            // Ignora em navegadores que não suportam styleWithCSS
        }

        if (command === 'removeFormat') {
            document.execCommand('removeFormat', false, null);
            document.execCommand('unlink', false, null);
        } else {
            document.execCommand(command, false, null);
        }

        syncEditorState();
        updateToolbarStates();
    }

    function openLinkPopover() {
        if (!editorEl || !linkPopover || !linkUrlInput) return;

        if (!isSelectionInsideEditor()) {
            editorEl.focus();
        }

        const selection = window.getSelection();
        if (selection && selection.rangeCount > 0) {
            savedRange = selection.getRangeAt(0).cloneRange();
            activeEditingLink = findAncestorLink(savedRange.commonAncestorContainer, editorEl);
        } else {
            savedRange = null;
            activeEditingLink = null;
        }

        linkUrlInput.value = activeEditingLink ? activeEditingLink.getAttribute('href') || '' : '';
        if (removeLinkBtn) {
            removeLinkBtn.hidden = !activeEditingLink;
        }

        linkPopover.hidden = false;
        if (linkToolBtn) {
            linkToolBtn.classList.add('is-active');
            linkToolBtn.setAttribute('aria-pressed', 'true');
        }
        linkUrlInput.focus();
        linkUrlInput.select();
    }

    function closeLinkPopover(restoreFocus = true) {
        if (!linkPopover) return;
        linkPopover.hidden = true;
        if (linkUrlInput) linkUrlInput.value = '';
        if (removeLinkBtn) removeLinkBtn.hidden = true;

        if (restoreFocus && editorEl) {
            editorEl.focus();
            if (savedRange) {
                const selection = window.getSelection();
                if (selection) {
                    selection.removeAllRanges();
                    selection.addRange(savedRange);
                }
            }
        }
        savedRange = null;
        activeEditingLink = null;
        updateToolbarStates();
    }

    function applyLinkFromPopover() {
        if (!editorEl || !linkUrlInput) return;
        const normalized = normalizeUrl(linkUrlInput.value);
        if (!normalized) {
            showFormError('Informe uma URL válida (ex.: https://exemplo.com).');
            linkUrlInput.focus();
            return;
        }

        showFormError('');
        editorEl.focus();

        const selection = window.getSelection();
        if (savedRange && selection) {
            selection.removeAllRanges();
            selection.addRange(savedRange);
        }

        if (activeEditingLink && editorEl.contains(activeEditingLink)) {
            activeEditingLink.setAttribute('href', normalized);
            if (/^https?:\/\//i.test(normalized)) {
                activeEditingLink.setAttribute('target', '_blank');
                activeEditingLink.setAttribute('rel', 'noopener noreferrer');
            } else {
                activeEditingLink.removeAttribute('target');
                activeEditingLink.removeAttribute('rel');
            }
        } else if (selection && selection.rangeCount > 0 && !selection.isCollapsed) {
            document.execCommand('createLink', false, normalized);
            const anchor = findAncestorLink(selection.anchorNode, editorEl);
            if (anchor && /^https?:\/\//i.test(normalized)) {
                anchor.setAttribute('target', '_blank');
                anchor.setAttribute('rel', 'noopener noreferrer');
            }
        } else {
            const linkEl = document.createElement('a');
            linkEl.setAttribute('href', normalized);
            if (/^https?:\/\//i.test(normalized)) {
                linkEl.setAttribute('target', '_blank');
                linkEl.setAttribute('rel', 'noopener noreferrer');
            }
            linkEl.textContent = normalized;

            const range = selection && selection.rangeCount > 0 ? selection.getRangeAt(0) : null;
            if (range && editorEl.contains(range.commonAncestorContainer)) {
                range.deleteContents();
                range.insertNode(linkEl);
                range.setStartAfter(linkEl);
                range.collapse(true);
                selection.removeAllRanges();
                selection.addRange(range);
            } else {
                editorEl.appendChild(linkEl);
            }
        }

        savedRange = null;
        activeEditingLink = null;
        closeLinkPopover(false);
        editorEl.focus();
        syncEditorState();
        updateToolbarStates();
    }

    function removeActiveLink() {
        if (!editorEl) return;
        if (activeEditingLink && editorEl.contains(activeEditingLink)) {
            const textNode = document.createTextNode(activeEditingLink.textContent || '');
            activeEditingLink.replaceWith(textNode);
        } else {
            editorEl.focus();
            if (savedRange) {
                const selection = window.getSelection();
                if (selection) {
                    selection.removeAllRanges();
                    selection.addRange(savedRange);
                }
            }
            document.execCommand('unlink', false, null);
        }

        savedRange = null;
        activeEditingLink = null;
        closeLinkPopover(false);
        editorEl.focus();
        syncEditorState();
        updateToolbarStates();
    }

    // --- Anexo de imagem ---
    function clearSelectedImage() {
        selectedImageFile = null;
        if (imageInput) imageInput.value = '';
        if (previewObjectUrl) {
            URL.revokeObjectURL(previewObjectUrl);
            previewObjectUrl = null;
        }
        if (imagePreviewThumb) imagePreviewThumb.removeAttribute('src');
        if (imageFileName) imageFileName.textContent = '';
        if (imageFileSize) imageFileSize.textContent = '';
        if (uploadPreviewState) uploadPreviewState.hidden = true;
        if (uploadEmptyState) uploadEmptyState.hidden = false;
        if (uploadDropzone) uploadDropzone.classList.remove('has-preview', 'is-dragover');
        showUploadError('');
    }

    function handleSelectedImage(file) {
        if (!file) return;

        if (!ALLOWED_IMAGE_TYPES.has(file.type)) {
            showUploadError('Formato não suportado. Envie uma imagem PNG, JPG ou WEBP.');
            return;
        }

        if (file.size > MAX_IMAGE_BYTES) {
            showUploadError('A imagem ultrapassa o limite de 5 MB.');
            return;
        }

        showUploadError('');
        selectedImageFile = file;

        if (previewObjectUrl) {
            URL.revokeObjectURL(previewObjectUrl);
        }
        previewObjectUrl = URL.createObjectURL(file);

        if (imagePreviewThumb) imagePreviewThumb.src = previewObjectUrl;
        if (imageFileName) imageFileName.textContent = file.name;
        if (imageFileSize) imageFileSize.textContent = formatFileSize(file.size);
        if (uploadEmptyState) uploadEmptyState.hidden = true;
        if (uploadPreviewState) uploadPreviewState.hidden = false;
        if (uploadDropzone) uploadDropzone.classList.add('has-preview');
    }

    function resetCreatePostModal() {
        createPostForm.reset();
        if (editorEl) {
            editorEl.innerHTML = '';
        }
        if (hiddenContentInput) {
            hiddenContentInput.value = '';
        }
        closeLinkPopover(false);
        clearSelectedImage();
        showFormError('');
        updateTitleCounter();
        syncEditorState();
        updateToolbarStates();
    }

    // --- Listeners ---
    if (titleInput) {
        titleInput.addEventListener('input', () => {
            updateTitleCounter();
            showFormError('');
        });
    }

    for (const btn of toolButtons) {
        btn.addEventListener('mousedown', (e) => {
            // Mantém o foco e a seleção de texto no editor
            e.preventDefault();
        });

        btn.addEventListener('click', () => {
            const cmd = btn.dataset.command;
            if (cmd === 'link') {
                if (linkPopover && !linkPopover.hidden) {
                    closeLinkPopover(true);
                } else {
                    openLinkPopover();
                }
            } else {
                runEditorCommand(cmd);
            }
        });
    }

    if (applyLinkBtn) {
        applyLinkBtn.addEventListener('click', applyLinkFromPopover);
    }

    if (removeLinkBtn) {
        removeLinkBtn.addEventListener('click', removeActiveLink);
    }

    if (cancelLinkBtn) {
        cancelLinkBtn.addEventListener('click', () => closeLinkPopover(true));
    }

    if (linkUrlInput) {
        linkUrlInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                applyLinkFromPopover();
            } else if (e.key === 'Escape') {
                e.preventDefault();
                closeLinkPopover(true);
            }
        });
    }

    if (editorEl) {
        editorEl.addEventListener('input', () => {
            syncEditorState();
            updateToolbarStates();
        });

        editorEl.addEventListener('keyup', updateToolbarStates);
        editorEl.addEventListener('mouseup', updateToolbarStates);

        editorEl.addEventListener('keydown', (e) => {
            if (!(e.ctrlKey || e.metaKey)) return;
            const key = e.key.toLowerCase();
            if (key === 'b') {
                e.preventDefault();
                runEditorCommand('bold');
            } else if (key === 'i') {
                e.preventDefault();
                runEditorCommand('italic');
            } else if (key === 'u') {
                e.preventDefault();
                runEditorCommand('underline');
            } else if (key === 'k') {
                e.preventDefault();
                openLinkPopover();
            }
        });

        editorEl.addEventListener('paste', (e) => {
            e.preventDefault();
            const text = (e.clipboardData || window.clipboardData)?.getData('text/plain') || '';
            if (!text) return;
            document.execCommand('insertText', false, text);
            syncEditorState();
        });
    }

    document.addEventListener('selectionchange', () => {
        if (isSelectionInsideEditor()) {
            updateToolbarStates();
        }
    });

    // Listeners de anexo de imagem
    if (selectImageBtn && imageInput) {
        selectImageBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            imageInput.click();
        });
    }

    if (changeImageBtn && imageInput) {
        changeImageBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            imageInput.click();
        });
    }

    if (removeImageBtn) {
        removeImageBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            clearSelectedImage();
        });
    }

    if (uploadDropzone && imageInput) {
        uploadDropzone.addEventListener('click', () => {
            if (!selectedImageFile) {
                imageInput.click();
            }
        });

        uploadDropzone.addEventListener('dragover', (e) => {
            e.preventDefault();
            uploadDropzone.classList.add('is-dragover');
        });

        uploadDropzone.addEventListener('dragleave', (e) => {
            if (!uploadDropzone.contains(e.relatedTarget)) {
                uploadDropzone.classList.remove('is-dragover');
            }
        });

        uploadDropzone.addEventListener('drop', (e) => {
            e.preventDefault();
            uploadDropzone.classList.remove('is-dragover');
            const droppedFile = e.dataTransfer?.files?.[0];
            if (droppedFile) {
                handleSelectedImage(droppedFile);
            }
        });
    }

    if (imageInput) {
        imageInput.addEventListener('change', () => {
            const file = imageInput.files?.[0];
            if (file) {
                handleSelectedImage(file);
            }
        });
    }

    // Estado inicial
    updateTitleCounter();
    syncEditorState();

    // Envio do formulário
    createPostForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        showFormError('');

        const title = titleInput ? titleInput.value.trim() : '';
        const selectedCategory = createPostForm.querySelector('input[name="category"]:checked');
        const category = selectedCategory ? selectedCategory.value : '';
        const plainLen = editorEl ? getEditorPlainTextLength(editorEl) : 0;
        const cleanHtml = editorEl ? getCleanEditorHtml(editorEl) : '';

        if (!title) {
            showFormError('Informe um título para a publicação.');
            titleInput?.focus();
            return;
        }

        if (!category) {
            showFormError('Selecione uma categoria para a publicação.');
            return;
        }

        if (plainLen === 0 || !cleanHtml) {
            showFormError('Escreva o conteúdo da publicação antes de publicar.');
            editorEl?.focus();
            return;
        }

        if (plainLen > MAX_CONTENT_CHARS) {
            showFormError(`O conteúdo ultrapassou o limite de ${MAX_CONTENT_CHARS.toLocaleString('pt-BR')} caracteres.`);
            editorEl?.focus();
            return;
        }

        const token = getToken();
        const formData = new FormData();
        formData.append('title', title);
        formData.append('category', category);
        formData.append('content', cleanHtml);

        if (selectedImageFile) {
            formData.append('image', selectedImageFile, selectedImageFile.name);
        }

        if (publishBtn) {
            publishBtn.disabled = true;
            if (publishBtnLabel) publishBtnLabel.textContent = 'Publicando...';
        }

        try {
            const response = await fetch('/api/posts/', {
                method: 'POST',
                headers: { Authorization: `Bearer ${token}` },
                body: formData,
            });

            if (response.ok) {
                resetCreatePostModal();
                showFeedbackModal('successModal', 'successMessage', 'Publicação criada com sucesso!');
                setTimeout(() => {
                    window.location.reload();
                }, 1800);
            } else {
                const errorData = await response.json().catch(() => ({}));
                const mensagem = errorData.detail ? getErrorMessage(errorData) : 'Erro ao publicar.';
                showFeedbackModal('errorModal', 'errorMessage', mensagem);
            }
        } catch (error) {
            console.error('Erro fatal na requisição POST:', error);
            showFeedbackModal('errorModal', 'errorMessage', 'Falha na comunicação com o servidor.');
        } finally {
            if (publishBtn) {
                publishBtn.disabled = false;
                if (publishBtnLabel) publishBtnLabel.textContent = 'Publicar';
            }
        }
    });
});
