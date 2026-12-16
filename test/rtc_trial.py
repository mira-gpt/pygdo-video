"""Run manually with MediaMTX using webrtc-local.yml and Playwright installed."""
import os
from pathlib import Path
import subprocess
import tempfile
import time
import threading
from urllib.parse import parse_qs

from playwright.sync_api import sync_playwright
from gdo.video.DirectStream import stream_output_args
from gdo.video.method.stream_rtc import negotiate


def feed(pipe):
    # Encode the wall clock in black/white stripes; read it back from decoded pixels.
    deadline = time.monotonic()
    try:
        while True:
            stamp = int(time.time() * 1000) & 0xffffff
            row = b''.join(bytes([255 if stamp & (1 << bit) else 0]) * 20 for bit in range(24))
            pipe.write(row * 270)
            pipe.flush()
            deadline += 0.1
            time.sleep(max(0, deadline - time.monotonic()))
    except BrokenPipeError:
        pass


def trial(directory):
    command = ['ffmpeg', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'gray',
               '-s', '480x270', '-r', '10', '-i', 'pipe:0',
               '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000', '-map', '0:v', '-map', '1:a',
               '-map', '1:a', '-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency',
               '-pix_fmt', 'yuv420p', '-g', '10', '-bf', '0', '-t', '20', *stream_output_args(directory, '/', True)]
    encoder = subprocess.Popen(command, stdin=subprocess.PIPE)
    threading.Thread(target=feed, args=(encoder.stdin,), daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv('RTC_CHROMIUM'))
            page = browser.new_page()
            page.route('http://localhost/', lambda r: r.fulfill(content_type='text/html', body=
                       '<video muted autoplay></video><button id="live-rtc" data-url="/offer"></button>'
                       '<button id="live-hls">HLS</button><span id="rtc-status"></span>'))
            def offer(route):
                result = negotiate(directory.name, parse_qs(route.request.post_data)['offer'][0])
                route.fulfill(status=int(result.status[:3]), body=result.body, content_type=result.content_type)
            page.route('http://localhost/offer', offer)
            page.goto('http://localhost/')
            page.add_script_tag(path=str(Path(__file__).parents[1] / 'js/live-rtc.js'))
            page.evaluate("""() => {
                window.v = document.querySelector('video');
                window.fallbacks = 0;
                window.RTCPeerConnection = class extends RTCPeerConnection {
                    constructor(options) { super(options); window.pc = this; }
                };
                setupLiveRTC(v, () => fallbacks++, () => {});
            }""")
            page.wait_for_timeout(1800)
            for name in ['index.m3u8', 'audio.m3u8']:
                assert '#EXTINF' in (directory / name).read_text()
            start = time.monotonic()
            page.click('#live-rtc')
            page.wait_for_function("""async () => v.videoWidth > 0 &&
                [...(await pc.getStats()).values()].some(r => r.type === 'inbound-rtp' &&
                r.kind === 'audio' && r.totalAudioEnergy > 0)""", timeout=10000)
            print('Seconds to first picture and audio:', round(time.monotonic() - start, 3))
            page.evaluate("""() => {
                window.delays = [];
                const canvas = document.createElement('canvas');
                canvas.width = 480;
                const ctx = canvas.getContext('2d', {willReadFrequently:true});
                function sample() {
                    ctx.drawImage(v, 0, 0);
                    const row = ctx.getImageData(0, 60, 480, 1).data;
                    let stamp = 0;
                    for (let i=0; i<24; i++) if (row[(20*i+10)*4]>127) stamp |= 1<<i;
                    delays.push((Date.now() - stamp) & 0xffffff);
                    if (delays.length < 30) v.requestVideoFrameCallback(sample);
                }
                v.requestVideoFrameCallback(sample);
            }""")
            page.wait_for_function('delays.length === 30', timeout=7000)
            delays = sorted(page.evaluate('delays'))
            print('Frame delay in ms (min, median, max):', delays[0], (delays[14]+delays[15])/2, delays[-1])
            page.click('#live-hls')
            assert page.evaluate('fallbacks === 1 && v.srcObject === null')
            page.route('http://localhost/offer', lambda r: r.fulfill(status=503))
            page.click('#live-rtc')
            page.wait_for_function("document.querySelector('#rtc-status').textContent.includes('unavailable')")
            assert page.evaluate('fallbacks === 2 && v.srcObject === null')
            browser.close()
    finally:
        encoder.terminate()
        encoder.wait(timeout=5)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='run-') as tmp:
        trial(Path(tmp))
