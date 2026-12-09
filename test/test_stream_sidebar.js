const assert = require('node:assert/strict');
const test = require('node:test');

test('GLS subscribes to the heartbeat and renders the live indicator and viewer count', () => {
    const viewers = {textContent: '?'};
    const link = {
        querySelector: () => viewers,
        classList: {toggle: (_, live) => { link.live = live; }},
    };
    let update;
    global.window = {gdo: {config: {webHeartbeatMs: 12000}, heartbeat: {subscribe(topic, interval, callback) {
        assert.equal(topic, 'gls');
        assert.equal(interval, 12000);
        update = callback;
    }}}};
    global.document = {querySelector: () => link};
    require('../js/pygdo-video.js');
    window.gdo.video.gdo_init();
    update({status: 'on', viewers: 4});
    assert.equal(viewers.textContent, '4');
    assert.equal(link.live, true);
    update({status: 'off', viewers: 0});
    assert.equal(viewers.textContent, '0');
    assert.equal(link.live, false);
    update({status: 'on', viewers: null});
    assert.equal(viewers.textContent, '?');
    assert.equal(link.live, true);
});
