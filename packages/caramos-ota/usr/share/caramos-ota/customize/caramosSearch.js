// CaramOS: how the Start Menu (Cinnamenu) finds things, installed by caramos-ota (migration
// 20261203100000_start_menu_search). The first part has no imports, so tests run it in node or gjs.
//
// Matching, the way GNOME Shell, KDE and Whisker do it: every word typed has to match a word of the name (or of the
// English name, the keywords, the description...) from its start; in a name, a word of 3 letters or more may also
// match inside a word, and one of 5 or more with one letter wrong. Vietnamese is matched without its marks, đ as d
// (which GLib, KDE and Whisker do not fold), so "cai dat", "cài đặt" and "CAI DAT" are the same search. The name
// counts most, then the English name (KDE does the same), the keywords, the command and the description; apps
// opened lately come first among equals.
//
// Cinnamenu's own matcher took any run of the typed letters in any order ("nhac" found "Lịch") and averaged the two
// halves of a two-word search ("cai dat" found the emoji "calendar"), and did not fold đ.

const MARKS = /[̀-ͯ᪰-᫿᷀-᷿⃐-⃿︠-︯]/g;
const SPLIT = /[^\p{L}\p{N}]+/u;

// Fields of an item and what a match in each is worth. strict: only whole words or their beginnings; typos: one
// letter wrong is still a match.
const WEIGHTS = {name: 1.0, englishName: 0.95, curated: 0.9, genericName: 0.85, keywords: 0.8, command: 0.7,
                 description: 0.5};
const STRICT = new Set(['curated', 'keywords', 'command', 'description']);
const TYPOS = new Set(['name', 'englishName']);
const TYPO_LENGTH = 5;
const THRESHOLD = 0.4;
const RECENT_BONUS = 0.12;

function fold(text) {
    if (!text) {
        return '';
    }
    return String(text).normalize('NFD').replace(MARKS, '').replace(/[đĐ]/g, 'd').toLowerCase();
}

// The words of a text, folded; a name written in camel case ("LibreOffice", "OBSStudio") also gives its parts.
function words(text) {
    if (!text) {
        return [];
    }
    const raw = String(text);
    const out = fold(raw).split(SPLIT).filter(Boolean);
    const camel = raw.replace(/(\p{Ll})(\p{Lu})/gu, '$1 $2').replace(/(\p{Lu})(\p{Lu}\p{Ll})/gu, '$1 $2');
    if (camel !== raw) {
        for (const part of fold(camel).split(SPLIT)) {
            if (part && !out.includes(part)) {
                out.push(part);
            }
        }
    }
    return out;
}

// Whether a and b differ by at most one letter: one changed, added, dropped, or two neighbours swapped.
function withinOne(a, b) {
    if (a === b) {
        return true;
    }
    if (Math.abs(a.length - b.length) > 1) {
        return false;
    }
    let i = 0;
    while (i < a.length && i < b.length && a[i] === b[i]) {
        i++;
    }
    if (a.length === b.length) {
        if (a.slice(i + 1) === b.slice(i + 1)) {
            return true;
        }
        return a[i] === b[i + 1] && a[i + 1] === b[i] && a.slice(i + 2) === b.slice(i + 2);
    }
    const [longer, shorter] = a.length > b.length ? [a, b] : [b, a];
    return longer.slice(i + 1) === shorter.slice(i);
}

// How well one typed word matches the best word of a field: 1 the whole word, up to 0.95 its beginning, 0.5 inside
// it (not when strict), 0.45 with one letter wrong (only when typos, for words of 5 letters or more).
function wordScore(typed, fieldWords, strict, typos = !strict) {
    let best = 0;
    for (const word of fieldWords) {
        let score = 0;
        if (word === typed) {
            score = 1;
        } else if (word.startsWith(typed)) {
            score = 0.75 + 0.2 * typed.length / word.length;
        } else if (!strict && typed.length >= 3 && word.includes(typed)) {
            score = 0.5;
        } else if (typos && typed.length >= TYPO_LENGTH &&
                   (withinOne(typed, word.slice(0, typed.length)) || withinOne(typed, word))) {
            score = 0.45;
        }
        if (score > best) {
            best = score;
            if (best === 1) {
                break;
            }
        }
    }
    return best;
}

