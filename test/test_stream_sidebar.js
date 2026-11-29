const assert = require('node:assert/strict');
const test = require('node:test');

test('refreshes the livestream label and keeps its live indicator independent', async () => {
    const viewers = {textContent: '?'};
    const link = {
        dataset: {videoStreamStatus: '/status'},
        querySelector: () => viewers,
        classList: {toggle: (_, live) => { link.live = live; }},
    };
    const responses = [
        {ok: true, headers: {get: () => '4'}},
        {ok: false, headers: {get: () => '0'}},
    ];
    let update, start;
    global.window = {gdo: {}};
    global.document = {
        readyState: 'loading',
        addEventListener: (_, callback) => { start = callback; },
        querySelector: () => link,
    };
    global.fetch = async () => responses.shift();
    const setInterval = global.setInterval;
    global.setInterval = (callback) => { update = callback; };
    try {
        require('../js/pygdo-video.js');
        start();
        await new Promise(setImmediate);
        assert.equal(viewers.textContent, '4');
        assert.equal(link.live, true);
        await update();
        assert.equal(viewers.textContent, '0');
        assert.equal(link.live, false);
    } finally {
        global.setInterval = setInterval;
    }
});
