const assert = require('node:assert/strict');
const test = require('node:test');

test('refreshes the livestream label and keeps its live indicator independent', async () => {
    const viewers = {textContent: '?'};
    const link = {
        dataset: {videoStreamStatus: '/status'},
        querySelector: () => viewers,
        classList: {
            toggle: (_, live) => { link.live = live; },
            remove: () => { link.live = false; },
        },
    };
    const responses = [
        {ok: true, json: async () => ({status: 'on'}), headers: {get: () => '4'}},
        {ok: true, json: async () => ({status: 'off'}), headers: {get: () => '0'}},
        {ok: true, json: async () => ({status: 'on'}), headers: {get: () => '2'}},
        {ok: false, json: async () => ({status: 'on'}), headers: {get: () => '99'}},
    ];
    let update;
    const handlers = {};
    global.window = {gdo: {}};
    global.document = {
        readyState: 'loading',
        addEventListener: (event, callback) => { handlers[event] = callback; },
        querySelector: () => link,
    };
    global.fetch = async () => responses.shift();
    const setInterval = global.setInterval;
    global.setInterval = (callback) => { update = callback; };
    try {
        require('../js/pygdo-video.js');
        handlers.DOMContentLoaded();
        await new Promise(setImmediate);
        assert.equal(viewers.textContent, '4');
        assert.equal(link.live, true);
        await update();
        assert.equal(viewers.textContent, '0');
        assert.equal(link.live, false);
        await update();
        assert.equal(link.live, true);
        await update();
        assert.equal(viewers.textContent, '2');
        assert.equal(link.live, false);

    } finally {
        global.setInterval = setInterval;
    }
});