// A field matches when every typed word does. Typing the words of a name without spaces ("caidat") counts too, and
// a name of one word typed in two ("any desk" for AnyDesk, "team viewer"): the words typed run together, a little
// less than typed as the name is.
function fieldScore(typedWords, fieldWords, strict = false, typos = !strict) {
    if (typedWords.length > 1) {
        return Math.max(wordsScore(typedWords, fieldWords, strict, typos),
                        wordsScore([typedWords.join('')], fieldWords, strict, typos) * 0.95);
    }
    return wordsScore(typedWords, fieldWords, strict, typos);
}

function wordsScore(typedWords, fieldWords, strict, typos) {
    if (typedWords.length === 0 || fieldWords.length === 0) {
        return 0;
    }
    let total = 0;
    for (const typed of typedWords) {
        const score = wordScore(typed, fieldWords, strict, typos);
        if (score === 0) {
            total = 0;
            break;
        }
        total += score;
    }
    if (total === 0) {
        if (typedWords.length !== 1 || typedWords[0].length < 4) {
            return 0;
        }
        const joined = typedWords[0];
        for (let start = 0; start < fieldWords.length - 1; start++) {
            if (fieldWords.slice(start).join('').startsWith(joined)) {
                return start === 0 ? 0.85 : 0.7;
            }
        }
        return 0;
    }
    let score = total / typedWords.length;
    if (fieldWords[0].startsWith(typedWords[0])) {
        score += 0.1; // what was typed is how the name starts
    }
    return score;
}

// fields: {name, englishName, genericName, keywords, command, description}, each a list of folded words.
function itemScore(typedWords, fields) {
    let best = 0;
    for (const key of Object.keys(WEIGHTS)) {
        const fieldWords = fields[key];
        if (!fieldWords || fieldWords.length === 0) {
            continue;
        }
        const score = fieldScore(typedWords, fieldWords, STRICT.has(key), TYPOS.has(key)) * WEIGHTS[key];
        if (score > best) {
            best = score;
        }
    }
    return best;
}

// The fields of an app, from its texts; lists of words, folded.
function makeFields(texts) {
    const fields = {};
    for (const key of Object.keys(WEIGHTS)) {
        const value = texts[key];
        fields[key] = Array.isArray(value) ? value.flatMap(words) : words(value);
    }
    return fields;
}

// With Vietnamese typing on, a word that is not Vietnamese loses the letters Telex takes for marks: "term" comes as
// "tẻm", "word" as "ửod" or "wỏd". Which key made which mark is known, where it was typed is not: after its letter,
// anywhere up to the end of the word. So each place is tried (the Xfce menu does the same, ln-model.c).
const TELEX_KEYS = {'\u0301': 's', '\u0300': 'f', '\u0309': 'r', '\u0303': 'x', '\u0323': 'j', '\u0306': 'w',
                    '\u031b': 'w', 'đ': 'd'};
const TELEX_MARKS = 3;    // a word with more marks is no foreign word
const TELEX_LENGTH = 16;  // letters
const TELEX_WORTH = 0.9;  // what is found this way comes after what is found as it was typed

