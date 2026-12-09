"use strict";
window.gdo ??= {};
window.gdo.video = {
    gdo_init() {
        const link = document.querySelector('[data-video-stream-status]');
        if (!link) return;
        const viewers = link.querySelector('[data-video-stream-viewers]');
        window.gdo.heartbeat?.subscribe('gls', window.gdo.config?.webHeartbeatMs ?? 15000, (stream) => {
            if (!stream) return;
            link.classList.toggle('video-stream-live', stream.status === 'on');
            if (viewers) viewers.textContent = Number.isInteger(stream.viewers) ? String(stream.viewers) : '?';
        });
    },
};
