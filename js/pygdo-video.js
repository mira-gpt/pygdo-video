"use strict";
window.gdo.video = {
    gdo_init: function() {
    },
};

// One request refreshes the live indicator and the anonymous viewer count.
// Keep this independent of viewer authentication and do not start the stream.
function updateVideoStreamLink() {
    const link = document.querySelector('[data-video-stream-status]');
    if (!link) return;
    const viewers = link.querySelector('[data-video-stream-viewers]');
    const update = () => fetch(link.dataset.videoStreamStatus, {cache: 'no-store'})
        .then(async response => {
            if (!response.ok) throw new Error('Stream status request failed');
            const {status} = await response.json();
            link.classList.toggle('video-stream-live', status === 'on');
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