// What a typed word may have been before Telex changed it, without the word itself.
function telexSpellings(word) {
    let base = '';
    let horn = false;
    const keys = [];
    for (const c of word.toLowerCase().normalize('NFD')) {
        if (c >= '\u0300' && c <= '\u036f' || c === 'đ') {
            if (c === '\u031b' && horn) {
                continue; // "ươ" takes one w
            }
            horn = horn || c === '\u031b';
            base += c === 'đ' ? 'd' : '';
            const key = c === '\u0302' ? base.slice(-1) : TELEX_KEYS[c];
            if (!key) {
                return [];
            }
            keys.push({key, at: base.length});
        } else {
            base += c;
        }
    }
    if (keys.length === 0 || keys.length > TELEX_MARKS || base.length > TELEX_LENGTH) {
        return [];
    }
    let found = [[base, 0]];  // the word, and how many keys are back in it
    keys.forEach(({key, at}, i) => {
        const next = i + 1 < keys.length ? keys[i + 1].at : Infinity;
        found = found.flatMap(([text, moved]) => {
            const out = [];
            for (let place = at + moved; place <= text.length; place++) {
                out.push([text.slice(0, place) + key + text.slice(place), place <= next + moved ? moved + 1 : moved]);
            }
            return out;
        });
    });
    const spellings = new Set(found.map(([text]) => text));
    if (horn) {
        for (const text of [...spellings]) {
            spellings.add(text.replace('uw', 'w')); // a w by itself is typed as "ư": "word" begins with it
        }
    }
    return [...spellings];
}

// The ways to read what was typed: [the words, what a match of them is worth], as typed first. Of what Telex may have
// changed only a word that begins one of the texts searched counts, so that nothing else is found.
function readings(query, texts) {
    const typed = words(query);
    const raw = String(query || '').normalize('NFC').split(SPLIT).filter(Boolean);
    let all = [[]];
    let known = null;
    for (const word of raw) {
        const spellings = telexSpellings(word);
        const ways = [fold(word)];
        if (spellings.length > 0) {
            known = known || [...new Set(texts())];
            ways.push(...spellings.filter(text => known.some(other => other.startsWith(text))).slice(0, 3));
        }
        all = all.flatMap(before => ways.map(way => [...before, way])).slice(0, 16);
    }
    return [[typed, 1], ...all.slice(1).map(reading => [reading, TELEX_WORTH])];
}

function bestReading(ways, score) {
    return Math.max(...ways.map(([typedWords, worth]) => score(typedWords) * worth));
}

// How a name stands to what was typed: 2 it is exactly that, 1 it begins with it, 0 neither. Spaces do not count.
function nameMatch(query, name) {
    const typed = fold(query).split(SPLIT).join('');
    const whole = (Array.isArray(name) ? name.join(' ') : fold(name)).split(SPLIT).join('');
    return typed === '' || !whole.startsWith(typed) ? 0 : whole === typed ? 2 : 1;
}

// Whether the best of the settings goes above the apps, where they are a group of their own (the Windows Start): Enter
// opens the first line, and that is the one whose name fits best. apps, settings: [{name}], the best first.
function settingsFirst(query, apps, settings) {
    const best = list => Math.max(0, ...list.map(item => nameMatch(query, item.name)));
    return best(settings) > best(apps);
}

// items: [{item, fields, name}]; recent: ids of the apps opened lately, the newest first. The best first.
function rank(query, entries, recent = []) {
    const typedWords = words(query);
    if (typedWords.length === 0) {
        return [];
    }
    const ways = readings(query, () => entries.flatMap(entry => Object.values(entry.fields).flat()));
    const results = [];
    for (const entry of entries) {
        let score = bestReading(ways, typed => itemScore(typed, entry.fields));
        if (score < THRESHOLD) {
            continue;
        }
        const position = entry.id ? recent.indexOf(entry.id) : -1;
        if (position >= 0) {
            score += RECENT_BONUS * (1 - position / Math.max(recent.length, 1));
        }
        // Above everything else the name typed, then the names that begin so, in the language shown or in English.
        score += Math.max(nameMatch(query, entry.name), nameMatch(query, entry.fields.englishName || ''));
        results.push({entry, score});
    }
    results.sort((a, b) => b.score - a.score || a.entry.name.length - b.entry.name.length ||
                           a.entry.name.localeCompare(b.entry.name));
    return results;
}

