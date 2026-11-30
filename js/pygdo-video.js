"use strict";
window.gdo.video = {
    gdo_init: function() {
    },
};

document.addEventListener('click', (event) => {
    const button = event.target.closest('[data-video-open-chat]');
    if (!button || button.hidden || typeof window.gdo.ws?.init !== 'function') return;
    const section = button.closest('[data-video-stream-chat]');
    const template = section.querySelector('template');
    section.appendChild(template.content.cloneNode(true));
    button.hidden = true;
    window.gdo.ws.init();
    section.querySelector('#ws_cmdline').focus();
});

// One request refreshes the live indicator and the anonymous viewer count.
// Keep this independent of viewer authentication and do not start the stream.
function updateVideoStreamLink() {
    const link = document.querySelector('[data-video-stream-status]');
    if (!link) return;
    const viewers = link.querySelector('[data-video-stream-viewers]');
    const update = () => fetch(link.dataset.videoStreamStatus, {cache: 'no-store'})
        .then(response => {
            link.classList.toggle('video-stream-live', response.ok);
            const count = response.headers.get('X-Stream-Viewers');
            if (viewers && count !== null) viewers.textContent = count;
        })
        .catch(() => link.classList.remove('video-stream-live'));
    update();
    setInterval(update, 15000);
}
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', updateVideoStreamLink, {once: true});
} else {
    updateVideoStreamLink();
}
