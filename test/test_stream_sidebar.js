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
    let update;
    const handlers = {};
    let connects = 0, appends = 0, focuses = 0;
    global.window = {gdo: {ws: {init: () => { connects++; }}}};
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

        const section = {
            querySelector: selector => selector === 'template'
                ? {content: {cloneNode: () => ({})}}
                : {focus: () => { focuses++; }},
            appendChild: () => { appends++; },
        };
        const button = {hidden: false, closest: () => section};
        assert.equal(connects, 0);
        handlers.click({target: {closest: () => button}});
        handlers.click({target: {closest: () => button}});
        assert.equal(connects, 1);
        assert.equal(appends, 1);
        assert.equal(focuses, 1);
    } finally {
        global.setInterval = setInterval;
    }
});