// Cinnamenu's searchStr(q, str, noFuzzySearch, noSubStringSearch) for files, places, bookmarks and emoji: on its
// scale, where 1.2 is a word matched from its start and 0.45 the least it shows.
function textScore(query, text, noTypos = false, noInside = false) {
    const score = fieldScore(words(query), words(text), noInside, !noTypos && !noInside);
    return score === 0 ? 0 : Math.min(1.21, score * 1.2);
}

// ---- apps to get from the App Center ----------------------------------------------------------------------------
//
// What is typed may be an app the App Center offers but this computer does not have yet ("zalo", "chrome"), or a
// Windows program people know ("word", "photoshop"): the community's list of alternatives on
// apps.vietnamlinuxfamily.net, the one the App Center uses for Windows installers, names the apps that do its job.

const SUGGEST_THRESHOLD = 0.75;
// The App Center's VIETNAMESE_INPUT (windows_files.py).
const VIETNAMESE_INPUT = new Set(['unikey', 'evkey', 'openkey', 'vietkey', 'gotiengviet']);
const MAX_SUGGESTIONS = 3;

// catalog: the App Center's catalog.json; alternatives: its alternatives.json; installed(app) says whether a catalog
// app is on this computer. Returns [{app, flatpak, instead}]: app is the catalog's app or null (an app from Flathub
// only, then flatpak is its id and name its name), instead the Windows program it stands in for.
function suggest(query, catalog, alternatives, installed, lang = 'vi') {
    const typedWords = words(query);
    if (typedWords.length === 0 || typedWords.join('').length < 3) {
        return [];
    }
    const apps = catalog && Array.isArray(catalog.apps) ? catalog.apps : [];
    const byFlatpak = new Map();
    const byName = new Map();
    for (const app of apps) {
        if (app.install && typeof app.install.flatpak === 'string') {
            byFlatpak.set(app.install.flatpak, app);
        }
        byName.set(fold(app.name), app);
        if (app.name_en) {
            byName.set(fold(app.name_en), app);
        }
    }
    // An alternative is the catalog's app when the catalog installs it, from Flathub or its own way (Chrome, WPS).
    const catalogApp = choice => byFlatpak.get(choice.flatpak_id) || byName.get(fold(choice.name)) || null;
    const software = alternatives && Array.isArray(alternatives.software) ? alternatives.software : [];
    const ways = readings(query, () => [...apps.flatMap(app => [app.name, app.name_en]),
                                        ...software.flatMap(program => [program.name, ...(program.keys || [])])].flatMap(words));
    const results = [];
    const seen = new Set();
    // What only a word before Telex changed it finds is never a strong suggestion: the apps of the menu were found the
    // same way, worth less ("tẻm" gives the terminal 0.81 and WezTerm 1.05), and a strong one would push them out.
    const asTyped = ways.slice(0, 1);
    const add = (score, result, typed) => {
        const key = result.app ? result.app.id : result.flatpak;
        if (!seen.has(key)) {
            seen.add(key);
            results.push({score: typed ? score : Math.min(score, STRONG_SUGGESTION - 0.01), ...result});
        }
    };
    for (const app of apps) {
        if (!app.id || (app.install && app.install.preinstalled)) {
            continue;
        }
        const summary = app.summary || {};
        const appScore = typed => Math.max(
            fieldScore(typed, words(app.name)),
            fieldScore(typed, words(app.name_en)) * 0.95,
            fieldScore(typed, words(summary[lang] || ''), true) * 0.6,
            fieldScore(typed, words(summary.en || ''), true) * 0.55);
        const score = bestReading(ways, appScore);
        if (score >= SUGGEST_THRESHOLD && !installed(app)) {
            // The app asked for by its name comes before the ones that stand in for a program of the same name.
            add(score + 0.15, {app, flatpak: null, name: app.name, instead: null},
                bestReading(asTyped, appScore) >= SUGGEST_THRESHOLD);
        }
    }
    for (const program of software) {
        const programScore = typed => Math.max(
            fieldScore(typed, words(program.name)),
            ...(program.keys || []).map(key => fieldScore(typed, words(key)) * 0.95));
        const score = bestReading(ways, programScore);
        const typed = bestReading(asTyped, programScore) >= SUGGEST_THRESHOLD;
        if (score < SUGGEST_THRESHOLD || VIETNAMESE_INPUT.has(program.slug)) {
            continue; // UniKey and the like: CaramOS types Vietnamese already (Lotus)
        }
        // The same program for Linux first, then the catalog's apps (they install the CaramOS way), then the others.
        const choices = (program.alternatives || []).filter(choice => choice && choice.flatpak_id).map(choice => ({
            choice, app: catalogApp(choice)}))
            .sort((a, b) => (b.choice.is_same - a.choice.is_same) || (!!b.app - !!a.app) ||
                            ((b.choice.score || 0) - (a.choice.score || 0)));
        for (const {choice, app} of choices) {
            if (app ? app.install && app.install.preinstalled || installed(app) :
                      installed({install: {flatpak: choice.flatpak_id}, name: choice.name})) {
                continue;
            }
            add(score - 0.01 * results.length, {app, flatpak: app ? null : choice.flatpak_id,
                                                name: app ? app.name : choice.name,
                                                instead: choice.is_same ? null : program.name}, typed);
        }
    }
    results.sort((a, b) => b.score - a.score);
    return results.slice(0, MAX_SUGGESTIONS);
}

