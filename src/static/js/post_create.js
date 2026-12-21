import { getCurrentUser, getToken } from '/static/js/auth.js';
import { getErrorMessage } from '/static/js/utils.js';

const DRAFT_STORAGE_KEY = 'dangon_new_article_draft_v1';
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
const ALLOWED_IMAGE_TYPES = new Set(['image/png', 'image/jpeg', 'image/webp']);
const DEFAULT_TAGS = ['Technology', 'Back-end'];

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

function slugify(text) {
    const cleaned = (text || '')
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .toLowerCase()
        .replace(/[^a-z0-9\s-]/g, '')
        .trim()
        .replace(/\s+/g, '-')
        .replace(/-+/g, '-')
        .slice(0, 60);
    return cleaned || 'new-article';
}

function formatFileSize(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function normalizeUrl(rawUrl) {
    const trimmed = (rawUrl || '').trim();
    if (!trimmed) return null;
    if (/^(javascript|data|vbscript):/i.test(trimmed)) return null;
    if (/^(https?:\/\/|mailto:|\/)/i.test(trimmed)) return trimmed;
    return `https://${trimmed}`;
}

function autoResizeTextarea(el) {
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${el.scrollHeight}px`;
}

function extractPreText(preNode) {
    const BLOCK_TAGS = new Set(['DIV', 'P', 'LI']);
    const parts = [];
    let lastTokenType = null;

    function walk(node) {
        if (node.nodeType === Node.TEXT_NODE) {
            const text = (node.textContent || '').replace(/\r\n?/g, '\n');
            if (text.length > 0) {
                parts.push(text);
                lastTokenType = 'text';
            }
            return;
        }
        if (node.nodeType !== Node.ELEMENT_NODE) return;

        const tag = node.tagName.toUpperCase();
        if (tag === 'BR') {
            parts.push('\n');
            lastTokenType = 'br';
            return;
        }

        if (BLOCK_TAGS.has(tag)) {
            if (parts.length > 0 && !parts[parts.length - 1].endsWith('\n')) {
                parts.push('\n');
            }
            const isOnlyBr =
                node.childNodes.length === 1 &&
                node.firstChild.nodeType === Node.ELEMENT_NODE &&
                node.firstChild.tagName.toUpperCase() === 'BR';

            if (!isOnlyBr) {
                for (const child of Array.from(node.childNodes)) {
                    walk(child);
                }
            }
            parts.push('\n');
            lastTokenType = 'block';
            return;
        }

        for (const child of Array.from(node.childNodes)) {
            walk(child);
        }
    }

    walk(preNode);

    let result = parts.join('');
    if ((lastTokenType === 'br' || lastTokenType === 'block') && result.endsWith('\n')) {
        result = result.slice(0, -1);
    }
    return result;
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

    if (tag === 'PRE') {
        const pre = document.createElement('pre');
        const code = document.createElement('code');
        code.textContent = extractPreText(node);
        pre.appendChild(code);
        return pre;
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
    const plain = (container.textContent || '').replace(/\u00A0/g, ' ').trim();
    if (!plain) return '';
    return container.innerHTML.trim();
}

function countWords(text) {
    const cleaned = (text || '').replace(/\u00A0/g, ' ').trim();
    if (!cleaned) return 0;
    return cleaned.split(/\s+/).filter(Boolean).length;
}

function findAncestorTag(node, tagNames, rootEl) {
    const targets = new Set(tagNames.map((t) => t.toUpperCase()));
    let current = node && node.nodeType === Node.TEXT_NODE ? node.parentElement : node;
    while (current && current !== rootEl) {
        if (targets.has(current.tagName.toUpperCase())) return current;
        current = current.parentElement;
    }
    return null;
}

document.addEventListener('DOMContentLoaded', async () => {
    const user = await getCurrentUser();
    if (!user) {
        window.location.href = '/?login=true';
        return;
    }
    const isAdmin = user.role === 'admin' || user.is_admin === true;
    if (!isAdmin) {
        window.location.href = '/posts';
        return;
    }

    // Elements
    const titleInput = document.getElementById('articleTitle');
    const subtitleInput = document.getElementById('articleSubtitle');
    const editorEl = document.getElementById('articleEditor');
    const editorPane = document.getElementById('editorPane');
    const previewPane = document.getElementById('previewPane');
    const previewToggleBtn = document.getElementById('previewToggleBtn');
    const publishBtn = document.getElementById('publishBtn');
    const draftStatusText = document.getElementById('draftStatusText');
    const editorError = document.getElementById('editorError');
    const editorToast = document.getElementById('editorToast');
    const wordCountLabel = document.getElementById('wordCountLabel');
    const readTimeLabel = document.getElementById('readTimeLabel');

    // Toolbar & Link Bar
    const toolButtons = Array.from(document.querySelectorAll('.tool-btn[data-cmd]'));
    const linkToolBtn = document.getElementById('linkToolBtn');
    const linkBar = document.getElementById('linkBar');
    const linkUrlInput = document.getElementById('linkUrlInput');
    const applyLinkBtn = document.getElementById('applyLinkBtn');
    const removeLinkBtn = document.getElementById('removeLinkBtn');
    const cancelLinkBtn = document.getElementById('cancelLinkBtn');

    // Preview Elements
    const previewCategory = document.getElementById('previewCategory');
    const previewReadTime = document.getElementById('previewReadTime');
    const previewTitle = document.getElementById('previewTitle');
    const previewSubtitle = document.getElementById('previewSubtitle');
    const previewCoverWrap = document.getElementById('previewCoverWrap');
    const previewCoverImg = document.getElementById('previewCoverImg');
    const previewBody = document.getElementById('previewBody');

    // Sidebar: Cover Image
    const coverDropzone = document.getElementById('coverDropzone');
    const coverImageInput = document.getElementById('coverImageInput');
    const coverEmptyState = document.getElementById('coverEmptyState');
    const coverPreviewState = document.getElementById('coverPreviewState');
    const coverPreviewImg = document.getElementById('coverPreviewImg');
    const coverFileName = document.getElementById('coverFileName');
    const coverFileSize = document.getElementById('coverFileSize');
    const changeCoverBtn = document.getElementById('changeCoverBtn');
    const removeCoverBtn = document.getElementById('removeCoverBtn');
    const coverError = document.getElementById('coverError');

    // Sidebar: Tags, URL, More options
    const tagInput = document.getElementById('tagInput');
    const addTagBtn = document.getElementById('addTagBtn');
    const tagsList = document.getElementById('tagsList');
    const articleSlug = document.getElementById('articleSlug');
    const moreOptionsToggle = document.getElementById('moreOptionsToggle');
    const moreOptionsPanel = document.getElementById('moreOptionsPanel');
    const readingTimeInput = document.getElementById('readingTimeInput');
    const clearDraftBtn = document.getElementById('clearDraftBtn');

    // State
    let tags = [...DEFAULT_TAGS];
    let selectedCoverFile = null;
    let coverObjectUrl = null;
    let savedRange = null;
    let activeEditingLink = null;
    let isPreviewMode = false;
    let manualReadTime = false;
    let draftSaveTimer = null;
    let toastTimer = null;

    function showToast(message, isError = false) {
        if (!editorToast) return;
        clearTimeout(toastTimer);
        editorToast.textContent = message;
        editorToast.classList.toggle('is-error', isError);
        editorToast.hidden = false;
        toastTimer = setTimeout(() => {
            editorToast.hidden = true;
        }, 3500);
    }

    function showInlineError(message) {
        if (!editorError) return;
        editorError.textContent = message;
        editorError.hidden = !message;
    }

    function showCoverError(message) {
        if (!coverError) return;
        coverError.textContent = message;
        coverError.hidden = !message;
    }

    // --- Draft Persistence ---
    function scheduleDraftSave() {
        if (draftStatusText) draftStatusText.textContent = 'Saving...';
        clearTimeout(draftSaveTimer);
        draftSaveTimer = setTimeout(() => {
            try {
                const payload = {
                    title: titleInput?.value || '',
                    subtitle: subtitleInput?.value || '',
                    content: editorEl ? getCleanEditorHtml(editorEl) : '',
                    tags,
                };
                localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(payload));
                if (draftStatusText) draftStatusText.textContent = 'Draft saved';
            } catch {
                if (draftStatusText) draftStatusText.textContent = 'Draft local';
            }
        }, 450);
    }

    function restoreDraft() {
        try {
            const raw = localStorage.getItem(DRAFT_STORAGE_KEY);
            if (!raw) return;
            const draft = JSON.parse(raw);
            if (typeof draft.title === 'string' && titleInput) {
                titleInput.value = draft.title;
            }
            if (typeof draft.subtitle === 'string' && subtitleInput) {
                subtitleInput.value = draft.subtitle;
            }
            if (typeof draft.content === 'string' && editorEl) {
                editorEl.innerHTML = draft.content;
            }
            if (Array.isArray(draft.tags) && draft.tags.length > 0) {
                tags = draft.tags.filter((t) => typeof t === 'string' && t.trim()).slice(0, 5);
            }
        } catch {
            // Ignora rascunho corrompido
        }
    }

    function clearSavedDraft() {
        localStorage.removeItem(DRAFT_STORAGE_KEY);
        if (titleInput) titleInput.value = '';
        if (subtitleInput) subtitleInput.value = '';
        if (editorEl) editorEl.innerHTML = '';
        tags = [...DEFAULT_TAGS];
        manualReadTime = false;
        clearCoverImage();
        renderTags();
        updateMetaAndStats();
        autoResizeTextarea(titleInput);
        autoResizeTextarea(subtitleInput);
        if (draftStatusText) draftStatusText.textContent = 'Draft cleared';
        showToast('Draft cleared.');
    }

    // --- Stats & Slug ---
    function updateMetaAndStats() {
        const title = titleInput?.value || '';
        const bodyText = editorEl ? (editorEl.innerText || editorEl.textContent || '') : '';
        const words = countWords(bodyText);
        const computedMinutes = Math.max(1, Math.ceil(words / 200));

        if (articleSlug) {
            articleSlug.textContent = slugify(title);
        }

        if (editorEl) {
            const isEmpty = bodyText.replace(/\u00A0/g, ' ').trim().length === 0 && !editorEl.querySelector('pre');
            editorEl.classList.toggle('is-empty', isEmpty);
        }

        if (!manualReadTime && readingTimeInput) {
            readingTimeInput.value = String(computedMinutes);
        }

        const displayMinutes = readingTimeInput
            ? Math.max(1, parseInt(readingTimeInput.value, 10) || computedMinutes)
            : computedMinutes;

        if (wordCountLabel) {
            wordCountLabel.textContent = `${words} ${words === 1 ? 'word' : 'words'}`;
        }
        if (readTimeLabel) {
            readTimeLabel.textContent = `${displayMinutes} min read`;
        }
    }

    // --- Tags ---
    function renderTags() {
        if (!tagsList) return;
        tagsList.innerHTML = '';
        for (const tag of tags) {
            const chip = document.createElement('span');
            chip.className = 'tag-chip';

            const label = document.createElement('span');
            label.textContent = tag;

            const removeBtn = document.createElement('button');
            removeBtn.type = 'button';
            removeBtn.className = 'tag-chip__remove';
            removeBtn.setAttribute('aria-label', `Remove tag ${tag}`);
            removeBtn.innerHTML = '&times;';
            removeBtn.addEventListener('click', () => {
                tags = tags.filter((item) => item !== tag);
                renderTags();
                scheduleDraftSave();
            });

            chip.appendChild(label);
            chip.appendChild(removeBtn);
            tagsList.appendChild(chip);
        }
    }

    function addTagFromInput() {
        if (!tagInput) return;
        const value = tagInput.value.trim();
        if (!value) return;

        if (tags.length >= 5) {
            showToast('You can add up to 5 tags.', true);
            return;
        }

        const alreadyExists = tags.some((t) => t.toLowerCase() === value.toLowerCase());
        if (!alreadyExists) {
            tags.push(value);
            renderTags();
            scheduleDraftSave();
        }
        tagInput.value = '';
        tagInput.focus();
    }

    // --- Cover Image ---
    function clearCoverImage() {
        selectedCoverFile = null;
        if (coverImageInput) coverImageInput.value = '';
        if (coverObjectUrl) {
            URL.revokeObjectURL(coverObjectUrl);
            coverObjectUrl = null;
        }
        if (coverPreviewImg) coverPreviewImg.removeAttribute('src');
        if (coverFileName) coverFileName.textContent = '';
        if (coverFileSize) coverFileSize.textContent = '';
        if (coverPreviewState) coverPreviewState.hidden = true;
        if (coverEmptyState) coverEmptyState.hidden = false;
        if (coverDropzone) coverDropzone.classList.remove('has-preview', 'is-dragover');
        showCoverError('');
    }

    function handleCoverFile(file) {
        if (!file) return;
        if (!ALLOWED_IMAGE_TYPES.has(file.type)) {
            showCoverError('Invalid format. Use PNG, JPG, or WEBP.');
            return;
        }
        if (file.size > MAX_IMAGE_BYTES) {
            showCoverError('The image exceeds the 5 MB limit.');
            return;
        }

        showCoverError('');
        selectedCoverFile = file;

        if (coverObjectUrl) URL.revokeObjectURL(coverObjectUrl);
        coverObjectUrl = URL.createObjectURL(file);

        if (coverPreviewImg) coverPreviewImg.src = coverObjectUrl;
        if (coverFileName) coverFileName.textContent = file.name;
        if (coverFileSize) coverFileSize.textContent = formatFileSize(file.size);
        if (coverEmptyState) coverEmptyState.hidden = true;
        if (coverPreviewState) coverPreviewState.hidden = false;
        if (coverDropzone) coverDropzone.classList.add('has-preview');

        if (isPreviewMode) {
            renderPreview();
        }
    }

    // --- Editor Selection & Formatting ---
    function isSelectionInsideEditor() {
        const selection = window.getSelection();
        if (!selection || selection.rangeCount === 0 || !editorEl) return false;
        return editorEl.contains(selection.getRangeAt(0).commonAncestorContainer);
    }

    function updateToolbarStates() {
        if (!editorEl) return;
        const inside = isSelectionInsideEditor();
        const selection = window.getSelection();
        const anchorNode = inside ? selection?.anchorNode : null;

        const activeHeading = anchorNode ? findAncestorTag(anchorNode, ['H2', 'H3'], editorEl) : null;
        const activeQuote = anchorNode ? findAncestorTag(anchorNode, ['BLOCKQUOTE'], editorEl) : null;
        const activeCode = anchorNode ? findAncestorTag(anchorNode, ['PRE'], editorEl) : null;
        const activeLink = anchorNode ? findAncestorTag(anchorNode, ['A'], editorEl) : null;

        for (const btn of toolButtons) {
            const cmd = btn.dataset.cmd;
            let active = false;

            if (inside) {
                if (cmd === 'bold' || cmd === 'italic' || cmd === 'underline') {
                    try {
                        active = document.queryCommandState(cmd);
                    } catch {
                        active = false;
                    }
                } else if (cmd === 'h2') {
                    active = activeHeading?.tagName === 'H2';
                } else if (cmd === 'h3') {
                    active = activeHeading?.tagName === 'H3';
                } else if (cmd === 'blockquote') {
                    active = Boolean(activeQuote);
                } else if (cmd === 'codeblock') {
                    active = Boolean(activeCode);
                } else if (cmd === 'link') {
                    active = Boolean(activeLink) || (linkBar && !linkBar.hidden);
                }
            }

            btn.classList.toggle('is-active', active);
            btn.setAttribute('aria-pressed', active ? 'true' : 'false');
        }
    }

    function placeCaretInside(element, atEnd = true) {
        const selection = window.getSelection();
        if (!selection) return;
        const range = document.createRange();
        range.selectNodeContents(element);
        range.collapse(!atEnd);
        selection.removeAllRanges();
        selection.addRange(range);
    }

    function toggleBlockTag(tagName) {
        if (!editorEl) return;
        editorEl.focus();
        const selection = window.getSelection();
        const anchorNode = selection?.anchorNode;
        const current = anchorNode ? findAncestorTag(anchorNode, [tagName], editorEl) : null;

        if (current) {
            document.execCommand('formatBlock', false, 'P');
        } else {
            document.execCommand('formatBlock', false, tagName);
        }
        updateMetaAndStats();
        updateToolbarStates();
        scheduleDraftSave();
    }

    function insertPlainText(text) {
        const inserted = document.execCommand('insertText', false, text);
        if (!inserted) {
            const selection = window.getSelection();
            if (!selection || selection.rangeCount === 0) return;
            const range = selection.getRangeAt(0);
            range.deleteContents();
            const textNode = document.createTextNode(text);
            range.insertNode(textNode);
            range.setStartAfter(textNode);
            range.collapse(true);
            selection.removeAllRanges();
            selection.addRange(range);
            editorEl?.dispatchEvent(new Event('input', { bubbles: true }));
        }
    }

    function toggleCodeBlock() {
        if (!editorEl) return;
        editorEl.focus();
        const selection = window.getSelection();
        const range = selection && selection.rangeCount > 0 ? selection.getRangeAt(0) : null;
        const existingPre = range ? findAncestorTag(range.commonAncestorContainer, ['PRE'], editorEl) : null;

        if (existingPre) {
            // Sai do bloco de código criando um parágrafo limpo abaixo
            const p = document.createElement('p');
            p.appendChild(document.createElement('br'));
            existingPre.insertAdjacentElement('afterend', p);
            placeCaretInside(p, false);
        } else {
            const selectedText = selection ? selection.toString().replace(/\r\n?/g, '\n') : '';
            const pre = document.createElement('pre');
            const code = document.createElement('code');
            if (selectedText) {
                code.textContent = selectedText;
            } else {
                code.appendChild(document.createElement('br'));
            }
            pre.appendChild(code);

            if (range && editorEl.contains(range.commonAncestorContainer)) {
                range.deleteContents();
                let topBlock = range.commonAncestorContainer;
                if (topBlock.nodeType === Node.TEXT_NODE) {
                    topBlock = topBlock.parentElement;
                }
                while (topBlock && topBlock.parentElement && topBlock.parentElement !== editorEl) {
                    topBlock = topBlock.parentElement;
                }
                const isBlockChild =
                    topBlock &&
                    topBlock !== editorEl &&
                    topBlock.parentElement === editorEl &&
                    ['P', 'DIV', 'H2', 'H3', 'BLOCKQUOTE'].includes(topBlock.tagName.toUpperCase());

                if (isBlockChild) {
                    const blockText = (topBlock.textContent || '').replace(/\u00A0/g, ' ').trim();
                    if (!blockText) {
                        topBlock.replaceWith(pre);
                    } else {
                        topBlock.insertAdjacentElement('afterend', pre);
                    }
                } else {
                    range.insertNode(pre);
                }
            } else {
                editorEl.appendChild(pre);
            }

            // Garante um parágrafo depois do <pre> para facilitar continuar escrevendo
            if (!pre.nextElementSibling) {
                const afterP = document.createElement('p');
                afterP.appendChild(document.createElement('br'));
                pre.insertAdjacentElement('afterend', afterP);
            }

            placeCaretInside(code, Boolean(selectedText));
        }

        updateMetaAndStats();
        updateToolbarStates();
        scheduleDraftSave();
    }

    function runInlineFormat(command) {
        if (!editorEl) return;
        editorEl.focus();
        try {
            document.execCommand('styleWithCSS', false, false);
        } catch {
            // Ignora em navegadores sem suporte
        }
        document.execCommand(command, false, null);
        updateMetaAndStats();
        updateToolbarStates();
        scheduleDraftSave();
    }

    // --- Link Bar ---
    function openLinkBar() {
        if (!editorEl || !linkBar || !linkUrlInput) return;
        if (!isSelectionInsideEditor()) editorEl.focus();

        const selection = window.getSelection();
        if (selection && selection.rangeCount > 0) {
            savedRange = selection.getRangeAt(0).cloneRange();
            activeEditingLink = findAncestorTag(savedRange.commonAncestorContainer, ['A'], editorEl);
        } else {
            savedRange = null;
            activeEditingLink = null;
        }

        linkUrlInput.value = activeEditingLink ? activeEditingLink.getAttribute('href') || '' : '';
        if (removeLinkBtn) removeLinkBtn.hidden = !activeEditingLink;

        linkBar.hidden = false;
        if (linkToolBtn) {
            linkToolBtn.classList.add('is-active');
            linkToolBtn.setAttribute('aria-pressed', 'true');
        }
        linkUrlInput.focus();
        linkUrlInput.select();
    }

    function closeLinkBar(restoreFocus = true) {
        if (!linkBar) return;
        linkBar.hidden = true;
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

    function applyLink() {
        if (!editorEl || !linkUrlInput) return;
        const normalized = normalizeUrl(linkUrlInput.value);
        if (!normalized) {
            showInlineError('Enter a valid URL (e.g., https://example.com).');
            linkUrlInput.focus();
            return;
        }

        showInlineError('');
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
            }
        } else if (selection && selection.rangeCount > 0 && !selection.isCollapsed) {
            document.execCommand('createLink', false, normalized);
            const anchor = findAncestorTag(selection.anchorNode, ['A'], editorEl);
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
        closeLinkBar(false);
        editorEl.focus();
        updateMetaAndStats();
        updateToolbarStates();
        scheduleDraftSave();
    }

    function removeLink() {
        if (!editorEl) return;
        if (activeEditingLink && editorEl.contains(activeEditingLink)) {
            const text = document.createTextNode(activeEditingLink.textContent || '');
            activeEditingLink.replaceWith(text);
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
        closeLinkBar(false);
        editorEl.focus();
        updateMetaAndStats();
        updateToolbarStates();
        scheduleDraftSave();
    }

    // --- Preview Mode ---
    function renderPreview() {
        const title = (titleInput?.value || '').trim() || 'Untitled article';
        const subtitle = (subtitleInput?.value || '').trim();
        const bodyHtml = editorEl ? getCleanEditorHtml(editorEl) : '';
        const primaryCategory = tags.length > 0 ? tags.join(' · ') : 'General';

        if (previewCategory) previewCategory.textContent = primaryCategory;
        if (previewReadTime) previewReadTime.textContent = readTimeLabel?.textContent || '1 min read';
        if (previewTitle) previewTitle.textContent = title;

        if (previewSubtitle) {
            previewSubtitle.textContent = subtitle;
            previewSubtitle.hidden = !subtitle;
        }

        if (previewCoverWrap && previewCoverImg) {
            if (coverObjectUrl) {
                previewCoverImg.src = coverObjectUrl;
                previewCoverWrap.hidden = false;
            } else {
                previewCoverWrap.hidden = true;
            }
        }

        if (previewBody) {
            previewBody.innerHTML = bodyHtml || '<p><em>Nothing written yet.</em></p>';
        }
    }

    function togglePreviewMode() {
        isPreviewMode = !isPreviewMode;
        if (isPreviewMode) {
            renderPreview();
            if (editorPane) editorPane.hidden = true;
            if (previewPane) previewPane.hidden = false;
            if (previewToggleBtn) {
                previewToggleBtn.textContent = 'Edit';
                previewToggleBtn.classList.add('is-active');
            }
        } else {
            if (previewPane) previewPane.hidden = true;
            if (editorPane) editorPane.hidden = false;
            if (previewToggleBtn) {
                previewToggleBtn.textContent = 'Preview';
                previewToggleBtn.classList.remove('is-active');
            }
        }
    }

    // --- Publish ---
    async function publishArticle() {
        showInlineError('');

        const title = (titleInput?.value || '').trim();
        const subtitle = (subtitleInput?.value || '').trim();
        const editorHtml = editorEl ? getCleanEditorHtml(editorEl) : '';

        if (!title) {
            if (isPreviewMode) togglePreviewMode();
            showInlineError('Enter a title for the post.');
            titleInput?.focus();
            return;
        }

        if (!editorHtml) {
            if (isPreviewMode) togglePreviewMode();
            showInlineError('Write the article content before publishing.');
            editorEl?.focus();
            return;
        }

        let finalHtml = editorHtml;
        if (subtitle) {
            const p = document.createElement('p');
            const em = document.createElement('em');
            em.textContent = subtitle;
            p.appendChild(em);
            finalHtml = `${p.outerHTML}${editorHtml}`;
        }

        const category = (tags.length > 0 ? tags.join(', ') : 'General').slice(0, 50);
        const readingTime = Math.max(1, parseInt(readingTimeInput?.value || '1', 10) || 1);

        const formData = new FormData();
        formData.append('title', title);
        formData.append('category', category);
        formData.append('content', finalHtml);
        formData.append('reading_time_min', String(readingTime));

        if (selectedCoverFile) {
            formData.append('image', selectedCoverFile, selectedCoverFile.name);
        }

        const token = getToken();
        if (publishBtn) {
            publishBtn.disabled = true;
            publishBtn.textContent = 'PUBLISHING...';
        }

        try {
            const response = await fetch('/api/posts/', {
                method: 'POST',
                headers: { Authorization: `Bearer ${token}` },
                body: formData,
            });

            if (response.ok) {
                const created = await response.json().catch(() => null);
                localStorage.removeItem(DRAFT_STORAGE_KEY);
                showToast('Post published successfully!');
                const destination = created && created.id ? `/posts/${created.id}` : '/posts';
                setTimeout(() => {
                    window.location.href = destination;
                }, 900);
            } else {
                const errorData = await response.json().catch(() => ({}));
                const message = errorData.detail ? getErrorMessage(errorData) : 'Error publishing the article.';
                showToast(message, true);
                showInlineError(message);
            }
        } catch (error) {
            console.error('Error publishing:', error);
            showToast('Failed to communicate with the server.', true);
        } finally {
            if (publishBtn) {
                publishBtn.disabled = false;
                publishBtn.textContent = 'PUBLISH';
            }
        }
    }

    // --- Event Listeners ---
    if (titleInput) {
        titleInput.addEventListener('input', () => {
            autoResizeTextarea(titleInput);
            updateMetaAndStats();
            showInlineError('');
            scheduleDraftSave();
        });
        titleInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                subtitleInput?.focus();
            }
        });
    }

    if (subtitleInput) {
        subtitleInput.addEventListener('input', () => {
            autoResizeTextarea(subtitleInput);
            scheduleDraftSave();
        });
        subtitleInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                editorEl?.focus();
            }
        });
    }

    for (const btn of toolButtons) {
        btn.addEventListener('mousedown', (e) => {
            e.preventDefault();
        });

        btn.addEventListener('click', () => {
            const cmd = btn.dataset.cmd;
            if (cmd === 'bold' || cmd === 'italic' || cmd === 'underline') {
                runInlineFormat(cmd);
            } else if (cmd === 'h2') {
                toggleBlockTag('H2');
            } else if (cmd === 'h3') {
                toggleBlockTag('H3');
            } else if (cmd === 'blockquote') {
                toggleBlockTag('BLOCKQUOTE');
            } else if (cmd === 'codeblock') {
                toggleCodeBlock();
            } else if (cmd === 'link') {
                if (linkBar && !linkBar.hidden) {
                    closeLinkBar(true);
                } else {
                    openLinkBar();
                }
            } else if (cmd === 'image') {
                coverImageInput?.click();
            }
        });
    }

    if (applyLinkBtn) applyLinkBtn.addEventListener('click', applyLink);
    if (removeLinkBtn) removeLinkBtn.addEventListener('click', removeLink);
    if (cancelLinkBtn) cancelLinkBtn.addEventListener('click', () => closeLinkBar(true));

    if (linkUrlInput) {
        linkUrlInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                applyLink();
            } else if (e.key === 'Escape') {
                e.preventDefault();
                closeLinkBar(true);
            }
        });
    }

    if (editorEl) {
        editorEl.addEventListener('input', () => {
            updateMetaAndStats();
            updateToolbarStates();
            showInlineError('');
            scheduleDraftSave();
        });

        editorEl.addEventListener('keyup', updateToolbarStates);
        editorEl.addEventListener('mouseup', updateToolbarStates);

        editorEl.addEventListener('keydown', (e) => {
            const selection = window.getSelection();
            const inPre = selection?.anchorNode
                ? findAncestorTag(selection.anchorNode, ['PRE'], editorEl)
                : null;

            if (inPre && e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                insertPlainText('\n');
                return;
            }

            if (inPre && e.key === 'Enter' && e.shiftKey) {
                e.preventDefault();
                toggleCodeBlock();
                return;
            }

            if (inPre && e.key === 'Tab') {
                e.preventDefault();
                insertPlainText('  ');
                return;
            }

            if (!(e.ctrlKey || e.metaKey)) return;
            const key = e.key.toLowerCase();
            if (key === 'b') {
                e.preventDefault();
                runInlineFormat('bold');
            } else if (key === 'i') {
                e.preventDefault();
                runInlineFormat('italic');
            } else if (key === 'u') {
                e.preventDefault();
                runInlineFormat('underline');
            } else if (key === 'k') {
                e.preventDefault();
                openLinkBar();
            } else if (key === 'c' && e.shiftKey) {
                e.preventDefault();
                toggleCodeBlock();
            }
        });

        editorEl.addEventListener('paste', (e) => {
            e.preventDefault();
            const text = (e.clipboardData || window.clipboardData)?.getData('text/plain') || '';
            if (!text) return;
            const normalized = text.replace(/\r\n?/g, '\n');
            insertPlainText(normalized);
            updateMetaAndStats();
            scheduleDraftSave();
        });
    }

    document.addEventListener('selectionchange', () => {
        if (isSelectionInsideEditor()) {
            updateToolbarStates();
        }
    });

    // Cover Image events
    if (coverDropzone && coverImageInput) {
        coverDropzone.addEventListener('click', () => {
            if (!selectedCoverFile) coverImageInput.click();
        });

        coverDropzone.addEventListener('keydown', (e) => {
            if ((e.key === 'Enter' || e.key === ' ') && !selectedCoverFile) {
                e.preventDefault();
                coverImageInput.click();
            }
        });

        coverDropzone.addEventListener('dragover', (e) => {
            e.preventDefault();
            coverDropzone.classList.add('is-dragover');
        });

        coverDropzone.addEventListener('dragleave', (e) => {
            if (!coverDropzone.contains(e.relatedTarget)) {
                coverDropzone.classList.remove('is-dragover');
            }
        });

        coverDropzone.addEventListener('drop', (e) => {
            e.preventDefault();
            coverDropzone.classList.remove('is-dragover');
            const droppedFile = e.dataTransfer?.files?.[0];
            if (droppedFile) handleCoverFile(droppedFile);
        });
    }

    if (coverImageInput) {
        coverImageInput.addEventListener('change', () => {
            const file = coverImageInput.files?.[0];
            if (file) handleCoverFile(file);
        });
    }

    if (changeCoverBtn && coverImageInput) {
        changeCoverBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            coverImageInput.click();
        });
    }

    if (removeCoverBtn) {
        removeCoverBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            clearCoverImage();
            if (isPreviewMode) renderPreview();
        });
    }

    // Tags events
    if (addTagBtn) addTagBtn.addEventListener('click', addTagFromInput);
    if (tagInput) {
        tagInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                addTagFromInput();
            }
        });
    }

    // More options accordion
    if (moreOptionsToggle && moreOptionsPanel) {
        moreOptionsToggle.addEventListener('click', () => {
            const expanded = moreOptionsToggle.getAttribute('aria-expanded') === 'true';
            moreOptionsToggle.setAttribute('aria-expanded', expanded ? 'false' : 'true');
            moreOptionsPanel.hidden = expanded;
        });
    }

    if (readingTimeInput) {
        readingTimeInput.addEventListener('input', () => {
            manualReadTime = true;
            updateMetaAndStats();
        });
    }

    if (clearDraftBtn) {
        clearDraftBtn.addEventListener('click', clearSavedDraft);
    }

    if (previewToggleBtn) {
        previewToggleBtn.addEventListener('click', togglePreviewMode);
    }

    if (publishBtn) {
        publishBtn.addEventListener('click', publishArticle);
    }

    // Initial hydration
    restoreDraft();
    renderTags();
    autoResizeTextarea(titleInput);
    autoResizeTextarea(subtitleInput);
    updateMetaAndStats();
    updateToolbarStates();
});
