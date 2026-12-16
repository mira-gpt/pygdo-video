// Receive only. Keep HLS playing until the first remote video frame arrives.
window.setupLiveRTC = function (video, startHls, stopHls) {
    const button = document.getElementById('live-rtc');
    const hls = document.getElementById('live-hls');
    const status = document.getElementById('rtc-status');
    if (!button || !window.RTCPeerConnection) return;
    let active;
    hls.onclick = () => active ? active() : startHls();
    button.disabled = false;
    button.onclick = async () => {
        if (active) return;
        const peer = new RTCPeerConnection({iceServers: []});
        const abort = new AbortController();
        const stream = new MediaStream();
        let switched = false;
        const timer = setTimeout(() => close(true), 9000);
        function close(failed = false, leaving = false) {
            if (active !== close) return;
            active = null;
            clearTimeout(timer);
            abort.abort();
            peer.close();
            button.setAttribute('aria-pressed', 'false');
            status.textContent = failed ? ' WebRTC unavailable. Using HLS.' : '';
            if (switched) video.srcObject = null;
            if (!leaving) startHls();
        }
        active = close;
        status.textContent = ' Connecting…';
        peer.onconnectionstatechange = () => {
            if (['failed', 'disconnected'].includes(peer.connectionState)) close(true);
        };
        peer.ontrack = ({track}) => {
            stream.addTrack(track);
            track.onended = () => close(true);
            if (track.kind !== 'video') return;
            track.onunmute = () => {
                if (active !== close || switched) return;
                switched = true;
                stopHls();
                video.srcObject = stream;
                video.addEventListener('loadeddata', () => {
                    clearTimeout(timer);
                    button.setAttribute('aria-pressed', 'true');
                    status.textContent = '';
                }, {once: true, signal: abort.signal});
                video.play().catch(() => {});
            };
        };
        try {
            for (const kind of ['video', 'audio']) peer.addTransceiver(kind, {direction: 'recvonly'});
            await peer.setLocalDescription(await peer.createOffer());
            const response = await fetch(button.dataset.url, {
                method: 'POST', signal: abort.signal, mode: 'same-origin',
                headers: {'X-GDO-Stream-Player': '1'},
                body: new URLSearchParams({offer: peer.localDescription.sdp})
            });
            if (!response.ok) throw new Error('Relay unavailable');
            await peer.setRemoteDescription({type: 'answer', sdp: await response.text()});
        } catch {
            close(true);
        }
    };
    window.addEventListener('pagehide', () => active?.(false, true));
};