// Words people type for an app whose name says something else, many of them from Windows ("task manager", "control
// panel", "unikey"). Matched like keywords, a little above the app's own ones.
const EXTRA_KEYWORDS = {
    'nemo.desktop': 'thư mục, quản lý tệp, file explorer, this pc, my computer, ổ đĩa',
    'system-config-printer.desktop': 'máy in, in ấn, printer',
    'simple-scan.desktop': 'máy quét, scan, scanner, quét tài liệu',
    'org.fcitx.Fcitx5.Addon.Lotus.Settings.desktop': 'gõ tiếng việt, bộ gõ, unikey, evkey, telex, vni',
    'fcitx5-configtool.desktop': 'bộ gõ, cấu hình bộ gõ',
    'cinnamon-network-panel.desktop': 'wifi, internet, mạng không dây, lan',
    'cinnamon-settings-sound.desktop': 'loa, âm lượng, micro, tai nghe, volume',
    'cinnamon-display-panel.desktop': 'màn hình, độ phân giải, máy chiếu, projector, resolution',
    'cinnamon-settings-display.desktop': 'màn hình, độ phân giải, máy chiếu, projector, resolution',  // Cinnamon 6.8
    'org.gnome.Screenshot.desktop': 'chụp màn hình, screenshot, print screen, snipping tool',
    'org.flameshot.Flameshot.desktop': 'chụp màn hình, screenshot, print screen, snipping tool',
    'cinnamon-screenshot.desktop': 'chụp màn hình, screenshot, print screen, snipping tool',
    'org.gnome.Terminal.desktop': 'cmd, command prompt, dòng lệnh, powershell',
    'org.x.velocitty.desktop': 'cmd, command prompt, dòng lệnh, powershell',
    'org.x.superlight.desktop': 'task manager, quản lý tác vụ, tiến trình, ctrl alt del',
    'org.gnome.SystemMonitor.desktop': 'task manager, quản lý tác vụ, tiến trình, ctrl alt del',
    'org.gnome.Calculator.desktop': 'calculator, tính toán',
    'org.x.editor.desktop': 'notepad, soạn thảo, ghi chép',
    'xreader.desktop': 'pdf, đọc pdf, adobe reader',
    'cinnamon-settings-backgrounds.desktop': 'hình nền, wallpaper, ảnh nền',
    'caramos-update-center.desktop': 'cập nhật, update, windows update, nâng cấp',
    'caramos-help.desktop': 'trợ giúp, hỗ trợ, help, báo lỗi, liên hệ',
    'caramos-app-center.desktop': 'cài ứng dụng, cài phần mềm, cửa hàng, store, microsoft store',
    'cinnamon-settings-users.desktop': 'tài khoản, đổi mật khẩu, mật khẩu, user',
    'mintsysadm-settings-user.desktop': 'tài khoản, đổi mật khẩu, mật khẩu, user',  // Linux Mint 27
    'cinnamon-settings-power.desktop': 'pin, battery, sạc, tiết kiệm điện',
    'cinnamon-settings-accessibility.desktop': 'trợ năng, phóng to, đọc màn hình, khuyết tật, accessibility',
    'blueman-manager.desktop': 'bluetooth, tai nghe không dây, loa không dây',
    'org.gnome.DiskUtility.desktop': 'usb, ổ cứng, định dạng, format',
    'cinnamon-settings.desktop': 'control panel, bảng điều khiển, settings',
};

