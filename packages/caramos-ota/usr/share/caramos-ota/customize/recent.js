// CaramOS looks: the launcher's "Mở gần đây" row (launcher.js). It is never empty (owner, 15/12): the apps opened most
// come first, and four everyday apps fill the places they leave, so a new account sees Tệp, App Center, the web
// browser and Cài đặt. An app that is not on the computer is left out, and no app shows twice. Nothing here touches
// Cinnamon, so node can run it in the tests.

const FILES = 'nemo.desktop';
const APP_CENTER = 'caramos-app-center.desktop';
const BROWSER = 'firefox.desktop';               // when no browser is the default for http
const SETTINGS = 'cinnamon-settings.desktop';

// The four everyday apps, in their order: the browser is the one that opens web links (browser: its desktop id).
function everyday(browser) {
    return [FILES, APP_CENTER, browser || BROWSER, SETTINGS];
}

// The row: used (the apps opened most, most first), then fill (the everyday apps), at most count; idOf(app) gives an
// app's id, or null for one to leave out (missing, hidden).
function recentRow(used, fill, count, idOf) {
    const out = [], seen = new Set();
    for (const app of [...(used || []), ...(fill || [])]) {
        if (out.length >= count) break;
        const id = app ? idOf(app) : null;
        if (!id || seen.has(id)) continue;
        seen.add(id);
        out.push(app);
    }
    return out;
}

// "Đã ghim", edited by a right click on an app (Bỏ ghim, Ghim lên đầu menu): ~/.config/caramos/menu-pins, an app's id
// on each line, read by caramos-launcher on Xfce too (ln_pins_read). None: the look's own list (engine.LAUNCHER_PINS).
function parsePins(text) {
    return [...new Set(String(text).split('\n').map(line => line.trim()).filter(id => /^[\w.@+-]+\.desktop$/.test(id)))];
}

// The list with the app put at its end, or taken out when it is there.
function togglePin(ids, id) {
    return ids.includes(id) ? ids.filter(other => other !== id) : [...ids, id];
}

module.exports = {everyday, recentRow, parsePins, togglePin, FILES, APP_CENTER, BROWSER, SETTINGS};