// ---- inside Cinnamon (gjs) ----------------------------------------------------------------------------------------

const APP_CENTER = '/usr/share/caramos-app-center';
const DATA_SECONDS = 600;
const TEXTS = {
    vi: {section: 'Cài thêm từ App Center', instead: name => `Dùng thay ${name}, cài từ App Center`,
         install: 'Chưa có trên máy. Bấm để cài từ App Center', insteadOne: name => `Thay cho ${name}. Bấm để cài từ App Center`},
    en: {section: 'Get it from the App Center', instead: name => `Instead of ${name}, from the App Center`,
         install: 'Not installed. Click to install it from the App Center',
         insteadOne: name => `Instead of ${name}. Click to install it from the App Center`},
};
let appCenterData = null;

function language() {
    const GLib = imports.gi.GLib;
    return GLib.get_language_names().some(name => name === 'vi' || name.startsWith('vi_')) ? 'vi' : 'en';
}

function readJson(path) {
    const GLib = imports.gi.GLib;
    try {
        const [ok, bytes] = GLib.file_get_contents(path);
        return ok ? JSON.parse(new TextDecoder().decode(bytes)) : null;
    } catch (e) {
        return null;
    }
}

// The App Center's catalog and the community's alternatives: the copy the App Center keeps fresh in the user's cache
// when there is one, else the one it comes with. Read again every 10 minutes at most.
function appCenterFiles() {
    const GLib = imports.gi.GLib;
    const now = GLib.get_monotonic_time() / 1e6;
    if (appCenterData && now - appCenterData.read < DATA_SECONDS) {
        return appCenterData;
    }
    const catalog = readJson(`${APP_CENTER}/catalog.json`);
    let alternatives = readJson(`${GLib.get_user_cache_dir()}/caramos-app-center/alternatives.json`);
    if (!alternatives || !Array.isArray(alternatives.software)) {
        alternatives = readJson(`${APP_CENTER}/alternatives.json`);
    }
    appCenterData = {catalog, alternatives, read: now};
    return appCenterData;
}

function fileExists(path) {
    const GLib = imports.gi.GLib;
    return GLib.file_test(path, GLib.FileTest.EXISTS);
}

function debInstalled(name) {
    return fileExists(`/var/lib/dpkg/info/${name}.list`) || fileExists(`/var/lib/dpkg/info/${name}:amd64.list`);
}

function desktopFileExists(id) {
    const Gio = imports.gi.Gio;
    try {
        return Gio.DesktopAppInfo.new(id) !== null;
    } catch (e) {
        return false; // the constructor throws when there is no such file
    }
}

// Whether a catalog app (or {install: {flatpak}, name} for an app from Flathub only) is on this computer, the way the
// App Center's detect.py tells, or by an app of the same name in the menu.
function makeInstalled(menuNames) {
    return app => {
        const install = app.install || {};
        const detect = app.detect || {};
        if (install.preinstalled) {
            return true;
        }
        if (typeof install.flatpak === 'string' &&
            (desktopFileExists(`${install.flatpak}.desktop`) || fileExists(`/var/lib/flatpak/app/${install.flatpak}`))) {
            return true;
        }
        if (detect.deb && debInstalled(detect.deb) && (!detect.file || fileExists(detect.file)) &&
            (!detect.not_file || !fileExists(detect.not_file))) {
            return true;
        }
        if (!detect.deb && Array.isArray(install.apt) && install.apt.length > 0 && debInstalled(install.apt[0])) {
            return true;
        }
        const name = fold(app.name);
        return name.length > 0 && menuNames.some(menuName => menuName === name ||
                                                  (` ${menuName} `).includes(` ${name} `));
    };
}

// Cinnamenu's Apps.searchApplications, for the applet: its apps, the best first, each with .score.
function entryFor(app) {
    const cached = app._caramosSearch;
    if (cached && cached.name === (app.name || (app.get_name ? app.get_name() || '' : ''))) {
        return cached;
    }
    let info = null;
    try {
        info = app.get_app_info();
    } catch (e) {
        info = null;
    }
    const raw = key => {
        try {
            return info ? info.get_string(key) || '' : '';
        } catch (e) {
            return '';
        }
    };
    // Cinnamenu's app (name, id, description) or a Cinnamon.App (CaramOS Looks's launchers: get_name(), get_id()).
    const appName = app.name || (app.get_name ? app.get_name() || '' : '');
    const appId = app.id || (app.get_id ? app.get_id() || '' : '');
    const id = appId.replace(/\.desktop$/, '');
    const tail = id.slice(id.lastIndexOf('.') + 1).replace(/^cinnamon-settings-/, '');
    let keywords = [];
    try {
        keywords = (info && info.get_keywords()) || [];
    } catch (e) {
        keywords = [];
    }
    let description = app.description || '';
    if (!description && info && info.get_description) {
        try {
            description = info.get_description() || '';
        } catch (e) {
            description = '';
        }
    }
    const texts = {
        name: appName,
        englishName: raw('Name'),
        genericName: [info ? info.get_generic_name() || '' : '', raw('GenericName'), raw('X-GNOME-FullName')],
        keywords: keywords.concat(raw('Keywords').split(';')),
        curated: EXTRA_KEYWORDS[appId] || '',
        command: [tail, info ? (info.get_executable() || '').split('/').pop() : ''],
        description,
    };
    const entry = {id: appId, name: appName, fields: makeFields(texts), app};
    app._caramosSearch = entry;
    return entry;
}

function searchApps(applet, query) {
    const recent = (applet.settings && applet.settings.recentApps) || [];
    return rank(query, applet.apps.listApplications('all').map(entryFor), recent).map(({entry, score}) => {
        entry.app.score = score;
        return entry.app;
    });
}

// An installed app that matched only inside a word ("word" in "Passwords and Keys") or by a keyword ("zalo", a keyword
// of Chuyển dữ liệu từ Windows) gives way to an app from the App Center that matched by its name or as the Windows
// program typed: Enter opens the first result.
const WEAK_APP = 0.85;
const STRONG_SUGGESTION = 1.0;

// The install link that opens a suggestion in the App Center: a catalog app installed from Flathub by its Flathub id
// (any App Center), one it installs its own way (Zalo, Chrome) by its catalog id (App Center 0.7.0 and later), an
// app from Flathub only by its Flathub id, as from the apps site.
function appCenterLink(item) {
    const app = item.app;
    if (app && app.install && typeof app.install.flatpak === 'string') {
        return `caramos-app://install/${app.install.flatpak}`;
    }
    return `caramos-app://install/${app ? app.id : item.flatpak}`;
}

// The apps to get from the App Center for what is typed, as Cinnamenu search results, and the title of their section.
// apps: the installed apps found, the best first; weak ones are taken out of it when a suggestion is strong.
function appCenterResults(applet, query, apps = null) {
    let found = [];
    try {
        const {catalog, alternatives} = appCenterFiles();
        if (!catalog) {
            return {title: '', results: []};
        }
        const menuNames = applet.apps.listApplications('all').map(app => fold(app.name));
        found = suggest(query, catalog, alternatives, makeInstalled(menuNames), language());
    } catch (e) {
        global.logError('CaramOS Start Menu search: ' + e);
        return {title: '', results: []};
    }
    if (Array.isArray(apps) && found.some(item => item.score >= STRONG_SUGGESTION)) {
        for (let i = apps.length - 1; i >= 0; i--) {
            if ((apps[i].score || 0) < WEAK_APP) {
                apps.splice(i, 1);
            }
        }
    }
    const texts = TEXTS[language()];
    const instead = new Set(found.map(item => item.instead));
    const sameProgram = found.length > 0 && instead.size === 1 && !instead.has(null) ? found[0].instead : null;
    const St = imports.gi.St;
    const Util = imports.misc.util;
    const results = found.map(item => {
        const app = item.app;
        const result = {
            isSearchResult: true,
            deleteAfterUse: true,
            name: item.name,
            description: item.instead ? texts.insteadOne(item.instead) : texts.install,
            activate: () => Util.spawn(['caramos-app-center', appCenterLink(item)]),
        };
        if (app && app.icon && fileExists(`${APP_CENTER}/icons/${app.icon}`)) {
            result.icon_filename = `${APP_CENTER}/icons/${app.icon}`;
        } else {
            result.icon = new St.Icon({icon_name: (app && app.icon_name) || 'system-software-install',
                                       icon_type: St.IconType.FULLCOLOR, icon_size: applet.getAppIconSize()});
        }
        return result;
    });
    return {title: sameProgram ? texts.instead(sameProgram) : texts.section, results};
}

// The apps to get from the App Center for what is typed, for CaramOS Looks's launchers (launcher.js, launchpad.js):
// objects that stand for a Cinnamon.App there (get_name, get_id, create_icon_texture; activate opens the App Center
// on the app), the best first. menuNames: the names of the apps in the menu.
function appCenterApps(query, menuNames) {
    let found = [];
    try {
        const {catalog, alternatives} = appCenterFiles();
        if (!catalog) {
            return [];
        }
        found = suggest(query, catalog, alternatives, makeInstalled(menuNames.map(fold)), language());
    } catch (e) {
        global.logError('CaramOS search: ' + e);
        return [];
    }
    const St = imports.gi.St;
    const Gio = imports.gi.Gio;
    const Util = imports.misc.util;
    return found.map(item => {
        const app = item.app;
        const file = app && app.icon && fileExists(`${APP_CENTER}/icons/${app.icon}`) ? `${APP_CENTER}/icons/${app.icon}`
            : null;
        const link = appCenterLink(item);
        return {
            caramosAppCenter: true,
            score: item.score,
            instead: item.instead,
            get_name: () => item.name,
            get_id: () => link,
            get_app_info: () => null,
            get_nodisplay: () => false,
            create_icon_texture: size => (file
                ? new St.Icon({gicon: Gio.FileIcon.new(Gio.File.new_for_path(file)), icon_size: size})
                : new St.Icon({icon_name: (app && app.icon_name) || 'system-software-install',
                               icon_type: St.IconType.FULLCOLOR, icon_size: size})),
            activate: () => Util.spawn(['caramos-app-center', link]),
        };
    });
}

// The section's title over those apps: "Cài thêm từ App Center", or what they stand in for when all do for one.
function appCenterTitle(apps) {
    const texts = TEXTS[language()];
    const instead = new Set(apps.map(app => app.instead));
    return apps.length > 0 && instead.size === 1 && !instead.has(null) ? texts.instead(apps[0].instead) : texts.section;
}

const exported = {fold, words, withinOne, wordScore, fieldScore, itemScore, makeFields, nameMatch, settingsFirst, rank,
                  textScore, suggest, appCenterLink, searchApps, appCenterResults, makeInstalled, entryFor, appCenterApps,
                  appCenterTitle, WEAK_APP, STRONG_SUGGESTION, THRESHOLD, WEIGHTS, EXTRA_KEYWORDS};

if (typeof module !== 'undefined') {
    module.exports = exported;
}
