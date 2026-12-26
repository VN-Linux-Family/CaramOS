const Applet = imports.ui.applet;
const PopupMenu = imports.ui.popupMenu;
const St = imports.gi.St;
const Clutter = imports.gi.Clutter;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;
let NM = null;
try {
    NM = imports.gi.NM;
} catch (e) {
    global.logError(e);
}
let UPowerGlib = null;
try {
    UPowerGlib = imports.gi.UPowerGlib;
} catch (e) {
    global.logError(e);
}
let Cvc = null;
try {
    Cvc = imports.gi.Cvc;
} catch (e) {
    global.logError(e);
}
const Pango = imports.gi.Pango;
const Interfaces = imports.misc.interfaces;
const Lang = imports.lang;
const Mainloop = imports.mainloop;
const Main = imports.ui.main;
const Util = imports.misc.util;

const REFRESH_SECONDS = 15;
// nmcli and caramos-ddc each fork Cinnamon to start (20-35 ms of its time on a 2016 laptop, measured 17/12): the popup
// opened again within a minute keeps what they said.
const OPEN_REFRESH_AGE_US = 60 * 1000 * 1000;
const WIFI_LIST_LIMIT = 7;
const BT_LIST_LIMIT = 5;
// BlueZ emits bursts of PropertiesChanged while discovering; coalesce list rebuilds.
const BT_LIST_REFRESH_MS = 250;
// The open Wi-Fi list is rebuilt at most this often, and only when what it shows changed: NetworkManager reports
// every access point's strength while it scans, and each rebuild froze the shell and took the row under the pointer.
const WIFI_LIST_REFRESH_MS = 500;
// An inline panel's list scrolls when the screen has less room than this for it, and never gets less than this.
const INLINE_LIST_MIN_ROOM = 160;
// The inline card's padding and spacing round its head and its list.
const INLINE_CARD_CHROME = 40;
const VPN_LIST_LIMIT = 7;
const NIGHT_LIGHT_SCHEMA = 'org.cinnamon.settings-daemon.plugins.color';
const NIGHT_LIGHT_KEY = 'night-light-enabled';
// Light/dark switching mirrors Cinnamon Settings > Themes: a style in styles.d lists a theme set per
// mode, and the mode is written to org.x.apps.portal color-scheme, which xdg-desktop-portal-xapp
// publishes to applications (GTK4/libadwaita, Chrome, Electron).
const CINNAMON_STYLES_DIR = '/usr/share/cinnamon/styles.d';
const CINNAMON_THEME_SCHEMA = 'org.cinnamon.theme';
const PORTAL_SCHEMA = 'org.x.apps.portal';
const APPEARANCE_MODES = ['mixed', 'dark', 'light'];
const APPEARANCE_COLOR_SCHEMES = { mixed: 'default', dark: 'prefer-dark', light: 'prefer-light' };
const APPEARANCE_THEME_KEYS = ['gtk-theme', 'icon-theme', 'cursor-theme'];
const APPEARANCE_SETTLE_MS = 1500;
// The default wallpaper follows the mode: Sage Mist (light default, also reached as default.png) is
// swapped for Indigo Night when the session turns dark, and restored when it turns light again.
const BACKGROUND_SCHEMA = 'org.cinnamon.desktop.background';
const GNOME_BACKGROUND_SCHEMA = 'org.gnome.desktop.background';
const SLIDESHOW_SCHEMA = 'org.cinnamon.desktop.background.slideshow';
const LIGHT_DEFAULT_WALLPAPERS = [
    'file:///usr/share/backgrounds/caramos/default.png',
    'file:///usr/share/backgrounds/caramos/03-sage-mist-2k.jpg',
];
const DARK_DEFAULT_WALLPAPER = 'file:///usr/share/backgrounds/caramos/02-indigo-night-2k.jpg';
const WALLPAPER_MODE_SETTLE_MS = 800;
// Ticket H-1211: some tray icons are pictures their programs drew once, in the colours of the theme at that time
// (Mint's shield and System Information's mark, CopyQ's scissors, Flameshot's flame), and they stayed so until the next
// login. Once a change of the theme or the icon theme has settled, this draws them again (Cinnamon sets the tray's
// colours itself).
const TRAY_REFRESH = '/usr/share/caramos-ota/control-center/caramos-tray-refresh';
// Accent colour of the popup (tiles, sliders, panel icons, primary buttons): the CaramOS orange, a colour the user
// picks, or 'auto', the colour of the theme set in System Settings > Themes. The choice is the accent-color key of
// ACCENT_SCHEMA (shipped with this package). stylesheet.css has a .caramos-cc-accent-<key> block for each colour
// but orange, which is the base style.
const ACCENT_SCHEMA = 'net.vietnamlinuxfamily.caramos.control-center';
// How much scrolling over the panel icon and the volume keys change the volume, in percent (ticket H-1180). Cinnamon's
// media keys change it by 5; with another value the applet takes the two volume keys over (_syncVolumeKeys).
const VOLUME_STEP_KEY = 'volume-step';
const VOLUME_STEPS = [2, 5, 10];
const CINNAMON_VOLUME_STEP = 5;
const MEDIA_KEYS_SCHEMA = 'org.cinnamon.desktop.keybindings.media-keys';
const VOLUME_KEYS = [['volume-up', 'XF86AudioRaiseVolume', 1], ['volume-down', 'XF86AudioLowerVolume', -1]];
// Do not disturb (ticket H-1179): Cinnamon keeps notifications without showing them while this is false.
const NOTIFICATIONS_SCHEMA = 'org.cinnamon.desktop.notifications';
const NOTIFICATIONS_KEY = 'display-notifications';
// CaramOS Looks (caramos-looks, shipped in this package): a look it applied has its own light and dark (theme, icons,
// cursor, wallpaper) and its own taskbar, which CaramOS's theme styles and the island know nothing of. While one is in
// use, dark mode asks its engine for the other half of the pair. Its tile took the place of the Taskbar tile (ticket
// H-1181): Centre or next to Start is a choice of CaramOS Looks' taskbar now, CaramOS's own included.
const LOOK_ENGINE = '/usr/share/caramos-ota/customize/engine.py';
const LOOK_PRESETS = '/usr/share/caramos-ota/customize/presets';
const LOOK_MODULES = '/usr/share/caramos-ota/customize/modules';
// Ticket H-1183: the brightness of external monitors through DDC/CI (caramos-ddc, with ddcutil): a slider for each
// monitor that answers, under the laptop's; none when no monitor does. Finding them can take seconds the first time.
const DDC_HELPER = '/usr/share/caramos-ota/control-center/caramos-ddc';
const DDC_LIST_TIMEOUT_S = 40;
const ACCENT_KEY = 'accent-color';
// 'custom' in ACCENT_KEY: the #rrggbb in ACCENT_CUSTOM_KEY, picked with GTK's colour chooser (ACCENT_PICKER). Its
// stylesheet is written to ~/.cache/caramos-control-center and loaded into the running theme.
const ACCENT_CUSTOM_KEY = 'custom-accent';
const ACCENT_PICKER = '/usr/share/caramos-ota/control-center/caramos-accent-picker';
const ACCENTS = [
    { key: 'orange', color: '#f59f22' },
    { key: 'blue', color: '#3584e4' },
    { key: 'teal', color: '#1a9aa0' },
    { key: 'green', color: '#2e9e57' },
    { key: 'purple', color: '#8c5dd8' },
    { key: 'pink', color: '#d9488b' },
    { key: 'red', color: '#e0353b' },
    { key: 'graphite', color: '#66707c' },
];
// Colour names of the Mint-Y/Mint-L variants in styles.d, and colour words in theme names, to the nearest accent.
const ACCENT_WORDS = [
    ['aqua', 'blue'], ['blue', 'blue'], ['teal', 'teal'], ['green', 'green'], ['purple', 'purple'],
    ['magenta', 'purple'], ['pink', 'pink'], ['red', 'red'], ['grey', 'graphite'], ['gray', 'graphite'],
    ['orange', 'orange'], ['yellow', 'orange'], ['sand', 'orange'], ['brown', 'orange'],
];
const BRIGHTNESS_BUS_NAME = 'org.cinnamon.SettingsDaemon.Power.Screen';
const SESSION_BUS_NAME = 'org.gnome.SessionManager';
const SESSION_OBJECT_PATH = '/org/gnome/SessionManager';
const SESSION_INTERFACE = 'org.cinnamon.SessionManager.EndSessionDialog';
// What GetCapabilities answers is a row of yes and no without names, and its length is the only sign of its version:
// seven up to cinnamon-session 6.6 (Mint 22), eight from 6.8 (Mint 27), with suspend-then-hibernate before suspend.
const SESSION_CAPABILITIES = {
    7: ['canSwitchUser', 'canShutdown', 'canRestart', 'canHybridSleep', 'canSuspend', 'canHibernate', 'canLogout'],
    8: ['canSwitchUser', 'canShutdown', 'canRestart', 'canHybridSleep', 'canSuspendThenHibernate', 'canSuspend',
        'canHibernate', 'canLogout'],
};
const POWER_PROFILES_CANDIDATES = [
    {
        name: 'org.freedesktop.UPower.PowerProfiles',
        path: '/org/freedesktop/UPower/PowerProfiles',
        interfaceName: 'org.freedesktop.UPower.PowerProfiles',
    },
    {
        name: 'net.hadess.PowerProfiles',
        path: '/net/hadess/PowerProfiles',
        interfaceName: 'net.hadess.PowerProfiles',
    },
];
const DBUS_PROPERTIES_INTERFACE = 'org.freedesktop.DBus.Properties';
// Display order of power profiles; the daemon decides which of them exist.
const POWER_PROFILE_ORDER = ['performance', 'balanced', 'power-saver'];
const POWER_PROFILE_ERROR_SECONDS = 4;
const POPUP_EDGE_MARGIN = 0;
const DEBUG_MARKER = GLib.build_filenamev([GLib.get_home_dir(), '.caramos-cc-debug']);
const DEBUG_LIMIT = 240;
let debugLines = 0;

function ccDebug(topic, fields) {
    if (debugLines >= DEBUG_LIMIT || !GLib.file_test(DEBUG_MARKER, GLib.FileTest.EXISTS)) return;
    const values = [];
    try {
        Object.keys(fields || {}).forEach(key => values.push(`${key}=${fields[key]}`));
    } catch (e) { /* debug boundary */ }
    debugLines++;
    global.log(`[caramos-cc-debug:${debugLines}:${topic}] ${values.join(' ')}`);
}

function ccActorDebug(actor) {
    if (!actor) return 'null';
    try {
        return `visible:${actor.visible},reactive:${actor.reactive},focus:${actor.can_focus},class:${actor.style_class || ''}`;
    } catch (e) {
        return 'unavailable';
    }
}

function ccEventDebug(event) {
    const fields = {};
    try { fields.type = event.type(); } catch (e) { /* toolkit version */ }
    try { fields.button = event.get_button ? event.get_button() : ''; } catch (e) { /* toolkit version */ }
    try { fields.source = ccActorDebug(event.get_source()); } catch (e) { /* toolkit version */ }
    return fields;
}

// Cinnamon binds the applet UUID to ~/.local/share/locale, so the catalog uses its own text domain
// installed under /usr/share/locale.
const Gettext = imports.gettext;
const TEXT_DOMAIN = 'caramos-control-center';
Gettext.bindtextdomain(TEXT_DOMAIN, '/usr/share/locale');

function _(text) {
    return Gettext.dgettext(TEXT_DOMAIN, text);
}

function ngettext(singular, plural, count) {
    return Gettext.dngettext(TEXT_DOMAIN, singular, plural, count);
}

// ---------------------------------------------------------------------------
// Mock mode — for testing the Wi‑Fi/Bluetooth UX without real radios (e.g. in
// a VirtualBox VM). Enable by creating the marker file:
//     touch ~/.caramos-cc-mock
// Remove it to go back to real nmcli/bluetoothctl output. No rebuild needed.
// ---------------------------------------------------------------------------
const MOCK_MARKER = GLib.build_filenamev([GLib.get_home_dir(), '.caramos-cc-mock']);

function mockEnabled() {
    return GLib.file_test(MOCK_MARKER, GLib.FileTest.EXISTS);
}

function mockCommandOutput(argv) {
    const key = argv.join(' ');

    // --- Wi‑Fi -------------------------------------------------------------
    if (key === 'nmcli radio wifi') return 'enabled';

    // SSID:SECURITY:SIGNAL:IN-USE — covers: connected(✓), secured-unsaved
    // (password popup), secured-saved (direct connect), open (no lock),
    // strong/weak signal, long name, duplicate SSID (dedup), hidden(empty).
    if (key === 'nmcli -t -f SSID,SECURITY,SIGNAL,IN-USE device wifi list') {
        return [
            'Saigon Technology:WPA2:92:*',
            'Saigon Technology Guest:WPA2:78:',
            'FreeCoffee_OpenWifi::64:',
            'ICT1 Building:WPA2:55:',
            'DANANG SOFTWARE PARK::48:',
            'Neighbor 5G Super Long Network Name Here:WPA2:33:',
            'Saigon Technology:WPA2:20:',
            'WeakSignal_Far:WPA2:12:',
        ].join('\n');
    }

    // Saved profiles → "Saigon Technology" is saved (direct connect),
    // "ICT1 Building" is NOT (triggers password popup).
    if (key === 'nmcli -t -f NAME,TYPE connection show') {
        return [
            'Saigon Technology:802-11-wireless',
            'Wired connection 1:802-3-ethernet',
            'wt0:vpn',
        ].join('\n');
    }
    if (key === 'nmcli -t -f NAME,TYPE connection show --active') {
        return 'Saigon Technology:802-11-wireless';
    }
    if (key === 'nmcli -t --escape yes -f UUID,NAME,TYPE connection show') {
        return [
            '11111111-1111-1111-1111-111111111111:wt0:vpn',
            '22222222-2222-2222-2222-222222222222:CaramOS\\: WireGuard:wireguard',
        ].join('\n');
    }
    if (key === 'nmcli -t --escape yes -f UUID,NAME,TYPE connection show --active') {
        return '22222222-2222-2222-2222-222222222222:CaramOS\\: WireGuard:wireguard';
    }
    if (key.indexOf('nmcli connection up uuid') === 0 || key.indexOf('nmcli connection down uuid') === 0) return '';
    if (key === 'nmcli -t -f ACTIVE,SSID device wifi') return 'yes:Saigon Technology';
    if (key === 'nmcli -t --escape no -f DEVICE,TYPE,STATE,CONNECTION device status') {
        return 'wlan0:wifi:connected:Saigon Technology\\nenp0s3:ethernet:disconnected:';
    }
    if (key === 'nmcli -t -f CONNECTIVITY general') return 'full';
    if (key === 'ip -o route show default') return 'default via 10.0.2.2 dev wlan0';

    // --- Bluetooth ---------------------------------------------------------
    if (key === 'bluetoothctl devices') {
        return [
            'Device AA:BB:CC:11:22:33 Sony WH-1000XM4',
            'Device AA:BB:CC:44:55:66 Logitech MX Master 3',
            'Device AA:BB:CC:77:88:99 Galaxy Buds Pro',
            'Device AA:BB:CC:AA:BB:CC My Really Long Bluetooth Speaker Name',
        ].join('\n');
    }
    if (key === 'bluetoothctl devices Connected') {
        return 'Device AA:BB:CC:11:22:33 Sony WH-1000XM4';
    }
    if (key === 'bluetoothctl show') return 'Powered: yes';

    // --- busctl (blueman power status) -------------------------------------
    if (key.indexOf('GetBluetoothStatus') !== -1) return 'b true';

    return '';
}

function commandExists(binary) {
    return GLib.find_program_in_path(binary) !== null;
}

function networkDeviceStateText(state) {
    const states = {
        0: _('Unknown'),
        10: _('Unmanaged'),
        20: _('Unavailable'),
        30: _('Disconnected'),
        40: _('Preparing'),
        50: _('Configuring'),
        60: _('Authentication required'),
        70: _('Getting network address'),
        80: _('Checking connection'),
        90: _('Finishing'),
        100: _('Connected'),
        110: _('Disconnecting'),
        120: _('Connection failed'),
    };
    if (typeof state === 'number') return states[state] || _('Unknown');
    const normalized = String(state || '').toLowerCase();
    const textStates = {
        connected: _('Connected'),
        disconnected: _('Disconnected'),
        unavailable: _('Unavailable'),
        unmanaged: _('Unmanaged'),
        connecting: _('Connecting'),
        failed: _('Connection failed'),
    };
    return textStates[normalized] || state || _('Unknown');
}

function networkConnectivityText(connectivity) {
    const numeric = {
        0: _('Unknown'),
        1: _('No network'),
        2: _('Local network only'),
        3: _('Network sign-in required'),
        4: _('Internet access'),
    };
    if (typeof connectivity === 'number') return numeric[connectivity] || _('Unknown');
    const normalized = String(connectivity || '').toLowerCase();
    const text = {
        none: _('No network'),
        portal: _('Network sign-in required'),
        limited: _('Limited connectivity'),
        full: _('Internet access'),
        unknown: _('Unknown'),
    };
    return text[normalized] || _('Unknown');
}

function unpackVariant(variant, fallback) {
    try {
        return variant ? variant.deep_unpack() : fallback;
    } catch (e) {
        return fallback;
    }
}

// An answer of another length keeps what has stayed in its place so far (the first three, and log out at the end); no
// kind of sleep is offered then, because the wrong one could be a hibernate the computer cannot come back from.
function sessionCapabilities(values) {
    const state = {
        canSwitchUser: !!values[0],
        canShutdown: !!values[1],
        canRestart: !!values[2],
        canHybridSleep: false,
        canSuspend: false,
        canHibernate: false,
        canLogout: !!values[values.length - 1],
    };
    (SESSION_CAPABILITIES[values.length] || []).forEach((name, index) => {
        if (name in state) state[name] = !!values[index];
    });
    return state;
}

function dbusPathIsValid(path) {
    return typeof path === 'string' && path.length > 1 && path[0] === '/';
}

function nmSsidText(ssid) {
    if (!NM || !ssid) return '';
    try {
        return NM.utils_ssid_to_utf8(ssid.get_data()) || '';
    } catch (e) {
        return '';
    }
}

function nmApSecurity(accessPoint) {
    if (!NM || !accessPoint) return { key: 'unknown', secure: true, enterprise: false };
    const flags = accessPoint.flags || 0;
    const wpa = accessPoint.wpa_flags || 0;
    const rsn = accessPoint.rsn_flags || 0;
    const securityFlags = NM['80211ApSecurityFlags'];
    const apFlags = NM['80211ApFlags'];
    const enterprise = !!((wpa | rsn) & securityFlags.KEY_MGMT_802_1X);
    if (enterprise) return { key: 'enterprise', secure: true, enterprise: true };
    if (rsn !== securityFlags.NONE) return { key: 'wpa2', secure: true, enterprise: false };
    if (wpa !== securityFlags.NONE) return { key: 'wpa', secure: true, enterprise: false };
    if (flags & apFlags.PRIVACY) return { key: 'wep', secure: true, enterprise: false };
    return { key: 'open', secure: false, enterprise: false };
}

// One NM.Client per Cinnamon process. CaramOS Looks reloads this applet on every look change: a client of its own per
// instance left one more client to the garbage collector each time (about 2 MB of NetworkManager's objects that never
// came back), and NetworkManager's signals on the old client's Wi-Fi devices then reached JavaScript while the
// collector was sweeping (Gjs-CRITICAL "call back into JSAPI during the sweeping phase of GC", access-point-removed),
// on a real computer just before Cinnamon hung. The client lives on imports.ui.main, which a reload keeps; the
// version lets a new applet replace a client an older one made. Never disposed: an instance only drops its handlers.
const SHARED_NM_VERSION = 1;

function sharedNMClient(callback) {
    const shared = Main._caramosNM;
    if (shared && shared.version === SHARED_NM_VERSION) {
        if (shared.client) callback(shared.client);
        else if (shared.waiting) shared.waiting.push(callback);
        else callback(null);
        return;
    }
    const entry = { version: SHARED_NM_VERSION, client: null, waiting: [callback] };
    Main._caramosNM = entry;
    NM.Client.new_async(null, (_source, result) => {
        const waiting = entry.waiting;
        entry.waiting = null;
        try {
            entry.client = NM.Client.new_finish(result);
        } catch (e) {
            global.logError(e);
            if (Main._caramosNM === entry) delete Main._caramosNM;  // the next instance tries again
        }
        waiting.forEach(cb => {
            try { cb(entry.client); } catch (e) { global.logError(e); }
        });
    });
}

class NetworkManagerWifiBackend {
    constructor(onChanged) {
        this._onChanged = onChanged;
        this._client = null;
        this._clientSignalIds = [];
        this._deviceSignals = [];
        this._state = { available: false, hardwareEnabled: false, enabled: false, scanning: false, device: null, networks: [] };
        this._disposed = false;
        this._initialize();
    }

    _initialize() {
        if (!NM || !NM.Client) return;
        sharedNMClient(client => {
            if (this._disposed) return;
            if (!client) {
                this._emitUnavailable();
                return;
            }
            try {
                this._client = client;
                [
                    'notify::wireless-enabled',
                    'notify::wireless-hardware-enabled',
                    'notify::state',
                    'notify::active-connections',
                    'device-added',
                    'device-removed',
                    'connection-added',
                    'connection-removed',
                ].forEach(signal => {
                    this._clientSignalIds.push(this._client.connect(signal, () => this.refresh()));
                });
                this.refresh();
            } catch (e) {
                global.logError(e);
                this._emitUnavailable();
            }
        });
    }

    _emitUnavailable() {
        this._state = { available: false, hardwareEnabled: false, enabled: false, scanning: false, device: null, networks: [] };
        this._onChanged(this._state);
    }

    _clearDeviceSignals() {
        this._deviceSignals.forEach(pair => {
            try { pair[0].disconnect(pair[1]); } catch (e) { /* disposed */ }
        });
        this._deviceSignals = [];
    }

    _watchDevice(device) {
        const current = this._deviceSignals.length ? this._deviceSignals[0][0] : null;
        if (current === device) return;
        this._clearDeviceSignals();
        if (!device) return;
        [
            'notify::state',
            'notify::active-access-point',
            'access-point-added',
            'access-point-removed',
        ].forEach(signal => {
            this._deviceSignals.push([device, device.connect(signal, () => this.refresh())]);
        });
    }

    _wifiDevice() {
        if (!this._client) return null;
        const devices = this._client.get_devices() || [];
        return devices.find(device => device.device_type === NM.DeviceType.WIFI) || null;
    }

    _networkKey(ssid, mode, security) {
        return `${ssid}\u0000${mode}\u0000${security}`;
    }

    _buildNetworks(device) {
        if (!device) return [];
        const activeAp = device.active_access_point || null;
        const connections = this._client.get_connections() || [];
        const grouped = {};
        (device.get_access_points() || []).forEach(ap => {
            const ssid = nmSsidText(ap.get_ssid());
            if (!ssid) return;
            const security = nmApSecurity(ap);
            const key = this._networkKey(ssid, ap.mode, security.key);
            if (!grouped[key]) {
                grouped[key] = {
                    key,   // what a row's click finds it again by (_currentWifiNetwork)
                    ssid,
                    mode: ap.mode,
                    security: security.key,
                    secure: security.secure,
                    enterprise: security.enterprise,
                    accessPoints: [],
                    connections: [],
                    active: false,
                };
            }
            const group = grouped[key];
            group.accessPoints.push(ap);
            if (ap === activeAp) group.active = true;
            connections.forEach(connection => {
                if (group.connections.indexOf(connection) === -1 && ap.connection_valid(connection)) {
                    group.connections.push(connection);
                }
            });
        });
        const networks = Object.keys(grouped).map(key => {
            const network = grouped[key];
            network.accessPoints.sort((left, right) => {
                if ((left === activeAp) !== (right === activeAp)) return left === activeAp ? -1 : 1;
                return right.strength - left.strength;
            });
            network.bestAp = network.accessPoints[0];
            network.strength = network.bestAp ? network.bestAp.strength : 0;
            network.saved = network.connections.length > 0;
            return network;
        });
        networks.sort((left, right) => {
            if (left.active !== right.active) return left.active ? -1 : 1;
            if (left.saved !== right.saved) return left.saved ? -1 : 1;
            if (left.strength !== right.strength) return right.strength - left.strength;
            return left.ssid.localeCompare(right.ssid);
        });
        return networks;
    }

    refresh() {
        if (this._disposed || !this._client) return;
        const device = this._wifiDevice();
        this._watchDevice(device);
        this._state = {
            available: device !== null,
            hardwareEnabled: !!this._client.wireless_hardware_enabled,
            enabled: !!this._client.wireless_enabled,
            scanning: false,
            device,
            networks: this._buildNetworks(device),
        };
        this._onChanged(this._state);
    }

    snapshot() {
        return this._state;
    }

    setEnabled(enabled) {
        if (!this._client || !this._state.hardwareEnabled) return false;
        this._client.wireless_enabled = enabled;
        return true;
    }

    requestScan() {
        if (!this._state.device || !this._state.enabled) return false;
        try {
            this._state.scanning = true;
            this._onChanged(this._state);
            this._state.device.request_scan(null);
            return true;
        } catch (e) {
            global.logError(e);
            this._state.scanning = false;
            this._onChanged(this._state);
            return false;
        }
    }

    activate(network) {
        if (!this._client || !this._state.device || !network || !network.bestAp) return false;
        if (network.active) {
            const activeConnection = this._state.device.active_connection;
            if (!activeConnection) return false;
            this._client.deactivate_connection(activeConnection, null);
            return true;
        }
        const onActivated = (client, result) => {
            try {
                client.activate_connection_finish(result);  // this._client is null once the applet is gone
            } catch (e) {
                global.logError(e);
            }
            this.refresh();
        };
        const connection = network.connections[0] || null;
        if (connection) {
            this._client.activate_connection_async(connection, this._state.device, network.bestAp.path, null, onActivated);
            return true;
        }
        if (network.secure) return false;
        const profile = new NM.SimpleConnection();
        const wireless = new NM.SettingWireless();
        wireless.set_property('ssid', network.bestAp.get_ssid());
        profile.add_setting(wireless);
        profile.add_setting(new NM.SettingConnection({
            id: network.ssid,
            autoconnect: true,
            uuid: NM.utils_uuid_generate(),
            type: NM.SETTING_WIRELESS_SETTING_NAME,
        }));
        this._client.add_and_activate_connection_async(
            profile,
            this._state.device,
            network.bestAp.path,
            null,
            (client, result) => {
                try {
                    client.add_and_activate_connection_finish(result);  // this._client is null once the applet is gone
                } catch (e) {
                    global.logError(e);
                }
                this.refresh();
            }
        );
        return true;
    }

    dispose() {
        this._disposed = true;
        this._clearDeviceSignals();
        this._clientSignalIds.forEach(id => {
            try { this._client.disconnect(id); } catch (e) { /* disposed */ }
        });
        this._clientSignalIds = [];
        this._client = null;
    }
}

class BluezBackend {
    constructor(onChanged) {
        this._onChanged = onChanged;
        this._manager = null;
        this._nameWatchId = 0;
        this._generation = 0;
        this._disposed = false;
        this._objectAddedId = 0;
        this._objectRemovedId = 0;
        this._objectSignals = [];
        this._refreshId = 0;
        this._state = { available: false, adapter: null, devices: [] };
        this._nameWatchId = Gio.bus_watch_name(
            Gio.BusType.SYSTEM,
            'org.bluez',
            Gio.BusNameWatcherFlags.NONE,
            () => this._connect(),
            () => this._serviceVanished()
        );
    }

    _connect() {
        if (this._disposed || this._manager) return;
        const generation = this._generation;
        Gio.DBusObjectManagerClient.new_for_bus(
            Gio.BusType.SYSTEM,
            Gio.DBusObjectManagerClientFlags.NONE,
            'org.bluez',
            '/',
            null,
            null,
            (_source, result) => {
                if (this._disposed || generation !== this._generation) return;
                try {
                    this._manager = Gio.DBusObjectManagerClient.new_for_bus_finish(result);
                    this._objectAddedId = this._manager.connect('object-added', () => this._scheduleRefresh());
                    this._objectRemovedId = this._manager.connect('object-removed', () => this._scheduleRefresh());
                    this._scheduleRefresh();
                } catch (e) {
                    global.logError(e);
                    this._serviceVanished();
                }
            }
        );
    }

    _serviceVanished() {
        this._generation++;
        this._clearManager();
        this._state = { available: false, adapter: null, devices: [] };
        if (!this._disposed) this._onChanged(this._state);
    }

    _clearManager() {
        this._objectSignals.forEach(pair => {
            try { pair[0].disconnect(pair[1]); } catch (e) { /* disposed */ }
        });
        this._objectSignals = [];
        if (this._manager && this._objectAddedId) this._manager.disconnect(this._objectAddedId);
        if (this._manager && this._objectRemovedId) this._manager.disconnect(this._objectRemovedId);
        this._manager = null;
        this._objectAddedId = 0;
        this._objectRemovedId = 0;
    }

    _property(proxy, name, fallback) {
        return proxy ? unpackVariant(proxy.get_cached_property(name), fallback) : fallback;
    }

    _watch(proxy) {
        if (!proxy || this._objectSignals.some(pair => pair[0] === proxy)) return;
        this._objectSignals.push([proxy, proxy.connect('g-properties-changed', () => this._scheduleRefresh())]);
    }

    _scheduleRefresh() {
        if (this._disposed || this._refreshId) return;
        this._refreshId = Mainloop.idle_add(() => {
            this._refreshId = 0;
            if (!this._disposed) this.refresh();
            return false;
        });
    }

    refresh() {
        if (!this._manager) return;
        const objects = this._manager.get_objects();
        let adapter = null;
        const devices = [];
        objects.forEach(object => {
            const adapterProxy = object.get_interface('org.bluez.Adapter1');
            if (adapterProxy && !adapter) {
                this._watch(adapterProxy);
                adapter = {
                    path: object.get_object_path(),
                    powered: this._property(adapterProxy, 'Powered', false),
                    discovering: this._property(adapterProxy, 'Discovering', false),
                    discoverable: this._property(adapterProxy, 'Discoverable', false),
                };
            }
            const deviceProxy = object.get_interface('org.bluez.Device1');
            if (!deviceProxy) return;
            this._watch(deviceProxy);
            const batteryProxy = object.get_interface('org.bluez.Battery1');
            if (batteryProxy) this._watch(batteryProxy);
            devices.push({
                path: object.get_object_path(),
                address: this._property(deviceProxy, 'Address', ''),
                name: this._property(deviceProxy, 'Alias', this._property(deviceProxy, 'Name', 'Bluetooth')),
                paired: this._property(deviceProxy, 'Paired', false),
                connected: this._property(deviceProxy, 'Connected', false),
                trusted: this._property(deviceProxy, 'Trusted', false),
                blocked: this._property(deviceProxy, 'Blocked', false),
                servicesResolved: this._property(deviceProxy, 'ServicesResolved', false),
                battery: batteryProxy ? this._property(batteryProxy, 'Percentage', null) : null,
            });
        });
        this._state = { available: adapter !== null, adapter, devices };
        this._onChanged(this._state);
    }

    snapshot() {
        return this._state;
    }

    setPowered(powered) {
        const state = this._state;
        if (!state.adapter) return false;
        try {
            Gio.DBus.system.call(
                'org.bluez',
                state.adapter.path,
                'org.freedesktop.DBus.Properties',
                'Set',
                new GLib.Variant('(ssv)', ['org.bluez.Adapter1', 'Powered', new GLib.Variant('b', powered)]),
                null,
                Gio.DBusCallFlags.NONE,
                2000,
                null,
                (_connection, result) => {
                    try { Gio.DBus.system.call_finish(result); } catch (e) { global.logError(e); }
                    this._scheduleRefresh();
                }
            );
            return true;
        } catch (e) {
            global.logError(e);
            return false;
        }
    }

    callAdapter(method) {
        const state = this._state;
        if (!state.adapter || !dbusPathIsValid(state.adapter.path)) return false;
        try {
            Gio.DBus.system.call(
                'org.bluez',
                state.adapter.path,
                'org.bluez.Adapter1',
                method,
                null,
                null,
                Gio.DBusCallFlags.NONE,
                10000,
                null,
                (_connection, result) => {
                    try {
                        Gio.DBus.system.call_finish(result);
                    } catch (e) {
                        global.logError(e);
                    }
                    this._scheduleRefresh();
                }
            );
            return true;
        } catch (e) {
            global.logError(e);
            return false;
        }
    }

    startDiscovery() {
        return this.callAdapter('StartDiscovery');
    }

    stopDiscovery() {
        return this.callAdapter('StopDiscovery');
    }

    callDevice(device, method) {
        if (!device || !dbusPathIsValid(device.path)) return false;
        try {
            Gio.DBus.system.call(
                'org.bluez',
                device.path,
                'org.bluez.Device1',
                method,
                null,
                null,
                Gio.DBusCallFlags.NONE,
                10000,
                null,
                (_connection, result) => {
                    try {
                        Gio.DBus.system.call_finish(result);
                    } catch (e) {
                        global.logError(e);
                    }
                    this._scheduleRefresh();
                }
            );
            return true;
        } catch (e) {
            global.logError(e);
            return false;
        }
    }

    dispose() {
        this._disposed = true;
        this._generation++;
        if (this._refreshId) {
            Mainloop.source_remove(this._refreshId);
            this._refreshId = 0;
        }
        this._clearManager();
        if (this._nameWatchId) {
            Gio.bus_unwatch_name(this._nameWatchId);
            this._nameWatchId = 0;
        }
    }
}

class PowerBackend {
    constructor(onChanged) {
        this._onChanged = onChanged;
        this._client = null;
        this._signals = [];
        this._deviceSignals = [];
        this._state = { available: false, devices: [], battery: null, onBattery: false };
        this._disposed = false;
        this._connect();
    }

    _connect() {
        if (!UPowerGlib || !UPowerGlib.Client) return;
        try {
            this._client = UPowerGlib.Client.new();
            this._signals.push(this._client.connect('notify::on-battery', () => this.refresh()));
            this._signals.push(this._client.connect('device-added', () => this.refresh()));
            this._signals.push(this._client.connect('device-removed', () => this.refresh()));
            this.refresh();
        } catch (e) {
            global.logError(e);
            this._state = { available: false, devices: [], battery: null, onBattery: false };
            this._onChanged(this._state);
        }
    }

    _watchDevices(devices) {
        const current = new Set(devices);
        this._deviceSignals = this._deviceSignals.filter(pair => {
            if (current.has(pair[0])) return true;
            try { pair[0].disconnect(pair[1]); } catch (e) { /* disposed */ }
            return false;
        });
        devices.forEach(device => {
            if (this._deviceSignals.some(pair => pair[0] === device)) return;
            this._deviceSignals.push([device, device.connect('notify', () => this.refresh())]);
        });
    }

    _deviceSnapshot(device) {
        return {
            path: device.get_object_path(),
            kind: device.kind,
            name: device.model || device.vendor || _('Battery'),
            present: !!device.is_present,
            percentage: Math.max(0, Math.min(100, Number(device.percentage) || 0)),
            state: device.state,
            energyRate: Number(device.energy_rate) || 0,
            timeToEmpty: Number(device.time_to_empty) || 0,
            timeToFull: Number(device.time_to_full) || 0,
            warningLevel: device.warning_level,
            icon: device.icon_name || 'battery-full-symbolic',
        };
    }

    refresh() {
        if (this._disposed || !this._client) return;
        try {
            const allDevices = this._client.get_devices() || [];
            this._watchDevices(allDevices);
            const summaries = allDevices.filter(device => {
                const isBattery = device.kind === UPowerGlib.DeviceKind.BATTERY || device.kind === UPowerGlib.DeviceKind.UPS;
                return isBattery && device.power_supply !== false;
            }).map(device => this._deviceSnapshot(device)).filter(device => device.present);
            const linePower = allDevices.filter(device => device.kind === UPowerGlib.DeviceKind.LINE_POWER).map(device => ({
                path: device.get_object_path(),
                online: !!device.online,
            }));
            const display = this._client.get_display_device();
            const displaySnapshot = display && display.is_present ? this._deviceSnapshot(display) : null;
            const fallbackBattery = summaries.find(device => device.kind === UPowerGlib.DeviceKind.BATTERY)
                || summaries.find(device => device.kind === UPowerGlib.DeviceKind.UPS)
                || null;
            this._state = {
                available: true,
                devices: summaries,
                linePower,
                battery: displaySnapshot || fallbackBattery,
                onBattery: !!this._client.on_battery,
                onAc: linePower.some(device => device.online),
            };
            this._onChanged(this._state);
        } catch (e) {
            global.logError(e);
            this._state = { available: false, devices: [], battery: null, onBattery: false };
            this._onChanged(this._state);
        }
    }

    snapshot() {
        return this._state;
    }

    dispose() {
        this._disposed = true;
        if (this._client) {
            this._signals.forEach(id => {
                try { this._client.disconnect(id); } catch (e) { /* disposed */ }
            });
        }
        this._signals = [];
        this._deviceSignals.forEach(pair => {
            try { pair[0].disconnect(pair[1]); } catch (e) { /* disposed */ }
        });
        this._deviceSignals = [];
        this._client = null;
    }
}

class PowerProfilesBackend {
    constructor(onChanged) {
        this._onChanged = onChanged;
        this._watchIds = [];
        this._present = POWER_PROFILES_CANDIDATES.map(() => false);
        this._candidateIndex = -1;
        this._proxy = null;
        this._proxySignalId = 0;
        this._generation = 0;
        this._disposed = false;
        this._errorTimeoutId = 0;
        this._cancellable = new Gio.Cancellable();
        this._state = {
            available: false,
            loading: true,
            profiles: [],
            activeProfile: '',
            performanceDegraded: '',
            pendingProfile: '',
            error: '',
        };
        POWER_PROFILES_CANDIDATES.forEach((_candidate, index) => this._watchCandidate(index));
    }

    _watchCandidate(index) {
        const candidate = POWER_PROFILES_CANDIDATES[index];
        const watchId = Gio.bus_watch_name(
            Gio.BusType.SYSTEM,
            candidate.name,
            Gio.BusNameWatcherFlags.NONE,
            () => {
                this._present[index] = true;
                this._chooseCandidate();
            },
            () => {
                this._present[index] = false;
                this._chooseCandidate();
            }
        );
        this._watchIds.push(watchId);
    }

    _chooseCandidate() {
        if (this._disposed) return;
        const desired = this._present[0] ? 0 : this._present[1] ? 1 : -1;
        if (desired === this._candidateIndex && this._proxy) return;
        this._clearProxy();
        this._candidateIndex = desired;
        if (desired < 0) {
            this._state = {
                available: false,
                loading: false,
                profiles: [],
                activeProfile: '',
                performanceDegraded: '',
                pendingProfile: '',
                error: '',
            };
            this._notify();
            return;
        }
        this._state = { ...this._state, available: false, loading: true, error: '' };
        this._notify();
        this._connect(desired);
    }

    _connect(index) {
        const candidate = POWER_PROFILES_CANDIDATES[index];
        const generation = this._generation;
        Gio.DBusProxy.new_for_bus(
            Gio.BusType.SYSTEM,
            Gio.DBusProxyFlags.NONE,
            null,
            candidate.name,
            candidate.path,
            candidate.interfaceName,
            this._cancellable,
            (_source, result) => {
                if (this._disposed || generation !== this._generation || index !== this._candidateIndex) return;
                try {
                    this._proxy = Gio.DBusProxy.new_for_bus_finish(result);
                    this._proxySignalId = this._proxy.connect('g-properties-changed', () => this._refresh());
                    this._refresh();
                } catch (e) {
                    if (this._cancellable.is_cancelled()) return;
                    global.logError(e);
                    this._present[index] = false;
                    this._state = { ...this._state, loading: false, error: e.message || String(e) };
                    this._chooseCandidate();
                }
            }
        );
    }

    _clearProxy() {
        this._generation++;
        if (this._proxy && this._proxySignalId) {
            try { this._proxy.disconnect(this._proxySignalId); } catch (e) { /* disposed */ }
        }
        this._proxySignalId = 0;
        this._proxy = null;
    }

    _profileId(entry) {
        if (!entry || typeof entry !== 'object') return '';
        const value = entry.Profile !== undefined ? entry.Profile : entry.profile;
        if (typeof value === 'string') return value;
        return unpackVariant(value, '');
    }

    _refresh() {
        if (this._disposed || !this._proxy) return;
        const rawProfiles = unpackVariant(this._proxy.get_cached_property('Profiles'), []);
        const profiles = Array.isArray(rawProfiles) ? rawProfiles.map(entry => this._profileId(entry)).filter(Boolean) : [];
        const rank = profile => {
            const index = POWER_PROFILE_ORDER.indexOf(profile);
            return index === -1 ? POWER_PROFILE_ORDER.length : index;
        };
        profiles.sort((a, b) => rank(a) - rank(b));
        const activeProfile = unpackVariant(this._proxy.get_cached_property('ActiveProfile'), '');
        const performanceDegraded = unpackVariant(this._proxy.get_cached_property('PerformanceDegraded'), '');
        this._state = {
            ...this._state,
            available: true,
            loading: false,
            profiles,
            activeProfile: typeof activeProfile === 'string' ? activeProfile : '',
            performanceDegraded: typeof performanceDegraded === 'string' ? performanceDegraded : '',
            pendingProfile: this._state.pendingProfile === activeProfile ? '' : this._state.pendingProfile,
            error: '',
        };
        this._notify();
    }

    _notify() {
        if (!this._disposed && this._onChanged) this._onChanged(this.snapshot());
    }

    snapshot() {
        return { ...this._state, profiles: this._state.profiles.slice() };
    }

    setActiveProfile(profile) {
        if (this._disposed || !this._proxy || this._state.pendingProfile || this._state.profiles.indexOf(profile) === -1) return false;
        const candidate = POWER_PROFILES_CANDIDATES[this._candidateIndex];
        const generation = this._generation;
        this._state = { ...this._state, pendingProfile: profile, error: '' };
        this._notify();
        Gio.DBus.system.call(
            candidate.name,
            candidate.path,
            DBUS_PROPERTIES_INTERFACE,
            'Set',
            new GLib.Variant('(ssv)', [candidate.interfaceName, 'ActiveProfile', new GLib.Variant('s', profile)]),
            null,
            Gio.DBusCallFlags.NONE,
            5000,
            this._cancellable,
            (_connection, result) => {
                if (this._disposed || generation !== this._generation) return;
                try {
                    Gio.DBus.system.call_finish(result);
                } catch (e) {
                    if (this._cancellable.is_cancelled()) return;
                    global.logError(e);
                    this._setError(_('Could not change the power mode'));
                }
            }
        );
        return true;
    }

    // The selection list closes before the D-Bus call returns, so the error is shown on the tile for a
    // few seconds and then cleared.
    _setError(message) {
        this._clearErrorTimeout();
        this._state = { ...this._state, pendingProfile: '', error: message };
        this._notify();
        this._errorTimeoutId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, POWER_PROFILE_ERROR_SECONDS, () => {
            this._errorTimeoutId = 0;
            if (!this._disposed) {
                this._state = { ...this._state, error: '' };
                this._notify();
            }
            return GLib.SOURCE_REMOVE;
        });
    }

    _clearErrorTimeout() {
        if (this._errorTimeoutId) {
            GLib.source_remove(this._errorTimeoutId);
            this._errorTimeoutId = 0;
        }
    }

    dispose() {
        this._disposed = true;
        this._clearErrorTimeout();
        this._clearProxy();
        this._cancellable.cancel();
        this._watchIds.forEach(id => Gio.bus_unwatch_name(id));
        this._watchIds = [];
        this._onChanged = null;
    }
}

class SessionBackend {
    constructor(onChanged) {
        this._onChanged = onChanged;
        this._proxy = null;
        this._cancellable = new Gio.Cancellable();
        this._state = {
            available: false,
            pending: false,
            error: '',
            canSwitchUser: false,
            canShutdown: false,
            canRestart: false,
            canHybridSleep: false,
            canSuspend: false,
            canHibernate: false,
            canLogout: false,
        };
        this._connect();
    }

    _connect() {
        Gio.DBusProxy.new_for_bus(
            Gio.BusType.SESSION,
            Gio.DBusProxyFlags.DO_NOT_AUTO_START,
            null,
            SESSION_BUS_NAME,
            SESSION_OBJECT_PATH,
            SESSION_INTERFACE,
            this._cancellable,
            (_source, result) => {
                try {
                    this._proxy = Gio.DBusProxy.new_for_bus_finish(result);
                    this.refresh();
                } catch (e) {
                    if (!this._cancellable.is_cancelled()) {
                        this._state.error = e.message;
                        this._onChanged(this._state);
                    }
                }
            }
        );
    }

    refresh() {
        if (!this._proxy) return;
        this._proxy.call(
            'GetCapabilities',
            null,
            Gio.DBusCallFlags.NONE,
            2000,
            this._cancellable,
            (proxy, result) => {
                try {
                    const reply = unpackVariant(proxy.call_finish(result), []);
                    const values = Array.isArray(reply) && reply.length === 1 && Array.isArray(reply[0]) ? reply[0] : reply;
                    this._state = {
                        available: true,
                        pending: false,
                        error: '',
                        ...sessionCapabilities(values),
                    };
                    this._onChanged(this._state);
                } catch (e) {
                    if (!this._cancellable.is_cancelled()) {
                        this._state.error = e.message;
                        this._onChanged(this._state);
                    }
                }
            }
        );
    }

    snapshot() {
        return this._state;
    }

    action(method) {
        if (!this._proxy || this._state.pending) return false;
        const dialogModes = { Restart: 0, Shutdown: 1, Logout: 2, SwitchUser: 2 };
        if (Object.prototype.hasOwnProperty.call(dialogModes, method)) {
            Gio.DBus.session.call(
                'org.Cinnamon',
                '/org/Cinnamon',
                'org.Cinnamon',
                'ShowEndSessionDialog',
                new GLib.Variant('(i)', [dialogModes[method]]),
                null,
                Gio.DBusCallFlags.NONE,
                2000,
                this._cancellable,
                (_connection, result) => {
                    try {
                        Gio.DBus.session.call_finish(result);
                        this._state = { ...this._state, pending: false, error: '' };
                    } catch (e) {
                        if (this._cancellable.is_cancelled()) return;
                        this._state = { ...this._state, pending: false, error: e.message };
                    }
                    this._onChanged(this._state);
                }
            );
            this._state = { ...this._state, pending: true, error: '' };
            this._onChanged(this._state);
            return true;
        }
        this._state = { ...this._state, pending: true, error: '' };
        this._onChanged(this._state);
        this._proxy.call(
            method,
            null,
            Gio.DBusCallFlags.NONE,
            -1,
            this._cancellable,
            (proxy, result) => {
                try {
                    proxy.call_finish(result);
                    this._state = { ...this._state, pending: false, error: '' };
                } catch (e) {
                    if (this._cancellable.is_cancelled()) return;
                    this._state = { ...this._state, pending: false, error: e.message };
                }
                this._onChanged(this._state);
            }
        );
        return true;
    }

    dispose() {
        this._cancellable.cancel();
        this._proxy = null;
    }
}

class NetworkManagerBackend {
    constructor(onChanged) {
        this._onChanged = onChanged;
        this._manager = null;
        this._proxies = {};
        this._signalIds = [];
        this._nameWatchId = 0;
        this._generation = 0;
        this._refreshGeneration = 0;
        this._state = unavailableNetworkState();
        this.available = false;
        this._watchService();
    }

    _watchService() {
        try {
            this._nameWatchId = Gio.bus_watch_name(
                Gio.BusType.SYSTEM,
                'org.freedesktop.NetworkManager',
                Gio.BusNameWatcherFlags.NONE,
                () => {
                    this.available = true;
                    this._connect();
                },
                () => {
                    this.available = false;
                    this._generation++;
                    this._refreshGeneration++;
                    this._clearProxies();
                    this._state = unavailableNetworkState();
                    this._onChanged(this._state);
                }
            );
        } catch (e) {
            global.logError(e);
        }
    }

    _connect() {
        if (this._manager) {
            this.refresh();
            return;
        }
        const generation = this._generation;
        this._getProxy('/org/freedesktop/NetworkManager', 'org.freedesktop.NetworkManager', proxy => {
            if (generation !== this._generation || !this.available || !proxy) return;
            this._manager = proxy;
            this.refresh();
        });
    }

    _getProxy(path, iface, callback) {
        if (!dbusPathIsValid(path)) {
            callback(null);
            return;
        }
        const key = `${iface}:${path}`;
        const cached = this._proxies[key];
        if (cached) {
            callback(cached);
            return;
        }
        const generation = this._generation;
        Gio.DBusProxy.new_for_bus(
            Gio.BusType.SYSTEM,
            Gio.DBusProxyFlags.NONE,
            null,
            'org.freedesktop.NetworkManager',
            path,
            iface,
            null,
            (_source, result) => {
                if (generation !== this._generation || !this.available) return;
                try {
                    const proxy = Gio.DBusProxy.new_for_bus_finish(result);
                    this._proxies[key] = proxy;
                    this._signalIds.push([proxy, proxy.connect('g-properties-changed', () => this.refresh())]);
                    callback(proxy);
                } catch (e) {
                    global.logError(e);
                    callback(null);
                }
            }
        );
    }

    _property(proxy, name, fallback) {
        return unpackVariant(proxy ? proxy.get_cached_property(name) : null, fallback);
    }

    _deviceTypeName(value) {
        if (value === 1) return 'ethernet';
        if (value === 2) return 'wifi';
        return 'other';
    }

    _normalizeAddressData(value) {
        if (!Array.isArray(value)) return [];
        return value.map(item => {
            if (!item || typeof item !== 'object') return '';
            const address = unpackVariant(item.address, item.address || '');
            const prefix = unpackVariant(item.prefix, item.prefix);
            return address ? `${address}${prefix === undefined || prefix === null ? '' : `/${prefix}`}` : '';
        }).filter(Boolean);
    }

    _normalizeNameserverData(value) {
        if (!Array.isArray(value)) return [];
        return value.map(item => {
            if (!item || typeof item !== 'object') return '';
            return unpackVariant(item.address, item.address || '');
        }).filter(Boolean);
    }

    _loadIpConfig(path, callback) {
        if (!dbusPathIsValid(path) || path === '/') {
            callback({ addresses: [], gateway: '', dns: [] });
            return;
        }
        this._getProxy(path, 'org.freedesktop.NetworkManager.IP4Config', proxy => {
            if (!proxy) {
                callback({ addresses: [], gateway: '', dns: [] });
                return;
            }
            callback({
                addresses: this._normalizeAddressData(this._property(proxy, 'AddressData', [])),
                gateway: this._property(proxy, 'Gateway', ''),
                dns: this._normalizeNameserverData(this._property(proxy, 'NameserverData', [])),
            });
        });
    }

    _loadActiveConnection(path, callback) {
        if (!dbusPathIsValid(path) || path === '/') {
            callback(null);
            return;
        }
        this._getProxy(path, 'org.freedesktop.NetworkManager.Connection.Active', proxy => {
            if (!proxy) {
                callback(null);
                return;
            }
            callback({
                id: this._property(proxy, 'Id', ''),
                type: this._property(proxy, 'Type', ''),
                vpn: this._property(proxy, 'Vpn', false),
                default: this._property(proxy, 'Default', false),
                default6: this._property(proxy, 'Default6', false),
            });
        });
    }

    _loadWiredDetails(path, type, callback) {
        if (type !== 'ethernet') {
            callback({ carrier: null, speed: 0 });
            return;
        }
        this._getProxy(path, 'org.freedesktop.NetworkManager.Device.Wired', proxy => {
            callback(proxy ? {
                carrier: this._property(proxy, 'Carrier', false),
                speed: this._property(proxy, 'Speed', 0),
            } : { carrier: null, speed: 0 });
        });
    }

    _loadDevice(path, callback) {
        this._getProxy(path, 'org.freedesktop.NetworkManager.Device', proxy => {
            if (!proxy) {
                callback(null);
                return;
            }
            const type = this._deviceTypeName(this._property(proxy, 'DeviceType', 0));
            const activePath = this._property(proxy, 'ActiveConnection', '/');
            const ip4Path = this._property(proxy, 'Ip4Config', '/');
            const stateReason = this._property(proxy, 'StateReason', [0, 0]);
            const details = { active: null, ip4: null, wired: null };
            let pending = 3;
            const finish = () => {
                pending--;
                if (pending > 0) return;
                callback({
                    path,
                    device: this._property(proxy, 'Interface', ''),
                    type,
                    state: this._property(proxy, 'State', 0),
                    stateReason: Array.isArray(stateReason) ? stateReason[1] || 0 : 0,
                    metered: this._property(proxy, 'Metered', 0),
                    active: details.active !== null,
                    activePath,
                    connection: details.active ? details.active.id : '',
                    vpn: details.active ? details.active.vpn : false,
                    default: details.active ? !!(details.active.default || details.active.default6) : false,
                    carrier: details.wired.carrier,
                    speed: details.wired.speed,
                    addresses: details.ip4.addresses,
                    gateway: details.ip4.gateway,
                    dns: details.ip4.dns,
                });
            };
            this._loadActiveConnection(activePath, value => { details.active = value; finish(); });
            this._loadIpConfig(ip4Path, value => { details.ip4 = value; finish(); });
            this._loadWiredDetails(path, type, value => { details.wired = value; finish(); });
        });
    }

    _sortDevices(devices, primaryConnection) {
        devices.sort((left, right) => {
            const leftPrimary = left.activePath === primaryConnection || left.default;
            const rightPrimary = right.activePath === primaryConnection || right.default;
            if (leftPrimary !== rightPrimary) return leftPrimary ? -1 : 1;
            if (left.active !== right.active) return left.active ? -1 : 1;
            const typeOrder = { ethernet: 0, wifi: 1, other: 2 };
            if (typeOrder[left.type] !== typeOrder[right.type]) return typeOrder[left.type] - typeOrder[right.type];
            return left.device.localeCompare(right.device);
        });
        return devices;
    }

    refresh() {
        if (!this._manager || !this.available) return;
        const manager = this._manager;
        const generation = this._generation;
        const refreshGeneration = ++this._refreshGeneration;
        manager.call(
            'GetDevices',
            null,
            Gio.DBusCallFlags.NONE,
            2000,
            null,
            (proxy, result) => {
                if (generation !== this._generation || refreshGeneration !== this._refreshGeneration || proxy !== this._manager) return;
                let paths;
                try {
                    const values = unpackVariant(proxy.call_finish(result), []);
                    paths = Array.isArray(values) && values.length === 1 && Array.isArray(values[0]) ? values[0] : values;
                } catch (e) {
                    global.logError(e);
                    return;
                }
                if (!Array.isArray(paths)) return;
                const primaryConnection = this._property(manager, 'PrimaryConnection', '/');
                const devices = [];
                let pending = paths.length;
                const publish = () => {
                    if (generation !== this._generation || refreshGeneration !== this._refreshGeneration || !this.available) return;
                    this._sortDevices(devices, primaryConnection);
                    const primary = devices.find(device => device.activePath === primaryConnection)
                        || devices.find(device => device.default)
                        || devices.find(device => device.active)
                        || null;
                    this._state = {
                        available: true,
                        devices,
                        connectivity: this._property(manager, 'Connectivity', 0),
                        primaryConnection,
                        primaryDevice: primary ? primary.device : '',
                        primary,
                    };
                    this._onChanged(this._state);
                };
                if (!pending) {
                    publish();
                    return;
                }
                paths.forEach(path => this._loadDevice(path, device => {
                    if (device) devices.push(device);
                    pending--;
                    if (!pending) publish();
                }));
            }
        );
    }

    snapshot() {
        return this._state;
    }

    _clearProxies() {
        this._signalIds.forEach(pair => {
            try { pair[0].disconnect(pair[1]); } catch (e) { /* disposed */ }
        });
        this._signalIds = [];
        this._proxies = {};
        this._manager = null;
    }

    dispose() {
        this._generation++;
        this._refreshGeneration++;
        this._clearProxies();
        this._state = unavailableNetworkState();
        this.available = false;
        if (this._nameWatchId) {
            Gio.bus_unwatch_name(this._nameWatchId);
            this._nameWatchId = 0;
        }
    }
}

// Fire-and-forget spawn using an argv array so values coming from the system
// (SSID, Wi‑Fi password, Bluetooth name) are never parsed by a shell.
function spawnArgvAsync(argv) {
    try {
        GLib.spawn_async(null, argv, null, GLib.SpawnFlags.SEARCH_PATH, null);
    } catch (e) {
        global.logError(e);
    }
}

function spawnArgvChecked(argv, onComplete) {
    if (mockEnabled()) {
        Mainloop.idle_add(() => {
            onComplete(true, null);
            return false;
        });
        return;
    }
    try {
        const process = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_PIPE);
        process.communicate_utf8_async(null, null, (_process, result) => {
            try {
                const [, , stderr] = process.communicate_utf8_finish(result);
                onComplete(process.get_successful(), stderr || null);
            } catch (e) {
                global.logError(e);
                onComplete(false, e.message);
            }
        });
    } catch (e) {
        global.logError(e);
        onComplete(false, e.message);
    }
}

function commandOutputAsync(argv, timeoutSeconds, onComplete) {
    if (mockEnabled()) {
        Mainloop.idle_add(() => {
            onComplete(true, mockCommandOutput(argv), null);
            return false;
        });
        return;
    }
    const timedArgv = commandExists('timeout')
        ? ['timeout', String(timeoutSeconds || 2)].concat(argv)
        : argv;
    try {
        const process = Gio.Subprocess.new(
            timedArgv,
            Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE
        );
        process.communicate_utf8_async(null, null, (_process, result) => {
            try {
                const [, stdout, stderr] = process.communicate_utf8_finish(result);
                onComplete(process.get_successful(), stdout ? stdout.trim() : '', stderr || null);
            } catch (e) {
                global.logError(e);
                onComplete(false, '', e.message);
            }
        });
    } catch (e) {
        global.logError(e);
        onComplete(false, '', e.message);
    }
}

function unavailableNetworkState() {
    return {
        available: false,
        devices: [],
        connectivity: 0,
        primaryConnection: '/',
        primaryDevice: '',
        primary: null,
    };
}

function emptyNetworkState(snapshot, backend) {
    const base = snapshot || unavailableNetworkState();
    return {
        ...base,
        available: base.available !== false && !!backend && backend.available,
        source: 'networkmanager-dbus',
        primary: base.available === false ? null
            : base.devices.find(device => device.device === base.primaryDevice)
                || base.devices.find(device => device.active)
                || null,
    };
}

function readJsonFile(path) {
    try {
        const [ok, bytes] = GLib.file_get_contents(path);
        return ok ? JSON.parse(new TextDecoder('utf-8').decode(bytes)) : null;
    } catch (e) {
        return null;
    }
}

// The accent of the look's Control Center part (the Windows and macOS looks: 'blue'), one of ACCENTS, else null.
function lookAccent(look) {
    const chosen = look.modules && look.modules['control-center'];
    if (!chosen || typeof chosen.use !== 'string' || !/^[a-z0-9-]+$/.test(chosen.use)) return null;
    const module = readJsonFile(GLib.build_filenamev([LOOK_MODULES, 'control-center', chosen.use, 'module.json']));
    const accent = module ? module.accent : null;
    return ACCENTS.some(known => known.key === accent) ? accent : null;
}

// The look CaramOS Looks applied ({preset, dark, name, accent}), or null while CaramOS's own look is in use (none
// applied yet, or "CaramOS" chosen again).
function activeLook() {
    if (!GLib.file_test(LOOK_ENGINE, GLib.FileTest.EXISTS)) return null;
    const look = readJsonFile(GLib.build_filenamev([GLib.get_user_config_dir(), 'caramos', 'look', 'active.json']));
    if (!look || look.restore || typeof look.preset !== 'string' || !/^[a-z0-9-]+$/.test(look.preset)) return null;
    const preset = readJsonFile(GLib.build_filenamev([LOOK_PRESETS, `${look.preset}.json`]));
    // In the session's language, as CaramOS Looks says it: Vietnamese, else English.
    const language = GLib.get_language_names()[0].startsWith('vi') ? 'vi' : 'en';
    const names = preset && preset.name ? preset.name : {};
    const name = [names[language], names.vi].find(n => typeof n === 'string' && n) || look.preset;
    // "Kiểu Windows sáng" -> "Kiểu Windows", "Windows style, light" -> "Windows style", as CaramOS Looks' sidebar says it.
    return { preset: look.preset, dark: look.variant === 'dark', name: name.replace(/( (sáng|tối)|, (light|dark))$/, ''),
        accent: lookAccent(look) };
}

function spawnAllowed(command) {
    const allowed = {
        settings: 'cinnamon-settings',
        customize: 'caramos-customize',
        soundSettings: 'cinnamon-settings sound',
        networkSettings: 'cinnamon-settings network',
        // The OpenConnect VPN editor needs libnma's NmaCertChooser, which cinnamon-settings network has not loaded
        // ("Invalid object type 'NmaCertChooser'"); nm-connection-editor loads every VPN editor.
        vpnSettings: commandExists('nm-connection-editor') ? 'nm-connection-editor' : 'cinnamon-settings network',
        bluetoothSettings: 'blueman-manager',
        powerSettings: 'cinnamon-settings power',
        lock: commandExists('dm-tool') ? 'dm-tool lock' : 'cinnamon-screensaver-command --lock',
        suspend: 'systemctl suspend',
        restart: 'cinnamon-session-quit --reboot',
        poweroff: 'cinnamon-session-quit --power-off',
        logout: 'cinnamon-session-quit --logout --no-prompt',
        switchUser: 'dm-tool switch-to-greeter',
        // caramos-screenshot-area: what Super+Shift+S runs, which also knows the Flameshot from Flathub.
        // cinnamon-screenshot: Linux Mint 27, which has no gnome-screenshot.
        screenshot: commandExists('caramos-screenshot-area') ? 'caramos-screenshot-area'
            : commandExists('flameshot') ? 'flameshot gui'
            : commandExists('gnome-screenshot') ? 'gnome-screenshot -i' : 'cinnamon-screenshot --interactive',
        accentPicker: ACCENT_PICKER,
    };
    if (allowed[command]) Util.spawnCommandLine(allowed[command]);
}

function setAccessibleName(actor, name) {
    if (!actor || !name) return;
    try {
        actor.accessible_name = name;
        if (actor.get_accessible) actor.get_accessible().set_name(name);
    } catch (e) {
        // Cinnamon versions differ in exposed accessibility APIs.
    }
}

function appearanceVariant(raw) {
    if (!raw || typeof raw !== 'object' || typeof raw.name !== 'string') return null;
    const variant = { name: raw.name, gtk: null, icons: null, cinnamon: null, cursor: null };
    if (typeof raw.themes === 'string') {
        variant.gtk = raw.themes;
        variant.icons = raw.themes;
        variant.cinnamon = raw.themes;
        variant.cursor = raw.themes;
    }
    ['gtk', 'icons', 'cinnamon', 'cursor'].forEach(key => {
        if (typeof raw[key] === 'string') variant[key] = raw[key];
    });
    return variant.gtk && variant.icons && variant.cinnamon && variant.cursor ? variant : null;
}

// Same rules as cs_themes.py: the first installed variant of a mode is its default unless one is
// marked "default", and a style's default mode is its first usable mode unless it names one.
function parseAppearanceStyles(documents, isInstalled) {
    const styles = [];
    (documents || []).forEach(document => {
        const rawStyles = document && Array.isArray(document.styles) ? document.styles : [];
        rawStyles.forEach(raw => {
            if (!raw || typeof raw.name !== 'string') return;
            const style = { name: raw.name, modes: {}, defaultMode: null };
            APPEARANCE_MODES.forEach(modeName => {
                const variants = [];
                let defaultVariant = null;
                (Array.isArray(raw[modeName]) ? raw[modeName] : []).forEach(rawVariant => {
                    const variant = appearanceVariant(rawVariant);
                    if (!variant || !isInstalled(variant)) return;
                    variants.push(variant);
                    if (!defaultVariant || rawVariant.default === 'true') defaultVariant = variant;
                });
                if (!variants.length) return;
                style.modes[modeName] = { name: modeName, variants, defaultVariant };
                if (!style.defaultMode) style.defaultMode = modeName;
            });
            if (typeof raw.default === 'string' && style.modes[raw.default]) style.defaultMode = raw.default;
            if (style.defaultMode) styles.push(style);
        });
    });
    return styles;
}

// The style variant in use. Icons and cursor may be the user's own choice (square Mint-Y icons with the CaramOS
// theme): then the variant whose GTK and Cinnamon themes match is the active one, and the switch keeps them.
function findActiveAppearance(styles, current) {
    let exact = null;
    let loose = null;
    (styles || []).forEach(style => {
        APPEARANCE_MODES.forEach(modeName => {
            const mode = style.modes[modeName];
            if (!mode) return;
            mode.variants.forEach(variant => {
                if (variant.gtk !== current.gtk || variant.cinnamon !== current.cinnamon) return;
                if (variant.icons === current.icons && variant.cursor === current.cursor) {
                    exact = { style, mode: modeName, variant };
                } else if (!loose) {
                    loose = { style, mode: modeName, variant };
                }
            });
        });
    });
    return exact || loose;
}

function appearanceIsDark(styles, current) {
    const active = findActiveAppearance(styles, current);
    if (active) return active.mode === 'dark';
    return current.colorScheme === 'prefer-dark';
}

// The accent of 'auto': the colour of the active style variant (Mint-Y-Blue: blue), else a colour word in the GTK
// theme name, else the CaramOS orange. CaramOS's own style lists its Cinnamon-Delight sets as "aqua" only because
// Cinnamon Settings needs a colour name for them: that look stays orange.
function accentFromAppearance(styles, current) {
    const gtk = String((current && current.gtk) || '');
    const active = findActiveAppearance(styles, current || {});
    if ((active && active.style.name === 'CaramOS') || /^cinnamon-delight/i.test(gtk)) return 'orange';
    const texts = [];
    if (active && active.variant.name) texts.push(String(active.variant.name).toLowerCase());
    texts.push(gtk.toLowerCase());
    for (const text of texts) {
        for (const [word, key] of ACCENT_WORDS) {
            if (text.indexOf(word) !== -1) return key;
        }
    }
    // Mint-X/Y/L without a colour word are Mint green; Adwaita is blue.
    if (/^mint-[xyl](-dark(er)?)?$/i.test(gtk)) return 'green';
    if (/^adwaita/i.test(gtk)) return 'blue';
    return 'orange';
}

// The accent to show for the stored choice: one of ACCENTS, or the theme's for 'auto' and anything unknown.
function accentKeyFor(choice, styles, current) {
    if (ACCENTS.some(accent => accent.key === choice)) return choice;
    return accentFromAppearance(styles, current);
}

function accentColor(key) {
    return (ACCENTS.find(accent => accent.key === key) || ACCENTS[0]).color;
}

// #rrggbb as [r, g, b] (0-255), or null for anything else.
function parseHexColor(text) {
    const match = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(String(text || '').trim());
    return match ? match.slice(1).map(part => parseInt(part, 16)) : null;
}

function hexColor(rgb) {
    return '#' + rgb.map(value => Math.max(0, Math.min(255, Math.round(value))).toString(16).padStart(2, '0')).join('');
}

// color moved toward other by amount (0 to 1): the hover shade of a tile.
function mixColor(color, other, amount) {
    const from = parseHexColor(color);
    const to = parseHexColor(other);
    return hexColor(from.map((value, index) => value + (to[index] - value) * amount));
}

// Light colours (relative luminance over 0.5, such as yellow or pastels) get dark text on the tiles; white text
// stays on the others, as on the CaramOS orange.
function isLightColor(color) {
    const channel = value => {
        const v = value / 255;
        return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    };
    const [r, g, b] = parseHexColor(color).map(channel);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.5;
}

// The style class of a picked colour. Each colour has its own: St keeps the painted background of a tile for as
// long as its classes stay the same, so a colour change must change the class.
function customAccentClass(color) {
    return `caramos-cc-accent-custom-${color.slice(1).toLowerCase()}`;
}

// The stylesheet of a colour picked with the colour chooser: what stylesheet.css has for each preset colour, plus
// the text colour of the active tiles.
function customAccentCss(color) {
    const hover = mixColor(color, '#ffffff', 0.18);
    const light = isLightColor(color);
    const text = light ? '#1f2a22' : '#ffffff';
    const divider = light ? 'rgba(0, 0, 0, 0.15)' : 'rgba(255, 255, 255, 0.22)';
    const a = `.${customAccentClass(color)}`;
    const dark = `.caramos-cc-popup.caramos-cc-dark${a}`;
    const parts = ['.caramos-cc-tile-title', '.caramos-cc-tile-subtitle', '.caramos-cc-tile-icon', '.caramos-cc-arrow-icon'];
    return [
        `${a} .caramos-cc-tile-active,`,
        `${dark} .caramos-cc-split-tile.caramos-cc-tile-active,`,
        `${dark} .caramos-cc-simple-tile.caramos-cc-tile-active,`,
        `${a} .caramos-cc-dialog-btn-primary {`,
        `  background-color: ${color};`,
        `  color: ${text};`,
        '}',
        '',
        `${a} .caramos-cc-tile-active:hover,`,
        `${dark} .caramos-cc-simple-tile.caramos-cc-tile-active:hover,`,
        `${a} .caramos-cc-dialog-btn-primary:hover {`,
        `  background-color: ${hover};`,
        '}',
        '',
        parts.map(part => `${a} .caramos-cc-tile-active ${part},\n${dark} .caramos-cc-tile-active ${part}`).join(',\n') + ' {',
        `  color: ${text};`,
        '}',
        '',
        `${a} .caramos-cc-tile-active .caramos-cc-split-arrow {`,
        `  border-left: 1px solid ${divider};`,
        '}',
        '',
        `${a} .caramos-cc-slider-item .popup-slider-menu-item {`,
        `  -slider-active-background-color: ${color};`,
        '}',
        '',
        `${a} .caramos-cc-inline-head-icon,`,
        `${a} .caramos-cc-overlay-head-icon {`,
        `  color: ${color};`,
        '}',
        '',
    ].join('\n');
}

function accentName(key) {
    switch (key) {
    case 'blue': return _('Blue');
    case 'teal': return _('Teal');
    case 'green': return _('Green');
    case 'purple': return _('Purple');
    case 'pink': return _('Pink');
    case 'red': return _('Red');
    case 'graphite': return _('Graphite');
    default: return _('Orange');
    }
}

// What to write for a light/dark switch: always the portal color scheme, plus the theme set of the
// active style's matching mode. Custom theme combinations only get the color scheme, so a user's own
// GTK/icon choice is never replaced.
function planAppearanceSwitch(styles, current, wantDark) {
    const fallback = { mode: wantDark ? 'dark' : 'light', colorScheme: wantDark ? 'prefer-dark' : 'prefer-light', variant: null };
    const active = findActiveAppearance(styles, current);
    if (!active) return fallback;
    const modeName = (wantDark ? ['dark'] : ['light', 'mixed']).find(name => active.style.modes[name]);
    if (!modeName) return fallback;
    const mode = active.style.modes[modeName];
    const variant = mode.variants.find(candidate => candidate.name === active.variant.name) || mode.defaultVariant;
    // Icons or a cursor the user picked (not the ones of the style variant in use) stay as they are.
    const keep = {
        icons: !!current.icons && current.icons !== active.variant.icons,
        cursor: !!current.cursor && current.cursor !== active.variant.cursor,
    };
    return { mode: modeName, colorScheme: APPEARANCE_COLOR_SCHEMES[modeName], variant, keep };
}

// What to do with the wallpaper when the mode flips. `savedUri` is the light wallpaper remembered when
// we switched to Indigo Night; only that switch is ever undone, so a wallpaper the user picked
// (including Indigo Night itself) is never replaced. Returns the URI to set (or null) and the URI to
// remember (null clears it).
function planWallpaperSwitch(toDark, state) {
    if (toDark) {
        if (state.slideshow || !state.darkAvailable || LIGHT_DEFAULT_WALLPAPERS.indexOf(state.uri) === -1) {
            return { uri: null, saved: null };
        }
        return { uri: DARK_DEFAULT_WALLPAPER, saved: state.uri };
    }
    if (!state.savedUri || state.slideshow || state.uri !== DARK_DEFAULT_WALLPAPER) return { uri: null, saved: null };
    return { uri: state.savedUri, saved: null };
}

// caramos-tray-refresh's arguments for a change of the appearance keys, or null when neither the theme (GTK or
// Cinnamon) nor the icon theme changed.
function trayRefreshArgs(before, after) {
    if (!before || !after) return null;
    const args = [];
    if (before.gtk !== after.gtk || before.cinnamon !== after.cinnamon) args.push('--theme');
    if (before.icons !== after.icons) args.push('--icons');
    return args.length ? args : null;
}

function wallpaperMarkerPath() {
    return GLib.build_filenamev([GLib.get_user_state_dir(), 'caramos-control-center', 'wallpaper-before-dark']);
}

// The picture the desktop shows. On Cinnamon 6.8 (Linux Mint 27, CaramOS 2.x) that is the first entry of
// picture-uri-list: its Backgrounds page writes the list alone, and picture-uri keeps an older picture, or the default,
// until a program writes it. Cinnamon 6.6 (CaramOS 1.x) has no such key and reads picture-uri as before.
function shownWallpaperUri(settings) {
    const listed = settings.settings_schema.has_key('picture-uri-list')
        ? settings.get_value('picture-uri-list').deepUnpack() : [];
    for (const entry of listed) {
        let value = entry['picture-uri'];
        if (value instanceof GLib.Variant) value = value.unpack();
        if (value) return value;
    }
    return settings.get_string('picture-uri');
}

// Cinnamon 6.8 (picture-uri-list): what the switch of light and dark has to leave alone. A slideshow is marked in its
// entry there (the slideshow schema of Cinnamon 6.6 is no longer written), and a program that sets one picture sets it
// on every monitor, so monitors with pictures of their own keep them. null on Cinnamon 6.6.
function listedWallpaperState(settings) {
    if (!settings.settings_schema.has_key('picture-uri-list')) return null;
    const plain = value => (value instanceof GLib.Variant ? value.unpack() : value);
    const listed = settings.get_value('picture-uri-list').deepUnpack();
    if (!listed.length) return null;
    return {
        slideshow: listed.some(entry => plain(entry['slideshow']) === true),
        several: listed.some(entry => plain(entry['picture-uri']) !== plain(listed[0]['picture-uri'])),
    };
}

function uriPathExists(uri) {
    try {
        const path = Gio.File.new_for_uri(uri).get_path();
        return !!path && GLib.file_test(path, GLib.FileTest.EXISTS);
    } catch (e) {
        return false;
    }
}

function themeSearchDirs(kind) {
    const legacy = kind === 'icons' ? '.icons' : '.themes';
    return [
        GLib.build_filenamev([GLib.get_home_dir(), legacy]),
        GLib.build_filenamev([GLib.get_user_data_dir(), kind]),
        ...GLib.get_system_data_dirs().map(dir => GLib.build_filenamev([dir, kind])),
    ];
}

function themeInstalled(kind, name, marker) {
    return themeSearchDirs(kind).some(dir => GLib.file_test(GLib.build_filenamev([dir, name, marker]), GLib.FileTest.EXISTS));
}

function appearanceVariantInstalled(variant) {
    return themeInstalled('themes', variant.gtk, 'gtk-3.0')
        && themeInstalled('icons', variant.icons, 'index.theme')
        && themeInstalled('themes', variant.cinnamon, 'cinnamon')
        && themeInstalled('icons', variant.cursor, 'cursors');
}

function loadAppearanceStyles() {
    const documents = [];
    const names = [];
    try {
        const enumerator = Gio.File.new_for_path(CINNAMON_STYLES_DIR)
            .enumerate_children('standard::name', Gio.FileQueryInfoFlags.NONE, null);
        let info;
        while ((info = enumerator.next_file(null)) !== null) {
            if (info.get_name().endsWith('.styles')) names.push(info.get_name());
        }
        enumerator.close(null);
    } catch (e) {
        return [];
    }
    names.sort().forEach(name => {
        try {
            const [ok, bytes] = GLib.file_get_contents(GLib.build_filenamev([CINNAMON_STYLES_DIR, name]));
            if (ok) documents.push(JSON.parse(new TextDecoder('utf-8').decode(bytes)));
        } catch (e) {
            global.logError(`caramos-control-center: cannot read ${name}: ${e}`);
        }
    });
    return parseAppearanceStyles(documents, appearanceVariantInstalled);
}

// Gio.Settings.new() aborts the whole shell on a missing schema, so optional schemas are looked up first.
// The monitors of `caramos-ddc list` (JSON) that the sliders can show: [{bus, name, percent, max}].
function ddcDisplays(output) {
    let found;
    try {
        found = JSON.parse(output || '[]');
    } catch (e) {
        return [];
    }
    if (!Array.isArray(found)) return [];
    return found.filter(display => display && Number.isInteger(display.bus) && display.bus >= 0
            && Number.isInteger(display.max) && display.max > 0
            && Number.isInteger(display.brightness) && display.brightness >= 0 && display.brightness <= display.max)
        .map(display => ({
            bus: display.bus,
            name: typeof display.name === 'string' ? display.name : '',
            percent: Math.round(display.brightness * 100 / display.max),
            max: display.max,
        }));
}

function optionalSettings(schemaId) {
    const source = Gio.SettingsSchemaSource.get_default();
    if (!source || !source.lookup(schemaId, true)) return null;
    return new Gio.Settings({ schema_id: schemaId });
}

// NAMES is one icon name or a list: the first one the icon theme has, as the Xfce plugin's cc_icon_set.
function setIconNames(icon, names) {
    if (Array.isArray(names)) icon.gicon = Gio.ThemedIcon.new_from_names(names);
    else icon.icon_name = names;
}

function createIcon(iconName, styleClass) {
    if (Array.isArray(iconName)) {
        const icon = new St.Icon({ icon_type: St.IconType.SYMBOLIC, style_class: styleClass });
        setIconNames(icon, iconName);
        return icon;
    }
    return new St.Icon({ icon_name: iconName, icon_type: St.IconType.SYMBOLIC, style_class: styleClass });
}

function createTileIconSlot(iconName) {
    const slot = new St.Bin({ style_class: 'caramos-cc-tile-icon-slot' });
    const icon = createIcon(iconName, 'caramos-cc-tile-icon');
    slot.set_child(icon);
    return { slot, icon };
}

function createRoundButton(iconName, command, onClick, accessibleName) {
    const button = new St.Button({ style_class: 'caramos-cc-round-button', reactive: true, can_focus: true, track_hover: true });
    setAccessibleName(button, accessibleName || command || iconName);
    button.set_child(createIcon(iconName, 'caramos-cc-round-icon'));
    button.connect('clicked', () => {
        if (onClick) onClick();
        else spawnAllowed(command);
    });
    return button;
}

function createHeaderPill(iconName, text, onClick) {
    const button = new St.Button({ style_class: 'caramos-cc-battery-pill', reactive: true, can_focus: true, track_hover: true });
    setAccessibleName(button, _('Battery and power status'));
    const row = new St.BoxLayout({ vertical: false });
    row.add_child(createIcon(iconName, 'caramos-cc-pill-icon'));
    row.add_child(new St.Label({ text, style_class: 'caramos-cc-pill-label', y_align: Clutter.ActorAlign.CENTER }));
    button.set_child(row);
    button.connect('clicked', onClick);
    return button;
}

// The value written beside a slider (ticket H-1228): "45%", from the slider's 0 to 1.
function percentText(value) {
    return `${Math.round(value * 100)}%`;
}

function createSliderRow(iconName, labelText, initialValue, onChanged, onIconClicked, onDragChanged, onDetails) {
    const row = new St.BoxLayout({ vertical: false, style_class: 'caramos-cc-slider-row' });
    setAccessibleName(row, labelText);
    const iconButton = new St.Button({
        style_class: 'caramos-cc-slider-icon-button',
        reactive: !!onIconClicked,
        can_focus: !!onIconClicked,
        track_hover: !!onIconClicked,
    });
    const icon = createIcon(iconName, 'caramos-cc-slider-icon');
    iconButton.set_child(icon);
    // Translators: accessible name of the icon button in front of a slider; %s is the slider name.
    setAccessibleName(iconButton, _('Mute or unmute %s').format(labelText));
    if (onIconClicked) iconButton.connect('clicked', onIconClicked);
    row.add_child(iconButton);

    const slider = new PopupMenu.PopupSliderMenuItem(initialValue / 100);
    setAccessibleName(slider.actor, labelText);
    slider.actor.add_style_class_name('caramos-cc-slider-item');
    slider.actor.set_x_expand(true);
    // The slider's value beside it, as wide as "100%" (stylesheet.css), so the track does not move as it changes.
    const valueLabel = new St.Label({
        text: percentText(initialValue / 100),
        style_class: 'caramos-cc-slider-value',
        y_align: Clutter.ActorAlign.CENTER,
    });
    slider.connect('value-changed', (_item, value) => {
        valueLabel.set_text(percentText(value));
        onChanged(Math.round(value * 100));
    });
    if (onDragChanged) {
        slider.connect('drag-begin', () => onDragChanged(true));
        slider.connect('drag-end', () => onDragChanged(false));
    }
    row.add_child(slider.actor);
    row.add_child(valueLabel);

    let detailsButton = null;
    if (onDetails) {
        detailsButton = new St.Button({
            style_class: 'caramos-cc-audio-disclosure',
            reactive: true,
            can_focus: true,
            track_hover: true,
        });
        // Translators: accessible name of a disclosure button; %s is a slider or tile name.
        setAccessibleName(detailsButton, _('Open details for %s').format(labelText));
        detailsButton.set_child(createIcon('pan-end-symbolic', 'caramos-cc-audio-disclosure-icon'));
        detailsButton.connect('clicked', onDetails);
        row.add_child(detailsButton);
    }

    return { actor: row, slider, valueLabel, icon, iconButton, detailsButton, enabled: true };
}

// Moves a slider of createSliderRow and the value beside it (the slider's setValue does not say value-changed).
function setSliderValue(row, value) {
    row.slider.setValue(value);
    row.valueLabel.set_text(percentText(value));
}

function setSliderEnabled(row, enabled) {
    row.enabled = enabled;
    row.actor.reactive = enabled;
    row.actor.can_focus = enabled;
    row.slider.actor.reactive = enabled;
    row.slider.actor.can_focus = enabled;
    if (row.detailsButton) {
        row.detailsButton.reactive = enabled;
        row.detailsButton.can_focus = enabled;
    }
    if (enabled) {
        row.actor.remove_style_class_name('caramos-cc-disabled');
    } else {
        row.actor.add_style_class_name('caramos-cc-disabled');
    }
}

function setTileEnabled(tile, enabled) {
    tile.enabled = enabled;
    const controls = [tile.button, tile.mainButton, tile.arrowButton].filter(Boolean);
    controls.forEach(control => {
        control.reactive = enabled;
        control.can_focus = enabled;
    });
    if (enabled) {
        tile.tile.remove_style_class_name('caramos-cc-disabled');
    } else {
        tile.tile.add_style_class_name('caramos-cc-disabled');
    }
}

// The second line of a tile. Clutter measures a text again only while the text has a place on the screen. A tile of the
// closed popup may have none after a login: it kept the width of the text before, and "Unavailable" had the room of "Off".
function setTileText(label, text) {
    if (label.get_text() === text) return;
    label.set_text(text);
    label.clutter_text.queue_relayout();
}

function createSplitTile(iconName, title, subtitle, active, onToggle, onExpand) {
    const wrapper = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-split-wrapper', x_expand: true, x_align: Clutter.ActorAlign.FILL });
    const tile = new St.BoxLayout({
        vertical: false,
        style_class: active ? 'caramos-cc-split-tile caramos-cc-tile-active' : 'caramos-cc-split-tile',
        x_expand: true,
        x_align: Clutter.ActorAlign.FILL,
    });

    const mainButton = new St.Button({ style_class: 'caramos-cc-split-main', reactive: true, can_focus: true, track_hover: true, x_expand: true, x_align: Clutter.ActorAlign.FILL });
    // Translators: "label: value" pair, e.g. a tile name and its state ("Power mode: Balanced") or a
    // network detail ("Gateway: 192.168.1.1").
    setAccessibleName(mainButton, _('%s: %s').format(title, subtitle));
    const row = new St.BoxLayout({ vertical: false, x_align: Clutter.ActorAlign.FILL, x_expand: true });
    const iconSlot = createTileIconSlot(iconName);
    row.add_child(iconSlot.slot);

    const labels = new St.BoxLayout({ vertical: true, y_align: Clutter.ActorAlign.CENTER, x_align: Clutter.ActorAlign.START, x_expand: true });
    const titleLabel = new St.Label({ text: title, style_class: 'caramos-cc-tile-title', x_align: Clutter.ActorAlign.START });
    const subtitleLabel = new St.Label({ text: subtitle, style_class: 'caramos-cc-tile-subtitle', x_align: Clutter.ActorAlign.START });
    titleLabel.clutter_text.set_ellipsize(Pango.EllipsizeMode.END);
    subtitleLabel.clutter_text.set_ellipsize(Pango.EllipsizeMode.END);
    labels.add_child(titleLabel);
    labels.add_child(subtitleLabel);
    row.add_child(labels);
    mainButton.set_child(row);
    mainButton.connect('clicked', onToggle);

    const arrowButton = new St.Button({ style_class: 'caramos-cc-split-arrow', reactive: true, can_focus: true, track_hover: true });
    setAccessibleName(arrowButton, _('Open details for %s').format(title));
    arrowButton.set_child(createIcon('pan-end-symbolic', 'caramos-cc-arrow-icon'));
    arrowButton.connect('clicked', onExpand);

    tile.add_child(mainButton);
    tile.add_child(arrowButton);
    wrapper.add_child(tile);

    return {
        actor: wrapper,
        tile,
        mainButton,
        arrowButton,
        titleLabel,
        subtitleLabel,
        icon: iconSlot.icon,
        iconSlot: iconSlot.slot,
        normalIconName: iconName,
        enabled: true,
    };
}

function createSimpleTile(iconName, title, subtitle, active, onClick) {
    const wrapper = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-split-wrapper', x_expand: true, x_align: Clutter.ActorAlign.FILL });
    const button = new St.Button({
        style_class: active ? 'caramos-cc-simple-tile caramos-cc-tile-active' : 'caramos-cc-simple-tile',
        reactive: true,
        can_focus: true,
        track_hover: true,
        x_expand: true,
        x_align: Clutter.ActorAlign.FILL,
    });
    setAccessibleName(button, _('%s: %s').format(title, subtitle));
    const row = new St.BoxLayout({ vertical: false, x_align: Clutter.ActorAlign.FILL, x_expand: true });
    const iconSlot = createTileIconSlot(iconName);
    row.add_child(iconSlot.slot);
    const labels = new St.BoxLayout({ vertical: true, y_align: Clutter.ActorAlign.CENTER, x_align: Clutter.ActorAlign.START, x_expand: true });
    const titleLabel = new St.Label({ text: title, style_class: 'caramos-cc-tile-title', x_align: Clutter.ActorAlign.START });
    const subtitleLabel = new St.Label({ text: subtitle, style_class: 'caramos-cc-tile-subtitle', x_align: Clutter.ActorAlign.START });
    titleLabel.clutter_text.set_ellipsize(Pango.EllipsizeMode.END);
    subtitleLabel.clutter_text.set_ellipsize(Pango.EllipsizeMode.END);
    labels.add_child(titleLabel);
    labels.add_child(subtitleLabel);
    row.add_child(labels);
    button.set_child(row);
    button.connect('clicked', onClick);
    wrapper.add_child(button);
    return {
        actor: wrapper,
        tile: button,
        button,
        titleLabel,
        subtitleLabel,
        icon: iconSlot.icon,
        iconSlot: iconSlot.slot,
        normalIconName: iconName,
        enabled: true,
    };
}

function createListRow(text, onClick) {
    const button = new St.Button({ style_class: 'caramos-cc-list-row', reactive: true, can_focus: true, track_hover: true, x_expand: true });
    button.set_child(new St.Label({ text, style_class: 'caramos-cc-list-label' }));
    if (onClick) button.connect('clicked', onClick);
    return button;
}

// Map a Wi‑Fi signal strength (0-100) to a symbolic network icon so the list
// looks like a real control centre instead of "NN%" text.
function wifiSignalIcon(signal, secure) {
    const s = parseInt(signal, 10);
    let level = 'weak';
    if (s >= 75) level = 'excellent';
    else if (s >= 55) level = 'good';
    else if (s >= 35) level = 'ok';
    return `network-wireless-signal-${level}${secure ? '-secure' : ''}-symbolic`;
}

// A rich list row: leading symbolic icon, label, optional trailing symbolic
// icon (e.g. a lock or a checkmark). Used by the Wi‑Fi / Bluetooth overlays.
function createIconRow(leadingIcon, text, trailingIcon, onClick) {
    const button = new St.Button({ style_class: 'caramos-cc-list-row', reactive: true, can_focus: true, track_hover: true, x_expand: true, x_align: Clutter.ActorAlign.FILL });
    setAccessibleName(button, text);
    const row = new St.BoxLayout({ vertical: false, x_expand: true, x_align: Clutter.ActorAlign.START });
    if (leadingIcon) row.add_child(createIcon(leadingIcon, 'caramos-cc-row-lead-icon'));
    const label = new St.Label({ text, style_class: 'caramos-cc-list-label', y_align: Clutter.ActorAlign.CENTER, x_align: Clutter.ActorAlign.START });
    label.clutter_text.set_ellipsize(Pango.EllipsizeMode.END);
    row.add_child(label);
    row.add_child(new St.Widget({ x_expand: true }));
    if (trailingIcon) row.add_child(createIcon(trailingIcon, 'caramos-cc-row-trail-icon'));
    button.set_child(row);
    if (onClick) button.connect('clicked', onClick);
    return button;
}

// Selectable rows own pointer/key activation so release events never close the parent popup.
function createPowerProfileRow(iconName, text, selected, onActivate) {
    const item = new PopupMenu.PopupBaseMenuItem({ activate: true, focusOnHover: false });
    item.actor.set_style_class_name('popup-menu-item caramos-cc-list-row');
    setAccessibleName(item.actor, text);
    const row = new St.BoxLayout({ vertical: false, x_expand: true, x_align: Clutter.ActorAlign.FILL });
    row.add_child(createIcon(iconName, 'caramos-cc-row-lead-icon'));
    const label = new St.Label({ text, style_class: 'caramos-cc-list-label', y_align: Clutter.ActorAlign.CENTER, x_align: Clutter.ActorAlign.START });
    label.clutter_text.set_ellipsize(Pango.EllipsizeMode.END);
    row.add_child(label);
    row.add_child(new St.Widget({ x_expand: true }));
    const marker = createIcon('object-select-symbolic', 'caramos-cc-row-trail-icon');
    marker.visible = !!selected;
    row.add_child(marker);
    item.addActor(row, { expand: true, span: -1 });
    item.connect('activate', () => {
        if (onActivate) onActivate();
    });
    item.activate = function (event) {
        this.emit('activate', event, true);
    };
    return item;
}

// A selectable row of the accent list: a dot of the colour, its name and the check mark of the current choice.
function createAccentRow(color, text, selected, onActivate) {
    const item = new PopupMenu.PopupBaseMenuItem({ activate: true, focusOnHover: false });
    item.actor.set_style_class_name('popup-menu-item caramos-cc-list-row');
    setAccessibleName(item.actor, text);
    const row = new St.BoxLayout({ vertical: false, x_expand: true, x_align: Clutter.ActorAlign.FILL });
    row.add_child(new St.Widget({ style_class: 'caramos-cc-accent-dot', style: `background-color: ${color};`,
        y_align: Clutter.ActorAlign.CENTER }));
    const label = new St.Label({ text, style_class: 'caramos-cc-list-label', y_align: Clutter.ActorAlign.CENTER, x_align: Clutter.ActorAlign.START });
    label.clutter_text.set_ellipsize(Pango.EllipsizeMode.END);
    row.add_child(label);
    row.add_child(new St.Widget({ x_expand: true }));
    const marker = createIcon('object-select-symbolic', 'caramos-cc-row-trail-icon');
    marker.visible = !!selected;
    row.add_child(marker);
    item.addActor(row, { expand: true, span: -1 });
    item.connect('activate', () => {
        if (onActivate) onActivate();
    });
    item.activate = function (event) {
        this.emit('activate', event, true);
    };
    return item;
}

// The preset accent colours as one row of round buttons, short enough for a 768-pixel-high screen; the current
// one has a ring and a check mark. Each button's accessible name is its colour.
function createAccentSwatches(choice, onPick) {
    const row = new St.BoxLayout({ vertical: false, style_class: 'caramos-cc-accent-swatches', x_expand: true,
        x_align: Clutter.ActorAlign.CENTER });
    ACCENTS.forEach(accent => {
        const selected = accent.key === choice;
        const button = new St.Button({
            style_class: selected ? 'caramos-cc-accent-swatch caramos-cc-accent-swatch-selected' : 'caramos-cc-accent-swatch',
            style: `background-color: ${accent.color};`,
            reactive: true,
            can_focus: true,
            track_hover: true,
        });
        setAccessibleName(button, accentName(accent.key));
        if (selected) button.set_child(createIcon('object-select-symbolic', 'caramos-cc-accent-swatch-check'));
        button.connect('clicked', () => onPick(accent.key));
        row.add_child(button);
    });
    return row;
}

// The volume step: a label and one small button per step, the current one marked.
function createStepChooser(current, onPick) {
    const row = new St.BoxLayout({ vertical: false, style_class: 'caramos-cc-step-row', x_expand: true });
    row.add_child(new St.Label({ text: _('Volume step'), style_class: 'caramos-cc-list-label caramos-cc-step-label',
        y_align: Clutter.ActorAlign.CENTER, x_expand: true }));
    VOLUME_STEPS.forEach(step => {
        const selected = step === current;
        const button = new St.Button({
            label: `${step}%`,
            style_class: selected ? 'caramos-cc-step caramos-cc-step-selected' : 'caramos-cc-step',
            reactive: true,
            can_focus: true,
            track_hover: true,
        });
        setAccessibleName(button, _('Volume step: %d%%').format(step));
        button.connect('clicked', () => onPick(step));
        row.add_child(button);
    });
    return row;
}

// Audio rows own pointer/key activation so release events never reach the parent popup.
function createAudioDeviceRow(iconName, text, selected, onClick) {
    const item = new PopupMenu.PopupBaseMenuItem({ activate: true, focusOnHover: false });
    item.actor.set_style_class_name('popup-menu-item caramos-cc-list-row caramos-cc-audio-device-row');
    setAccessibleName(item.actor, text);
    const row = new St.BoxLayout({ vertical: false, x_expand: true, x_align: Clutter.ActorAlign.FILL });
    row.add_child(createIcon(iconName, 'caramos-cc-row-lead-icon'));
    const label = new St.Label({ text, style_class: 'caramos-cc-list-label', y_align: Clutter.ActorAlign.CENTER, x_align: Clutter.ActorAlign.START });
    label.clutter_text.set_ellipsize(Pango.EllipsizeMode.END);
    row.add_child(label);
    row.add_child(new St.Widget({ x_expand: true }));
    const marker = createIcon('object-select-symbolic', 'caramos-cc-row-trail-icon');
    marker.visible = !!selected;
    row.add_child(marker);
    item.addActor(row, { expand: true, span: -1 });
    item.connect('activate', () => {
        if (onClick) onClick();
    });
    item.activate = function (event) {
        this.emit('activate', event, true);
    };
    return item;
}


class CaramOSControlCenterApplet extends Applet.IconApplet {
    constructor(metadata, orientation, panelHeight, instanceId) {
        super(orientation, panelHeight, instanceId);
        this.set_applet_tooltip(_('CaramOS Control Center'));
        this.actor.add_style_class_name('caramos-cc-panel-button');

        this._volumeNorm = 65536;
        this._volumeMax = this._volumeNorm;
        this._output = null;
        this._input = null;
        this._outputVolumeChangedId = 0;
        this._inputVolumeChangedId = 0;
        this._outputMutedChangedId = 0;
        this._inputMutedChangedId = 0;
        this._streams = [];
        this._recordingAppsNum = 0;
        this._outputVolumeApplyId = 0;
        this._inputVolumeApplyId = 0;
        this._outputVolumePending = null;
        this._inputVolumePending = null;
        this._audioSliderDragging = { output: false, input: false };
        this._audioSyncId = 0;
        this._updatingSliders = false;
        this._brightnessProxy = null;
        this._brightnessSignalId = 0;
        this._brightnessReady = false;
        this._brightnessRequestGeneration = 0;
        this._brightnessWriteGeneration = 0;
        this._brightnessSliderDragging = false;
        this._brightnessPending = null;
        this._brightnessApplyId = 0;
        this._brightnessSyncId = 0;
        this._brightnessInFlight = false;
        this._powerMenuVisible = false;
        this._bluetoothPowered = null;
        this._bluetoothSignalId = 0;
        this._bluetoothRefreshId = 0;
        this._bluetoothRenderSignature = '';
        this._wifiRefreshId = 0;
        this._wifiRenderSignature = '';
        this._inlineCloseButton = null;
        this._bluezBackend = new BluezBackend(state => this._onBluezStateChanged(state));
        this._bluezState = this._bluezBackend.snapshot();
        this._networkBackend = new NetworkManagerBackend(state => this._onNetworkStateChanged(state));
        this._networkState = null;
        this._wifiBackend = new NetworkManagerWifiBackend(state => this._onWifiStateChanged(state));
        this._wifiState = this._wifiBackend.snapshot();
        this._wifiPendingTarget = null;
        this._powerBackend = null;
        this._powerState = { available: false, devices: [], battery: null, onBattery: false };
        this._powerProfilesBackend = null;
        this._powerProfilesState = {
            available: false,
            loading: true,
            profiles: [],
            activeProfile: '',
            performanceDegraded: '',
            pendingProfile: '',
            error: '',
        };
        this._sessionBackend = null;
        this._sessionState = { available: false, pending: false, error: '' };
        this._audioDevices = { output: [], input: [] };
        this._activeAudioDeviceIds = { output: -1, input: -1 };
        this._audioDeviceRefreshIds = { output: 0, input: 0 };
        this._audioPointerSelection = { output: false, input: false };
        this._audioPointerDeviceIds = { output: -1, input: -1 };
        this._vpnState = { available: false, loading: false, profiles: [], error: '' };
        this._vpnActionPending = false;
        this._vpnRefreshId = 0;
        this._vpnPeriodicRefreshId = 0;
        this._vpnQueryGeneration = 0;
        this._vpnQueryInFlight = false;
        this._vpnRefreshQueued = false;
        this._vpnInitialized = false;
        this._oneShotIds = [];
        this._inlineAnimationGeneration = 0;
        this._removed = false;
        this._focusOpener = null;
        this._inlineFocusTarget = null;
        this._reducedMotion = false;
        this._themeSettings = null;
        this._themeSettingsSignalId = 0;
        this._cinnamonThemeSettings = null;
        this._cinnamonThemeSignalId = 0;
        this._portalSettings = null;
        this._portalSignalId = 0;
        this._appearanceStyles = [];
        this._appearancePending = null;
        this._lastAppearanceDark = null;
        this._wallpaperModeId = 0;
        this._accentSettings = optionalSettings(ACCENT_SCHEMA);
        this._accentSignalId = 0;
        if (this._accentSettings) {
            this._accentSignalId = this._accentSettings.connect('changed', (_settings, key) => {
                if (key === ACCENT_KEY || key === ACCENT_CUSTOM_KEY) this._onAccentChanged();
                if (key === VOLUME_STEP_KEY) this._syncVolumeKeys(false);
            });
        }
        this._mediaKeySettings = optionalSettings(MEDIA_KEYS_SCHEMA);
        this._volumeKeysTaken = false;
        this._scrollDelta = 0;
        this.actor.connect('scroll-event', (_actor, event) => this._onPanelScroll(event));
        this._notificationSettings = optionalSettings(NOTIFICATIONS_SCHEMA);
        this._notificationSignalId = 0;
        if (this._notificationSettings) {
            this._notificationSignalId = this._notificationSettings.connect(`changed::${NOTIFICATIONS_KEY}`,
                () => this._refreshDoNotDisturbTile());
        }
        this._ddcRows = new Map();
        this._ddcWrites = new Map();
        this._ddcBuses = '';
        this._ddcListing = false;
        this._customAccentPath = null;
        this._customAccentTheme = null;
        this._customAccentClass = null;
        // Cinnamon builds a new theme when the user changes it: the custom colour's stylesheet goes into that one.
        this._themeContext = St.ThemeContext.get_for_stage(global.stage);
        this._themeContextSignalId = this._themeContext.connect('changed', () => {
            this._applyAccentClass();
            this._warmMenuSoon();
        });
        // A new class on Main.uiGroup (CaramOS Looks' look-N, the light or dark one) styles every closed popup again.
        this._uiGroupStyleSignalId = Main.uiGroup.connect('notify::style-class', () => this._warmMenuSoon());
        try {
            this._themeSettings = Gio.Settings.new('org.cinnamon.desktop.interface');
            this._themeSettingsSignalId = this._themeSettings.connect('changed', (_settings, key) => {
                this._reducedMotion = !this._themeSettings.get_boolean('enable-animations');
                if (APPEARANCE_THEME_KEYS.indexOf(key) !== -1) this._onAppearanceChanged();
                else this._updateThemeClasses();
            });
            this._reducedMotion = !this._themeSettings.get_boolean('enable-animations');
        } catch (e) {
            global.logError(e);
        }
        try {
            this._cinnamonThemeSettings = optionalSettings(CINNAMON_THEME_SCHEMA);
            if (this._cinnamonThemeSettings) {
                this._cinnamonThemeSignalId = this._cinnamonThemeSettings.connect('changed::name', () => this._onAppearanceChanged());
            }
            this._portalSettings = optionalSettings(PORTAL_SCHEMA);
            if (this._portalSettings) {
                this._portalSignalId = this._portalSettings.connect('changed::color-scheme', () => this._onAppearanceChanged());
            }
        } catch (e) {
            global.logError(e);
        }
        this._appearanceStyles = loadAppearanceStyles();
        this._backgroundSettings = optionalSettings(BACKGROUND_SCHEMA);
        this._gnomeBackgroundSettings = optionalSettings(GNOME_BACKGROUND_SCHEMA);
        this._slideshowSettings = optionalSettings(SLIDESHOW_SCHEMA);
        // Only mode changes seen during the session move the wallpaper, never the state at login.
        this._lastAppearanceDark = appearanceIsDark(this._appearanceStyles, this._currentAppearance());
        this._trayAppearance = this._currentAppearance();

        this._nightLightSettings = null;
        try {
            this._nightLightSettings = Gio.Settings.new(NIGHT_LIGHT_SCHEMA);
        } catch (e) {
            global.logError(e);
        }

        this._control = null;
        this._controlSignalIds = [];
        this._audioAvailable = false;
        try {
            if (!Cvc || !Cvc.MixerControl) throw new Error('Cvc.MixerControl is unavailable');
            this._control = new Cvc.MixerControl({ name: 'CaramOS Control Center' });
            this._controlSignalIds.push(this._control.connect('state-changed', () => this._onMixerStateChanged()));
            this._controlSignalIds.push(this._control.connect('active-output-update', (_control, id) => this._onAudioDeviceUpdate('output', id)));
            this._controlSignalIds.push(this._control.connect('active-input-update', (_control, id) => this._onAudioDeviceUpdate('input', id)));
            this._controlSignalIds.push(this._control.connect('output-added', (_control, id) => this._onAudioDeviceAdded('output', id)));
            this._controlSignalIds.push(this._control.connect('output-removed', (_control, id) => this._onAudioDeviceRemoved('output', id)));
            this._controlSignalIds.push(this._control.connect('input-added', (_control, id) => this._onAudioDeviceAdded('input', id)));
            this._controlSignalIds.push(this._control.connect('input-removed', (_control, id) => this._onAudioDeviceRemoved('input', id)));
            this._controlSignalIds.push(this._control.connect('stream-added', (...args) => this._onStreamAdded(...args)));
            this._controlSignalIds.push(this._control.connect('stream-removed', (...args) => this._onStreamRemoved(...args)));
            this._volumeNorm = this._control.get_vol_max_norm();
            this._volumeMax = this._volumeNorm;
            this._audioAvailable = true;
        } catch (e) {
            global.logError(e);
        }

        this.menuManager = new PopupMenu.PopupMenuManager(this);
        this.menu = new Applet.AppletPopupMenu(this, orientation);
        this.menu.actor.add_style_class_name('caramos-cc-popup');
        if (this.menu.box) this.menu.box.add_style_class_name('caramos-cc-popup-box');
        this.menu._calculatePosition = () => this._calculateMenuPosition();
        // When the popup opens, Cinnamon's menu manager gives key focus to the whole popup, and the applet then
        // moves it to the first control. St restyles every actor of the popup each time the popup itself gains or
        // loses focus (:focus), about 20 ms per move on a 2016 laptop (HD 520), all before the first frame. So the
        // manager's focus goes straight to the first control. Any other call focuses the popup as before.
        this.menu.actor.grab_key_focus = () => {
            if (this._focusFirstOnOpen) {
                this._focusFirstOnOpen = false;
                const first = this._focusableControls(this._container)[0];
                if (first) {
                    try {
                        first.grab_key_focus();
                        return;
                    } catch (e) { /* toolkit version */ }
                }
            }
            Clutter.Actor.prototype.grab_key_focus.call(this.menu.actor);
        };
        this.menu.connect('open-state-changed', (_menu, open) => {
            ccDebug('parent-open-state', {
                open,
                menuOpen: this.menu.isOpen,
                kind: this._expandedKind,
                inlineVisible: !!(this._expandedPanel && this._expandedPanel.visible),
                focus: ccActorDebug(global.stage.key_focus),
            });
            if (open) {
                this._focusOpener = global.stage.get_key_focus();
                this._focusFirstOnOpen = true;   // for the menu manager's focus, which comes right after this
                this._alignMenuToRightEdge();
                this._addOneShot(1, () => {
                    this._focusFirstOnOpen = false;
                    this._focusFirstControl(this._container);
                });
                this._afterOpenAnimation();
            } else {
                this._focusFirstOnOpen = false;
                this._restoreFocus();
            }
        });
        this.menu.actor.connect('key-press-event', (_actor, event) => this._onMenuKeyPress(event));
        this.menuManager.addMenu(this.menu);
        this._installMenuDebug();

        this._buildPanelIndicator();
        this._buildMenu();
        this._updateThemeClasses();
        this._powerBackend = new PowerBackend(state => this._onPowerStateChanged(state));
        this._powerState = this._powerBackend.snapshot();
        this._powerProfilesBackend = new PowerProfilesBackend(state => this._onPowerProfilesStateChanged(state));
        this._powerProfilesState = this._powerProfilesBackend.snapshot();
        this._onPowerProfilesStateChanged(this._powerProfilesState);
        this._sessionBackend = new SessionBackend(state => this._onSessionStateChanged(state));
        this._sessionState = this._sessionBackend.snapshot();
        if (this._control) this._control.open();
        this._initBrightness();
        this._monitorsChangedId = Main.layoutManager.connect('monitors-changed', () => { this._ddcAskedAt = 0; });
        this._watchBluetoothStatus();
        this._refresh();
        this._refreshVpnState(true);
        this._refreshId = Mainloop.timeout_add_seconds(REFRESH_SECONDS, () => {
            this._refresh();
            return true;
        });
        // The VPN tile is only in the menu and NetworkManager changes refresh it: while the menu is
        // closed, do not run nmcli twice every 15 s.
        this._vpnPeriodicRefreshId = Mainloop.timeout_add_seconds(REFRESH_SECONDS, () => {
            if (this.menu.isOpen) this._refreshVpnState();
            return true;
        });
        this._warmMenuSoon();
    }

    // The first opening after the applet loads (at login, and at every change of look in CaramOS Looks) took 120 to
    // 220 ms on a 2016 laptop (HD 520), later ones 20 to 45: Cinnamon maps the popup's 150 widgets for the first time,
    // loads their icons, and styles them all again for the popup's size limit (setMaxHeight's inline style) and for
    // :focus. Styling the hidden popup alone does not help: mapping styles it again. So the popup is shown once,
    // fully transparent, and hidden again in the same turn of the main loop, while Cinnamon has nothing else to do;
    // nothing is painted in between, so nothing shows on the screen. It first goes below the bar, where opening puts
    // it: a new popup is the last actor of Main.uiGroup, so St gives it :last-child, and the next applet that loads
    // (the calendar after this one at login) takes that away and the whole popup is styled again.
    _warmMenuSoon() {
        if (this._warmMenuId) return;
        this._warmMenuId = GLib.idle_add(GLib.PRIORITY_LOW, () => {
            this._warmMenuId = 0;
            const actor = this.menu && this.menu.actor;
            if (this._removed || !actor || this.menu.isOpen || actor.visible || !actor.get_stage()) {
                return GLib.SOURCE_REMOVE;
            }
            const opacity = actor.opacity;
            try {
                const panel = this.menu.getPanel();
                if (panel && panel.get_parent() === Main.uiGroup) Main.uiGroup.set_child_below_sibling(actor, panel);
                this.menu.setMaxHeight();
                actor.opacity = 0;
                actor.show();
                const first = this._focusableControls(this._container)[0];
                [actor, first].forEach(a => a && a.add_style_pseudo_class('focus'));
                [actor, first].forEach(a => a && a.remove_style_pseudo_class('focus'));
                actor.get_preferred_size();
            } catch (e) {
                global.logError(e);
            }
            actor.hide();
            actor.opacity = opacity;
            return GLib.SOURCE_REMOVE;
        });
    }

    _installMenuDebug() {
        if (this._menuDebugInstalled || !GLib.file_test(DEBUG_MARKER, GLib.FileTest.EXISTS)) return;
        this._menuDebugInstalled = true;

        const wrap = (name, topic, beforeFields) => {
            const original = this.menuManager[name];
            if (typeof original !== 'function') {
                ccDebug('manager-wrap-skip', { name });
                return;
            }
            this.menuManager[name] = (...args) => {
                const wasOpen = !!this.menu.isOpen;
                ccDebug(`${topic}-before`, beforeFields ? beforeFields(args) : { menuOpen: wasOpen });
                const result = original.apply(this.menuManager, args);
                ccDebug(`${topic}-after`, { menuOpen: this.menu.isOpen, closed: wasOpen && !this.menu.isOpen, result });
                return result;
            };
        };

        wrap('_onEventCapture', 'manager-capture', args => ({
            ...ccEventDebug(args[1]),
            menuOpen: this.menu.isOpen,
            kind: this._expandedKind,
            focus: ccActorDebug(global.stage.key_focus),
        }));
        wrap('_onKeyFocusChanged', 'manager-focus', () => ({
            menuOpen: this.menu.isOpen,
            kind: this._expandedKind,
            focus: ccActorDebug(global.stage.key_focus),
        }));
        wrap('_closeMenu', 'manager-close', () => ({
            menuOpen: this.menu.isOpen,
            kind: this._expandedKind,
            focus: ccActorDebug(global.stage.key_focus),
        }));
    }

    on_applet_removed_from_panel() {
        this._removed = true;
        if (this._warmMenuId) {
            GLib.source_remove(this._warmMenuId);
            this._warmMenuId = 0;
        }
        this._vpnQueryGeneration++;
        this._brightnessRequestGeneration++;
        if (this._refreshId) {
            Mainloop.source_remove(this._refreshId);
            this._refreshId = 0;
        }
        if (this._vpnPeriodicRefreshId) {
            Mainloop.source_remove(this._vpnPeriodicRefreshId);
            this._vpnPeriodicRefreshId = 0;
        }
        if (this._monitorsChangedId) {
            Main.layoutManager.disconnect(this._monitorsChangedId);
            this._monitorsChangedId = 0;
        }
        if (this._bluetoothSignalId) {
            Gio.DBus.session.signal_unsubscribe(this._bluetoothSignalId);
            this._bluetoothSignalId = 0;
        }
        if (this._networkBackend) {
            this._networkBackend.dispose();
            this._networkBackend = null;
        }
        if (this._wifiBackend) {
            this._wifiBackend.dispose();
            this._wifiBackend = null;
        }
        if (this._powerBackend) {
            this._powerBackend.dispose();
            this._powerBackend = null;
        }
        if (this._powerProfilesBackend) {
            this._powerProfilesBackend.dispose();
            this._powerProfilesBackend = null;
        }
        if (this._themeSettings && this._themeSettingsSignalId) {
            try { this._themeSettings.disconnect(this._themeSettingsSignalId); } catch (e) { /* disposed */ }
        }
        this._themeSettingsSignalId = 0;
        this._themeSettings = null;
        if (this._volumeKeysTaken) this._releaseVolumeKeys();
        if (this._notificationSettings && this._notificationSignalId) {
            try { this._notificationSettings.disconnect(this._notificationSignalId); } catch (e) { /* disposed */ }
        }
        this._notificationSignalId = 0;
        if (this._accentSettings && this._accentSignalId) {
            try { this._accentSettings.disconnect(this._accentSignalId); } catch (e) { /* disposed */ }
        }
        this._accentSignalId = 0;
        this._accentSettings = null;
        if (this._themeContext && this._themeContextSignalId) {
            try { this._themeContext.disconnect(this._themeContextSignalId); } catch (e) { /* disposed */ }
        }
        this._themeContextSignalId = 0;
        if (this._uiGroupStyleSignalId) Main.uiGroup.disconnect(this._uiGroupStyleSignalId);
        this._uiGroupStyleSignalId = 0;
        this._themeContext = null;
        this._unloadCustomAccent();
        if (this._cinnamonThemeSettings && this._cinnamonThemeSignalId) {
            try { this._cinnamonThemeSettings.disconnect(this._cinnamonThemeSignalId); } catch (e) { /* disposed */ }
        }
        this._cinnamonThemeSignalId = 0;
        this._cinnamonThemeSettings = null;
        if (this._portalSettings && this._portalSignalId) {
            try { this._portalSettings.disconnect(this._portalSignalId); } catch (e) { /* disposed */ }
        }
        this._portalSignalId = 0;
        this._portalSettings = null;
        if (this._sessionBackend) {
            this._sessionBackend.dispose();
            this._sessionBackend = null;
        }
        if (this._bluezBackend) {
            const state = this._bluezBackend.snapshot();
            if (state && state.adapter && state.adapter.discovering) this._bluezBackend.stopDiscovery();
            this._bluezBackend.dispose();
            this._bluezBackend = null;
        }
        if (this._output && this._outputVolumeChangedId) this._output.disconnect(this._outputVolumeChangedId);
        if (this._output && this._outputMutedChangedId) this._output.disconnect(this._outputMutedChangedId);
        if (this._input && this._inputVolumeChangedId) this._input.disconnect(this._inputVolumeChangedId);
        if (this._input && this._inputMutedChangedId) this._input.disconnect(this._inputMutedChangedId);
        this._outputVolumeChangedId = 0;
        this._outputMutedChangedId = 0;
        this._inputVolumeChangedId = 0;
        this._inputMutedChangedId = 0;
        this._output = null;
        this._input = null;
        if (this._control) {
            this._controlSignalIds.forEach(id => {
                try { this._control.disconnect(id); } catch (e) { /* disposed */ }
            });
            this._controlSignalIds = [];
            try { this._control.close(); } catch (e) { global.logError(e); }
            this._control = null;
        }
        if (this._brightnessProxy && this._brightnessSignalId) {
            try { this._brightnessProxy.disconnectSignal(this._brightnessSignalId); } catch (e) { /* disposed */ }
        }
        this._brightnessSignalId = 0;
        this._brightnessProxy = null;
        this._brightnessReady = false;
        if (this._outputVolumeApplyId) Mainloop.source_remove(this._outputVolumeApplyId);
        if (this._inputVolumeApplyId) Mainloop.source_remove(this._inputVolumeApplyId);
        if (this._audioSyncId) Mainloop.source_remove(this._audioSyncId);
        if (this._brightnessApplyId) Mainloop.source_remove(this._brightnessApplyId);
        if (this._brightnessSyncId) Mainloop.source_remove(this._brightnessSyncId);
        if (this._bluetoothRefreshId) Mainloop.source_remove(this._bluetoothRefreshId);
        if (this._wifiRefreshId) Mainloop.source_remove(this._wifiRefreshId);
        if (this._wallpaperModeId) Mainloop.source_remove(this._wallpaperModeId);
        Object.keys(this._audioDeviceRefreshIds).forEach(type => {
            if (this._audioDeviceRefreshIds[type]) Mainloop.source_remove(this._audioDeviceRefreshIds[type]);
            this._audioDeviceRefreshIds[type] = 0;
        });
        if (this._menuAlignId) Mainloop.source_remove(this._menuAlignId);
        if (this._afterOpenId) Mainloop.source_remove(this._afterOpenId);
        this._afterOpenId = 0;
        if (this._vpnRefreshId) Mainloop.source_remove(this._vpnRefreshId);
        this._oneShotIds.forEach(id => Mainloop.source_remove(id));
        this._oneShotIds = [];
        this._outputVolumeApplyId = 0;
        this._inputVolumeApplyId = 0;
        this._audioSyncId = 0;
        this._brightnessApplyId = 0;
        this._brightnessSyncId = 0;
        this._brightnessPending = null;
        this._brightnessInFlight = false;
        this._bluetoothRefreshId = 0;
        this._wifiRefreshId = 0;
        this._wallpaperModeId = 0;
        this._inlineCloseButton = null;
        this._menuAlignId = 0;
        this._inlineFocusTarget = null;
        this._vpnRefreshId = 0;
        [this._wifiTile, this._bluetoothTile, this._powerModeTile, this._darkModeTile, this._nightLightTile].forEach(tile => {
            if (tile) this._setTileLoading(tile, false);
        });
        this._destroyLeftovers();
    }

    // Cinnamon (6.6) takes a removed or reloaded applet off its bar and nothing more: its menus stay in Main.uiGroup,
    // and its actor, whose tooltip has a handler on the stage, keeps the whole old applet. CaramOS Looks reloads applets
    // on every change of look: about 2 MB each time. The menus go here; the actor once Cinnamon has taken it off the bar.
    _destroyLeftovers() {
        [this.menu, this._applet_context_menu].forEach(menu => {
            try {
                if (!menu || !menu.actor || menu.actor.get_parent() !== Main.uiGroup) return;  // gone already
                if (menu.isOpen) menu.close(false);
                menu.destroy();
            } catch (e) {
                global.logError(e);
            }
        });
        let gone = false;
        this.actor.connect('destroy', () => { gone = true; });
        GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
            if (!gone && !this.actor.get_parent()) this.actor.destroy();
            return GLib.SOURCE_REMOVE;
        });
    }

    _addOneShot(delayMs, callback) {
        const id = Mainloop.timeout_add(delayMs, () => {
            const index = this._oneShotIds.indexOf(id);
            if (index !== -1) this._oneShotIds.splice(index, 1);
            if (this._removed) return false;
            callback();
            return false;
        });
        this._oneShotIds.push(id);
        return id;
    }

    on_applet_clicked() {
        ccDebug('applet-click', { menuOpen: this.menu.isOpen, kind: this._expandedKind });
        this._closeSubmenus();
        ccDebug('menu-toggle-explicit', { menuOpen: this.menu.isOpen });
        this.menu.toggle();
        this._addOneShot(1, () => this._alignMenuToRightEdge());
    }

    // The popup shows what it knew when it closed, and fades in at once. What may have changed since (tiles,
    // VPN profiles, external monitors) is read once the opening animation is over: the nmcli and ddcutil runs
    // start a process each (about 11 ms of Cinnamon's time on a 2016 laptop), and a refresh can change the
    // popup's size, which would restart its layout in the middle of the animation.
    _afterOpenAnimation() {
        if (this._afterOpenId) Mainloop.source_remove(this._afterOpenId);
        const animationMs = (Main.wm && Main.wm.MENU_ANIMATION_TIME) || 150;
        this._afterOpenId = Mainloop.timeout_add(animationMs + 30, () => {
            this._afterOpenId = 0;
            if (this._removed || !this.menu || !this.menu.isOpen) return false;
            this._refresh();
            if (this._askedLongAgo(this._vpnAskedAt)) this._refreshVpnState();
            if (this._askedLongAgo(this._ddcAskedAt)) this._refreshDdc();
            // CaramOS Looks may have changed the look since (no setting tells this applet).
            this._refreshLookTile();
            this._refreshAppearanceTile();
            this._alignMenuToRightEdge();
            return false;
        });
    }

    // True when `askedAt` (GLib.get_monotonic_time()) is unset or OPEN_REFRESH_AGE_US old. NetworkManager's signals
    // and the 15 s poll while the popup is open still refresh the VPN tile; a change of monitors resets _ddcAskedAt.
    _askedLongAgo(askedAt) {
        return !askedAt || GLib.get_monotonic_time() - askedAt > OPEN_REFRESH_AGE_US;
    }

    _alignMenuToRightEdge() {
        if (!this.menu || !this.menu.actor || !this.menu.isOpen) return;

        this._positionMenuSurface();
        this._addOneShot(1, () => this._positionMenuSurface());
        if (this._menuAlignId) Mainloop.source_remove(this._menuAlignId);
        this._menuAlignTicks = 0;
        this._menuAlignId = Mainloop.timeout_add(80, () => {
            if (!this.menu || !this.menu.isOpen || this._menuAlignTicks >= 12) {
                this._menuAlignId = 0;
                return false;
            }
            this._menuAlignTicks++;
            this._positionMenuSurface();
            return true;
        });
    }

    _positionMenuSurface() {
        try {
            if (!this.menu || !this.menu.actor || !this.menu.isOpen) return;
            const [x, y] = this._calculateMenuPosition();
            this.menu.actor.set_position(x, y);
        } catch (e) {
            global.logError(e);
        }
    }

    _calculateMenuPosition() {
        const actor = this.menu.actor;
        if (!actor.visible && this.menu.box) this.menu.box.show();

        const [minWidth, minHeight, natWidth, natHeight] = actor.get_preferred_size();
        let monitor = Main.layoutManager.primaryMonitor;
        if (this.actor && Main.layoutManager.findMonitorForActor) {
            monitor = Main.layoutManager.findMonitorForActor(this.actor) || monitor;
        }
        if (!monitor) return [actor.x, actor.y];

        let x1 = monitor.x;
        let x2 = monitor.x + monitor.width;
        let y1 = monitor.y;
        let y2 = monitor.y + monitor.height;
        if (Main.panelManager && Main.panelManager.getPanelsInMonitor && monitor.index !== undefined) {
            const panels = Main.panelManager.getPanelsInMonitor(monitor.index);
            panels.forEach(panel => {
                if (!panel.getIsVisible || !panel.getIsVisible()) return;
                switch (panel.panelPosition) {
                    case 0:
                        y1 += panel.actor.height;
                        break;
                    case 1:
                        y2 -= panel.actor.height;
                        break;
                    case 2:
                        x1 += panel.actor.width;
                        break;
                    case 3:
                        x2 -= panel.actor.width;
                        break;
                }
            });
        }

        const sourceBox = this.actor.get_transformed_position ? this.actor.get_transformed_position() : [x2, y2];
        const sourceY = sourceBox[1] || y2;
        const menuWidth = natWidth || actor.width || minWidth;
        const menuHeight = natHeight || actor.height || minHeight;
        const x = Math.max(x1, x2 - menuWidth - POPUP_EDGE_MARGIN);
        const y = Math.max(y1, Math.min(sourceY - menuHeight, y2 - menuHeight));
        return [Math.round(x), Math.round(y)];
    }

    _buildPanelIndicator() {
        const box = new St.BoxLayout({ vertical: false, style_class: 'caramos-cc-indicator' });
        // A crossed bell while Do not disturb is on, so hidden notifications are not a surprise.
        this._panelQuietIcon = createIcon('notifications-disabled-symbolic', 'caramos-cc-panel-icon');
        this._panelQuietIcon.gicon = Gio.ThemedIcon.new_from_names(['notifications-disabled-symbolic',
            'preferences-system-notifications-symbolic']);
        this._panelQuietIcon.hide();
        this._panelNetworkIcon = createIcon('network-wireless-symbolic', 'caramos-cc-panel-icon');
        this._panelVpnIcon = createIcon('network-vpn-symbolic', 'caramos-cc-panel-icon');
        this._panelMicIcon = createIcon('microphone-sensitivity-high-symbolic', 'caramos-cc-panel-icon');
        this._panelVolumeIcon = createIcon('audio-volume-high-symbolic', 'caramos-cc-panel-icon');
        this._panelBatteryIcon = createIcon('battery-full-symbolic', 'caramos-cc-panel-icon');
        this._panelBatteryLabel = new St.Label({
            text: '--%',
            style_class: 'caramos-cc-panel-battery',
            y_align: Clutter.ActorAlign.CENTER,
        });

        box.add_child(this._panelQuietIcon);
        box.add_child(this._panelNetworkIcon);
        box.add_child(this._panelVpnIcon);
        box.add_child(this._panelMicIcon);
        box.add_child(this._panelVolumeIcon);
        // The percentage stays close to its battery, nearer than the icons are to each other.
        this._panelBattery = new St.BoxLayout({ vertical: false, style_class: 'caramos-cc-panel-battery-box' });
        this._panelBattery.add_child(this._panelBatteryIcon);
        this._panelBattery.add_child(this._panelBatteryLabel);
        box.add_child(this._panelBattery);
        // These icons stand in for the applet icon. The empty icon box would still add the applet box's
        // spacing on the left, so the panel button would be wider on that side.
        this._applet_icon_box.hide();
        this.actor.add_child(box);
    }

    _buildMenu() {
        this.menu.removeAll();
        const section = new PopupMenu.PopupMenuSection();

        // Stack: main content + modal layer. Wi‑Fi/Bluetooth lists are inline
        // expansions inside the panel; modal overlay is only for dialogs.
        const root = new St.Widget({ layout_manager: new Clutter.BinLayout(), x_expand: true, y_expand: true });

        const container = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-container', x_expand: true, y_expand: true });

        const header = new St.BoxLayout({ vertical: false, style_class: 'caramos-cc-header' });
        this._batteryPill = createHeaderPill('battery-full-symbolic', '--%', () => spawnAllowed('powerSettings'));
        header.add_child(this._batteryPill);
        header.add_child(new St.Widget({ x_expand: true }));
        header.add_child(createRoundButton('camera-photo-symbolic', 'screenshot', null, _('Take a screenshot')));
        header.add_child(createRoundButton('preferences-system-symbolic', 'settings', null, _('Open system settings')));
        header.add_child(createRoundButton('system-lock-screen-symbolic', 'lock', null, _('Lock screen')));
        header.add_child(createRoundButton('system-shutdown-symbolic', null, () => this._openPowerOverlay(), _('Open power menu')));
        this._header = header;
        container.add_child(header);

        this._volumeRow = createSliderRow('audio-volume-high-symbolic', _('Volume'), 50, value => {
            if (!this._updatingSliders) this._setStreamVolume(this._output, value);
        }, () => this._toggleStreamMute(this._output), dragging => this._setAudioSliderDragging('output', dragging),
        () => this._openAudioOverlay('output'));
        this._volumeRow.detailsButton.connect('button-press-event', () => {
            this._audioPointerSelection.output = true;
            return Clutter.EVENT_PROPAGATE;
        });
        // Translators: screen-reader name of the microphone volume slider; a short form is fine.
        this._micRow = createSliderRow('microphone-sensitivity-high-symbolic', _('Microphone'), 50, value => {
            if (!this._updatingSliders) this._setStreamVolume(this._input, value);
        }, () => this._toggleStreamMute(this._input), dragging => this._setAudioSliderDragging('input', dragging),
        () => this._openAudioOverlay('input'));
        this._micRow.detailsButton.connect('button-press-event', () => {
            this._audioPointerSelection.input = true;
            return Clutter.EVENT_PROPAGATE;
        });
        this._volumeRow.detailsButton.connect('key-press-event', () => {
            this._audioPointerSelection.output = false;
            return Clutter.EVENT_PROPAGATE;
        });
        this._micRow.detailsButton.connect('key-press-event', () => {
            this._audioPointerSelection.input = false;
            return Clutter.EVENT_PROPAGATE;
        });
        this._brightnessRow = createSliderRow(
            'display-brightness-symbolic',
            _('Brightness'),
            50,
            value => {
                if (!this._updatingSliders) this._setBrightness(value);
            },
            null,
            dragging => this._setBrightnessSliderDragging(dragging)
        );
        this._brightnessRow.actor.hide();

        this._audioOutputGroup = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-audio-group', x_expand: true });
        this._audioOutputGroup.add_child(this._volumeRow.actor);
        container.add_child(this._audioOutputGroup);

        this._audioInputGroup = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-audio-group', x_expand: true });
        this._audioInputGroup.add_child(this._micRow.actor);
        container.add_child(this._audioInputGroup);
        container.add_child(this._brightnessRow.actor);
        this._ddcGroup = new St.BoxLayout({ vertical: true, x_expand: true });
        container.add_child(this._ddcGroup);

        this._ethernetTile = createSplitTile('network-wired-symbolic', _('Wired network'), _('Checking…'), false, () => this._openSettings('networkSettings'), () => this._openEthernetOverlay());
        this._wifiTile = createSplitTile('network-wireless-symbolic', _('Wi‑Fi'), _('Checking…'), true, () => this._toggleWifi(), () => this._openWifiOverlay());
        this._networkRow = new St.BoxLayout({ vertical: false, style_class: 'caramos-cc-grid-row', x_expand: true, x_align: Clutter.ActorAlign.FILL });
        this._networkRow.add_child(this._ethernetTile.actor);
        this._networkRow.add_child(this._wifiTile.actor);

        this._vpnTile = createSplitTile('network-vpn-symbolic', _('VPN'), _('Not connected'), false, () => this._toggleVpn(), () => this._openVpnOverlay());
        this._bluetoothTile = createSplitTile('bluetooth-symbolic', _('Bluetooth'), _('Checking…'), false, () => this._toggleBluetooth(), () => this._openBluetoothOverlay());
        this._connectionsRow = new St.BoxLayout({ vertical: false, style_class: 'caramos-cc-grid-row', x_expand: true, x_align: Clutter.ActorAlign.FILL });
        this._connectionsRow.add_child(this._vpnTile.actor);
        this._connectionsRow.add_child(this._bluetoothTile.actor);

        // Unity's Humanity has no preferences-system-power-symbolic; Adwaita, which it inherits, has the profile's.
        this._powerModeTile = createSplitTile(
            ['preferences-system-power-symbolic', 'power-profile-balanced-symbolic'],
            _('Power mode'),
            _('Loading…'),
            false,
            () => this._openPowerModeOverlay(),
            () => this._openPowerModeOverlay()
        );
        // dark-mode-symbolic is missing from Adwaita, Mint-Y and Mint-L; fall back to a moon.
        this._darkModeTile = createSimpleTile(['dark-mode-symbolic', 'weather-clear-night-symbolic'], _('Dark mode'), _('Disabled'), false, () => this._toggleDarkMode());
        this._nightLightTile = createSimpleTile(['night-light-symbolic', 'weather-clear-night-symbolic'], _('Night Light'), _('Turn Night Light on or off'), false, () => this._toggleNightLight());
        this._displayRow = new St.BoxLayout({ vertical: false, style_class: 'caramos-cc-grid-row', x_expand: true, x_align: Clutter.ActorAlign.FILL });
        this._displayRow.add_child(this._darkModeTile.actor);
        this._displayRow.add_child(this._nightLightTile.actor);
        this._powerRow = new St.BoxLayout({ vertical: false, style_class: 'caramos-cc-grid-row', x_expand: true, x_align: Clutter.ActorAlign.FILL });
        this._powerRow.add_child(this._powerModeTile.actor);
        // Translators: the colour of this popup's tiles and sliders, as Windows calls it ("accent color").
        this._accentTile = createSimpleTile(['preferences-color-symbolic', 'color-select-symbolic', 'applications-graphics-symbolic'], _('Accent colour'), '', false, () => this._openAccentPanel());
        if (this._accentSettings) this._powerRow.add_child(this._accentTile.actor);
        this._refreshAccentTile();
        this._dndTile = createSimpleTile(['notifications-disabled-symbolic', 'preferences-system-notifications-symbolic'],
            _('Do not disturb'), _('Disabled'), false, () => this._toggleDoNotDisturb());
        this._notificationsRow = new St.BoxLayout({ vertical: false, style_class: 'caramos-cc-grid-row', x_expand: true, x_align: Clutter.ActorAlign.FILL });
        this._notificationsRow.layout_manager.homogeneous = true;   // two halves, as the tiles above
        this._notificationsRow.add_child(this._dndTile.actor);
        this._refreshDoNotDisturbTile();
        // Translators: the last tile of the Control Center: opens CaramOS Looks (looks like macOS, Windows...). Its
        // subtitle is the look in use. It took the place of the Taskbar tile, next to Do not disturb, so it is half
        // as wide: the app's name, "CaramOS Looks", the same in Vietnamese, fits there.
        // A palette: preferences-desktop-theme-symbolic is missing from Tela-circle, Fluent and MacTahoe, and GTK then
        // falls back to a colour icon. The desktop menu's entry uses the same.
        this._lookTile = createSimpleTile('applications-graphics-symbolic', _('CaramOS Looks'), 'CaramOS',
            false, () => this._openSettings('customize'));
        this._notificationsRow.add_child(this._lookTile.actor);
        this._lookTile.actor.visible = GLib.file_test(LOOK_ENGINE, GLib.FileTest.EXISTS);
        this._refreshLookTile();

        container.add_child(this._networkRow);
        container.add_child(this._connectionsRow);
        container.add_child(this._displayRow);
        container.add_child(this._powerRow);
        container.add_child(this._notificationsRow);
        this._refreshAppearanceTile();

        this._container = container;
        this._expandedPanel = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-expanded-panel', x_expand: true });
        this._expandedPanel.hide();
        this._rowsAside = [];   // _makeRoom

        root.add_child(container);
        root.add_child(this._buildOverlay());

        section.actor.add_child(root);
        this.menu.addMenuItem(section);
    }

    // The overlay layer: a dim, click-to-dismiss backdrop with a centred card.
    // _openOverlay() fills the card; _closeOverlay() hides the whole layer.
    _buildOverlay() {
        this._overlay = new St.Widget({ layout_manager: new Clutter.BinLayout(), x_expand: true, y_expand: true });
        this._overlay.hide();

        const backdrop = new St.Button({ style_class: 'caramos-cc-overlay-backdrop', x_expand: true, y_expand: true });
        backdrop.connect('clicked', () => this._closeOverlay());
        this._overlay.add_child(backdrop);

        this._overlayCard = new St.BoxLayout({
            vertical: true,
            style_class: 'caramos-cc-overlay-card',
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._overlay.add_child(this._overlayCard);
        return this._overlay;
    }

    // Open the overlay with a titled card. fillFn(listBox) populates the body.
    _openOverlay(iconName, title, fillFn) {
        this._focusOpener = global.stage.get_key_focus() || this._focusOpener;
        this._overlayCard.destroy_all_children();

        const head = new St.BoxLayout({ vertical: false, style_class: 'caramos-cc-overlay-head' });
        head.add_child(createIcon(iconName, 'caramos-cc-overlay-head-icon'));
        head.add_child(new St.Label({ text: title, style_class: 'caramos-cc-overlay-title', y_align: Clutter.ActorAlign.CENTER }));
        head.add_child(new St.Widget({ x_expand: true }));
        const closeBtn = new St.Button({ style_class: 'caramos-cc-overlay-close', reactive: true, can_focus: true, track_hover: true });
        setAccessibleName(closeBtn, _('Close dialog'));
        closeBtn.set_child(createIcon('window-close-symbolic', 'caramos-cc-overlay-close-icon'));
        closeBtn.connect('clicked', () => this._closeOverlay());
        head.add_child(closeBtn);
        this._overlayCard.add_child(head);

        const body = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-overlay-body' });
        this._overlayCard.add_child(body);
        this._overlayBody = body;
        fillFn(body);

        this._overlay.show();
    }

    _closeOverlay() {
        if (this._overlay) this._overlay.hide();
        this._overlayBody = null;
        this._wifiPasswordSsid = null;
        this._restoreFocus();
    }

    // First control in visual order. A breadth-first search would pick a shallow footer action (such as
    // "Power settings") over list rows nested one level deeper.
    _focusFirstControl(container) {
        const first = this._focusableControls(container)[0];
        if (first) {
            try { first.grab_key_focus(); } catch (e) { /* toolkit version */ }
        }
    }

    // Focusable controls of an inline body in visual (depth-first) order.
    _focusableControls(container) {
        const result = [];
        const stack = container && container.get_children ? container.get_children().slice() : [];
        while (stack.length) {
            const actor = stack.shift();
            if (actor.can_focus && actor.reactive && actor.visible) {
                result.push(actor);
            } else if (actor.get_children) {
                stack.unshift(...actor.get_children());
            }
        }
        return result;
    }

    // Rebuilding an open inline list destroys the focused row. With key focus on nothing, Cinnamon's menu
    // manager closes the whole popup, so park focus on the inline close button during the rebuild and
    // hand it back to the control at the same position. Call the returned function after rebuilding.
    _parkInlineFocus(body) {
        const focus = global.stage.key_focus;
        if (!body || !focus || !body.contains(focus)) return () => {};
        const index = this._focusableControls(body).findIndex(actor => actor === focus || actor.contains(focus));
        const parking = this._inlineCloseButton || this.menu.actor;
        try { parking.grab_key_focus(); } catch (e) { /* toolkit version */ }
        return () => {
            if (global.stage.key_focus !== parking) return;
            const controls = this._focusableControls(body);
            const target = controls[Math.min(Math.max(index, 0), controls.length - 1)];
            if (target) {
                try { target.grab_key_focus(); } catch (e) { /* toolkit version */ }
            }
        };
    }

    _restoreInlineFocus() {
        const target = this._inlineFocusTarget;
        this._inlineFocusTarget = null;
        ccDebug('inline-focus-restore-start', {
            target: ccActorDebug(target),
            menuOpen: !!(this.menu && this.menu.isOpen),
            current: ccActorDebug(global.stage.key_focus),
        });
        if (target && target.visible && target.can_focus && target.reactive) {
            try { target.grab_key_focus(); } catch (e) { /* toolkit version */ }
            ccDebug('inline-focus-restore-target', { current: ccActorDebug(global.stage.key_focus) });
            return;
        }
        if (this.menu && this.menu.actor && this.menu.isOpen) {
            try { this.menu.actor.grab_key_focus(); } catch (e) { /* toolkit version */ }
            ccDebug('inline-focus-restore-menu', { current: ccActorDebug(global.stage.key_focus) });
        }
    }

    _restoreFocus() {
        const opener = this._focusOpener;
        this._focusOpener = null;
        if (opener && opener.visible && opener.can_focus) {
            try { opener.grab_key_focus(); } catch (e) { /* toolkit version */ }
        }
    }

    _onMenuKeyPress(event) {
        const symbol = event.get_key_symbol();
        if (symbol === Clutter.KEY_Escape) {
            if (this._overlay && this._overlay.visible) {
                this._closeOverlay();
            } else if (this._expandedPanel && this._expandedPanel.visible) {
                this._closeInlinePanel();
            } else if (this.menu && this.menu.isOpen) {
                ccDebug('menu-close-explicit-escape', { kind: this._expandedKind });
                this.menu.close();
            }
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    _updateThemeClasses() {
        if (!this.menu || !this.menu.actor) return;
        const actor = this.menu.actor;
        ['caramos-cc-light', 'caramos-cc-dark', 'caramos-cc-high-contrast'].forEach(name => actor.remove_style_class_name(name));
        let themeName = '';
        let highContrast = false;
        try {
            themeName = this._themeSettings ? this._themeSettings.get_string('gtk-theme') : '';
            highContrast = this._themeSettings ? this._themeSettings.get_boolean('high-contrast') : false;
        } catch (e) { /* schema variation */ }
        // Theme names do not reliably say "dark" (Mint-Relaxed), so the active style's mode decides.
        const dark = appearanceIsDark(this._appearanceStyles, this._currentAppearance()) || /dark/i.test(themeName);
        actor.add_style_class_name(dark ? 'caramos-cc-dark' : 'caramos-cc-light');
        if (highContrast || /high.?contrast/i.test(themeName)) actor.add_style_class_name('caramos-cc-high-contrast');
        this._applyAccentClass(actor);
        this._warmMenuSoon();   // new classes on the popup style all of it again at its next opening
    }

    _applyMotion(actor, params) {
        if (!actor || !params) return;
        if (this._reducedMotion) {
            if (params.opacity !== undefined) actor.opacity = params.opacity;
            if (params.translation_y !== undefined) actor.translation_y = params.translation_y;
            if (params.onComplete) params.onComplete();
            return;
        }
        actor.ease(params);
    }

    _closeInlinePanel(reason = 'unknown') {
        ccDebug('inline-close-start', {
            reason,
            kind: this._expandedKind,
            visible: !!(this._expandedPanel && this._expandedPanel.visible),
            focus: ccActorDebug(global.stage.key_focus),
        });
        if (!this._expandedPanel || !this._expandedPanel.visible) {
            ccDebug('inline-close-noop', { reason });
            this._expandedBody = null;
            this._expandedKind = null;
            this._anchorRow = null;
            return;
        }
        this._applyDim(false);
        const closingKind = this._expandedKind;
        const animationGeneration = ++this._inlineAnimationGeneration;
        this._expandedPanel.remove_all_transitions();
        this._applyMotion(this._expandedPanel, {
            opacity: 0,
            translation_y: -6,
            duration: 140,
            mode: Clutter.AnimationMode.EASE_IN_QUAD,
            onComplete: () => {
                if (this._removed || animationGeneration !== this._inlineAnimationGeneration) return;
                ccDebug('inline-close-before-destroy', {
                    reason,
                    kind: closingKind,
                    focus: ccActorDebug(global.stage.key_focus),
                });
                this._restoreInlineFocus();
                ccDebug('inline-close-focus-transferred', { focus: ccActorDebug(global.stage.key_focus) });
                this._expandedPanel.destroy_all_children();
                this._expandedPanel.hide();
                this._rowsBack();
                this._expandedPanel.set_translation(0, 0, 0);
                this._expandedPanel.opacity = 255;
                ccDebug('inline-close-complete', { menuOpen: this.menu.isOpen, focus: ccActorDebug(global.stage.key_focus) });
            },
        });
        this._expandedBody = null;
        this._expandedKind = null;
        this._anchorRow = null;
        this._inlineCloseButton = null;
        this._bluetoothRenderSignature = '';
        if (this._bluetoothRefreshId) {
            Mainloop.source_remove(this._bluetoothRefreshId);
            this._bluetoothRefreshId = 0;
        }
        this._wifiRenderSignature = '';
        if (this._wifiRefreshId) {
            Mainloop.source_remove(this._wifiRefreshId);
            this._wifiRefreshId = 0;
        }
    }

    _updateThemeClassesOnce() {
        this._updateThemeClasses();
    }

    _toggleInlinePanel(kind, iconName, title, fillFn, anchorRow) {
        if (this._expandedKind === kind && this._expandedPanel && this._expandedPanel.visible) {
            this._closeInlinePanel();
            return;
        }
        this._openInlinePanel(kind, iconName, title, fillFn, anchorRow);
    }

    _openInlinePanel(kind, iconName, title, fillFn, anchorRow) {
        ccDebug('inline-open', { kind, focus: ccActorDebug(global.stage.key_focus), anchor: ccActorDebug(anchorRow) });
        if (!this._expandedPanel || !this._container || !anchorRow) return;
        this._inlineFocusTarget = anchorRow === this._audioOutputGroup ? this._volumeRow.detailsButton
            : anchorRow === this._audioInputGroup ? this._micRow.detailsButton : anchorRow;
        this._inlineAnimationGeneration++;
        this._expandedPanel.remove_all_transitions();
        this._expandedPanel.destroy_all_children();
        this._expandedPanel.hide();
        this._rowsBack();
        // The popup's height without any panel: what is left of the screen is the panel's.
        const [, popupHeight] = this.menu.actor.get_preferred_height(-1);
        this._expandedKind = kind;

        const card = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-inline-card', x_expand: true });
        const head = new St.BoxLayout({ vertical: false, style_class: 'caramos-cc-inline-head' });
        head.add_child(createIcon(iconName, 'caramos-cc-inline-head-icon'));
        head.add_child(new St.Label({ text: title, style_class: 'caramos-cc-inline-title', y_align: Clutter.ActorAlign.CENTER }));
        head.add_child(new St.Widget({ x_expand: true }));
        const closeBtn = new St.Button({ style_class: 'caramos-cc-inline-close', reactive: true, can_focus: true, track_hover: true });
        // Translators: accessible name of the close button of an inline panel; %s is the panel title.
        setAccessibleName(closeBtn, _('Close %s').format(title));
        closeBtn.set_child(createIcon('window-close-symbolic', 'caramos-cc-inline-close-icon'));
        closeBtn.connect('button-press-event', (_actor, event) => {
            ccDebug('inline-x-press', { kind: this._expandedKind, ...ccEventDebug(event), focus: ccActorDebug(global.stage.key_focus) });
            return Clutter.EVENT_PROPAGATE;
        });
        closeBtn.connect('clicked', () => {
            ccDebug('inline-x-clicked', { kind: this._expandedKind, focus: ccActorDebug(global.stage.key_focus) });
            this._closeInlinePanel('inline-x-click');
        });
        closeBtn.connect_after('button-release-event', (_actor, event) => {
            const primary = event.get_button && event.get_button() === Clutter.BUTTON_PRIMARY;
            ccDebug('inline-x-release-after', { kind: this._expandedKind, primary, ...ccEventDebug(event) });
            return primary ? Clutter.EVENT_STOP : Clutter.EVENT_PROPAGATE;
        });
        this._inlineCloseButton = closeBtn;
        head.add_child(closeBtn);
        card.add_child(head);

        const body = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-inline-body', x_expand: true });
        // A long list scrolls inside the card, so the popup never grows past the screen (the Wi-Fi panel
        // made it 1112 px tall on a 1080 px screen, owner 19/12).
        const scroll = new St.ScrollView({
            style_class: 'caramos-cc-inline-scroll',
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.AUTOMATIC,
            overlay_scrollbars: true,
            x_expand: true,
        });
        scroll.add_actor(body);
        card.add_child(scroll);
        this._expandedBody = body;
        this._expandedPanel.add_child(card);

        // Re-parent expandedPanel to sit immediately below the anchor row.
        const parent = this._expandedPanel.get_parent();
        if (parent) parent.remove_child(this._expandedPanel);
        const children = this._container.get_children();
        const anchorIdx = children.indexOf(anchorRow);
        if (anchorIdx >= 0) {
            this._container.insert_child_at_index(this._expandedPanel, anchorIdx + 1);
        } else {
            this._container.add_child(this._expandedPanel);
        }

        this._anchorRow = anchorRow;
        fillFn(body);
        const scale = global.ui_scale || 1;   // lengths in a style are for a scale of 1
        const wanted = kind === 'power' ? body.get_preferred_height(-1)[1] : INLINE_LIST_MIN_ROOM * scale;
        const screenRoom = this._popupRoom();
        const room = this._makeRoom(kind, popupHeight, wanted, this._inlineListRoom(screenRoom, popupHeight, head), screenRoom);
        scroll.style = `max-height: ${Math.floor(room / scale)}px;`;

        // Entrance animation: fade + slight slide down.
        this._expandedPanel.opacity = 0;
        this._expandedPanel.set_translation(0, -6, 0);
        this._expandedPanel.show();
        this._positionMenuSurface();   // at once, not when a later list change moves it
        this._applyMotion(this._expandedPanel, {
            opacity: 255,
            translation_y: 0,
            duration: 180,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });
        this._applyDim(true);
        this._addOneShot(1, () => {
            if (kind.indexOf('audio-') === 0) {
                try { this.menu.actor.grab_key_focus(); } catch (e) { /* toolkit version */ }
            } else {
                this._focusFirstControl(body);
            }
        });
    }

    // The height the popup may have: the work area of its monitor less its edge margins.
    _popupRoom() {
        let areaHeight = global.screen_height;
        try {
            const monitor = (Main.layoutManager.findMonitorForActor && Main.layoutManager.findMonitorForActor(this.actor))
                || Main.layoutManager.primaryMonitor;
            areaHeight = global.workspace_manager.get_active_workspace().get_work_area_for_monitor(monitor.index).height;
        } catch (e) {
            global.logError(e);
        }
        return areaHeight - 2 * POPUP_EDGE_MARGIN;
    }

    // The height an inline panel's list may take: what the screen has for the popup less the popup's own height
    // and the panel's head.
    _inlineListRoom(screenRoom, popupHeight, head) {
        const [, headHeight] = head.get_preferred_height(-1);
        return Math.floor(screenRoom - popupHeight - headHeight - INLINE_CARD_CHROME * (global.ui_scale || 1));
    }

    // On a low screen (1280x800, 1366x768) the popup fits, but not with a panel open: the power menu showed "Suspend"
    // alone. The rows nearest the popup's end now stand aside until the panel closes. For the power menu they leave
    // the popup as high as it was, so its button stays under the pointer, but never higher than SCREENROOM, what the
    // screen has for a popup: at 1280x720 and 150 % its last entry lay behind the taskbar. ROOM is what the screen has
    // left for the panel's list, WANTED what the list should get. Returns the height the list may take.
    _makeRoom(kind, popupHeight, wanted, room, screenRoom) {
        if (room >= wanted) return room;
        const highest = Math.min(popupHeight, screenRoom);
        // The popup measures itself after each step: the looks give the rows and the panel margins of their own.
        const popup = () => this.menu.actor.get_preferred_height(-1)[1];
        const rows = this._container.get_children().filter(row =>
            row !== this._expandedPanel && row !== this._anchorRow && row.visible);
        this._expandedPanel.show();
        let height = popup();
        while (rows.length && (kind === 'power' ? height > highest : room < wanted)) {
            const row = rows.pop(), before = height;
            row.hide();
            this._rowsAside.push(row);
            height = popup();
            room += before - height;
        }
        // What the last row gave too much stays empty at the popup's end, and the power menu needs no limit.
        if (kind === 'power' && height <= highest) {
            this._roomFiller = new St.Widget({ height: 0 });
            this._container.add_child(this._roomFiller);
            this._roomFiller.height = Math.max(0, highest - popup());
            return popupHeight;
        }
        return Math.max(INLINE_LIST_MIN_ROOM * (global.ui_scale || 1), room);
    }

    _rowsBack() {
        if (this._roomFiller) this._roomFiller.destroy();
        this._roomFiller = null;
        const rows = this._rowsAside;
        this._rowsAside = [];
        rows.forEach(row => row.show());
        if (rows.includes(this._brightnessRow.actor) && !this._brightnessReady) this._brightnessRow.actor.hide();
    }

    _applyDim(dim) {
        if (!this._container) return;
        const anchor = this._anchorRow;
        const duration = 180;
        const mode = Clutter.AnimationMode.EASE_OUT_QUAD;
        this._container.get_children().forEach(child => {
            const shouldStayBright = !dim || child === anchor || child === this._expandedPanel;
            this._applyMotion(child, { opacity: shouldStayBright ? 255 : 128, duration, mode });
        });
    }

    _returnToWifiInlinePanel() {
        this._closeOverlay();
        this._openInlinePanel('wifi', 'network-wireless-symbolic', _('Wi‑Fi'), body => this._fillWifiList(body), this._networkRow);
    }

    _powerProfileLabel(profile) {
        const labels = {
            performance: _('Performance'),
            balanced: _('Balanced'),
            'power-saver': _('Power saver'),
        };
        return labels[profile] || profile || _('Unknown');
    }

    _powerProfileIcon(profile) {
        const icons = {
            performance: 'power-profile-performance-symbolic',
            balanced: 'power-profile-balanced-symbolic',
            'power-saver': 'power-profile-power-saver-symbolic',
        };
        return icons[profile] || 'preferences-system-power-symbolic';
    }

    _openPowerModeOverlay() {
        this._toggleInlinePanel(
            'power-mode',
            'preferences-system-power-symbolic',
            _('Power mode'),
            body => this._fillPowerModeList(body),
            this._powerRow
        );
    }

    _fillPowerModeList(body) {
        body = body || this._expandedBody;
        if (!body) return;
        const restoreFocus = this._parkInlineFocus(body);
        body.destroy_all_children();
        const state = this._powerProfilesState;
        const list = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-inline-list' });
        if (state.loading && !state.available) {
            list.add_child(new St.Label({ text: _('Loading power modes…'), style_class: 'caramos-cc-expand-empty' }));
        } else if (!state.available) {
            list.add_child(new St.Label({ text: _('Power mode service unavailable'), style_class: 'caramos-cc-expand-empty' }));
        } else if (!state.profiles.length) {
            list.add_child(new St.Label({ text: _('No power modes'), style_class: 'caramos-cc-expand-empty' }));
        } else {
            state.profiles.forEach(profile => {
                let label = this._powerProfileLabel(profile);
                // Translators: %s is a power mode name; shown when the daemon reports degraded performance.
                if (profile === 'performance' && state.performanceDegraded) label = _('%s · limited').format(label);
                const item = createPowerProfileRow(
                    this._powerProfileIcon(profile),
                    label,
                    profile === state.activeProfile,
                    () => this._setPowerProfileActive(profile)
                );
                list.add_child(item.actor);
            });
        }
        if (state.error) {
            list.add_child(new St.Label({ text: state.error, style_class: 'caramos-cc-expand-empty' }));
        }
        body.add_child(list);
        body.add_child(new St.Widget({ style_class: 'caramos-cc-expand-separator' }));
        body.add_child(createIconRow('preferences-system-power-symbolic', _('Power settings'), null, () => {
            this._closeInlinePanel();
            spawnAllowed('powerSettings');
        }));
        restoreFocus();
    }

    _setPowerProfileActive(profile) {
        const state = this._powerProfilesState;
        if (!this._powerProfilesBackend || state.pendingProfile || state.profiles.indexOf(profile) === -1) return;
        this._inlineFocusTarget = this._powerModeTile.mainButton;
        this._closeInlinePanel('power-profile-selected');
        if (profile !== state.activeProfile) this._powerProfilesBackend.setActiveProfile(profile);
    }

    _onPowerProfilesStateChanged(state) {
        this._powerProfilesState = state;
        if (this._powerModeTile) {
            const label = state.pendingProfile
                ? _('Changing…')
                : state.error && state.available
                    ? _('Change failed')
                    : state.loading && !state.available
                    ? _('Loading…')
                    : state.available
                        ? this._powerProfileLabel(state.activeProfile)
                        : _('Unavailable');
            setTileText(this._powerModeTile.subtitleLabel, label);
            setAccessibleName(this._powerModeTile.mainButton, _('%s: %s').format(_('Power mode'), label));
            this._setSplitTileState(this._powerModeTile, !!(state.available && state.activeProfile), !!state.pendingProfile || state.loading);
        }
        if (this._expandedKind === 'power-mode' && this._expandedBody) this._fillPowerModeList(this._expandedBody);
    }

    _openPowerOverlay() {
        this._toggleInlinePanel('power', 'system-shutdown-symbolic', _('Power'),
            body => this._fillPowerList(body), this._header);
    }

    _addSessionAction(body, icon, label, method, capability) {
        if (!capability) return;
        body.add_child(createIconRow(icon, label, null, () => this._runSessionAction(method)));
    }

    _fillPowerList(body) {
        const state = this._sessionState || {};
        if (state.error) {
            body.add_child(new St.Label({ text: state.error, style_class: 'caramos-cc-expand-empty' }));
        }
        if (!state.available) {
            body.add_child(new St.Label({ text: _('Session service unavailable'), style_class: 'caramos-cc-expand-empty' }));
            return;
        }
        if (state.pending) {
            body.add_child(new St.Label({ text: _('Processing…'), style_class: 'caramos-cc-expand-empty' }));
        }
        this._addSessionAction(body, 'media-playback-pause-symbolic', _('Suspend'), 'Suspend', state.canSuspend);
        this._addSessionAction(body, 'weather-clear-night-symbolic', _('Hibernate'), 'Hibernate', state.canHibernate);
        this._addSessionAction(body, 'view-refresh-symbolic', _('Restart…'), 'Restart', state.canRestart);
        this._addSessionAction(body, 'system-shutdown-symbolic', _('Shut down…'), 'Shutdown', state.canShutdown);
        body.add_child(new St.Widget({ style_class: 'caramos-cc-expand-separator' }));
        this._addSessionAction(body, 'system-log-out-symbolic', _('Log out…'), 'Logout', state.canLogout);
        this._addSessionAction(body, 'system-users-symbolic', _('Switch user…'), 'SwitchUser', state.canSwitchUser);
    }

    _closeSubmenus() {
        ccDebug('close-submenus', { menuOpen: !!(this.menu && this.menu.isOpen), kind: this._expandedKind });
        if (this._menuAlignId) {
            Mainloop.source_remove(this._menuAlignId);
            this._menuAlignId = 0;
        }
        this._closeOverlay();
        if (this._bluezBackend) {
            const state = this._bluezBackend.snapshot();
            if (state && state.adapter && state.adapter.discovering) this._bluezBackend.stopDiscovery();
        }
        this._closeInlinePanel();
    }

    _runSessionAction(method) {
        if (!this._sessionBackend || !this._sessionBackend.action(method)) return;
        this._closeInlinePanel();
    }

    _onSessionStateChanged(state) {
        this._sessionState = state;
        if (this._expandedKind === 'power' && this._expandedBody) {
            const restoreFocus = this._parkInlineFocus(this._expandedBody);
            this._expandedBody.destroy_all_children();
            this._fillPowerList(this._expandedBody);
            restoreFocus();
        }
    }

    _toggleStreamMute(stream) {
        if (!stream) return;
        stream.change_is_muted(!stream.is_muted);
    }

    _audioDevice(type, id) {
        if (!this._control) return null;
        try {
            return this._control[`lookup_${type}_id`](id);
        } catch (e) {
            return null;
        }
    }

    _onAudioDeviceAdded(type, id) {
        const device = this._audioDevice(type, id);
        if (!device || this._audioDevices[type].some(info => info.id === id)) return;
        this._audioDevices[type].push({
            id,
            description: device.description || device.origin || (type === 'output' ? _('Output device') : _('Input device')),
            origin: device.origin || '',
        });
        this._audioDevices[type].sort((left, right) => left.description.localeCompare(right.description));
        this._refreshAudioDeviceUi(type);
    }

    _onAudioDeviceRemoved(type, id) {
        this._audioDevices[type] = this._audioDevices[type].filter(info => info.id !== id);
        this._refreshAudioDeviceUi(type);
    }

    _refreshAudioDeviceUi(type) {
        const row = type === 'output' ? this._volumeRow : this._micRow;
        const button = row && row.detailsButton;
        if (button) {
            const enabled = this._audioAvailable && this._audioDevices[type].length > 0;
            button.reactive = enabled;
            button.can_focus = enabled;
            if (enabled) button.remove_style_class_name('caramos-cc-disabled');
            else button.add_style_class_name('caramos-cc-disabled');
        }
        if (this._expandedKind !== `audio-${type}` || !this._expandedBody) return;
        if (this._audioDeviceRefreshIds[type]) return;
        this._audioDeviceRefreshIds[type] = Mainloop.idle_add(() => {
            this._audioDeviceRefreshIds[type] = 0;
            if (!this._removed && this._expandedKind === `audio-${type}` && this._expandedBody) {
                this._fillAudioDeviceList(this._expandedBody, type);
            }
            return false;
        });
    }

    _onAudioDeviceUpdate(type, id) {
        this._activeAudioDeviceIds[type] = typeof id === 'number' ? id : -1;
        if (type === 'output') this._readOutput();
        else this._readInput();
        this._refreshAudioDeviceUi(type);
    }

    _openAudioOverlay(type) {
        const output = type === 'output';
        this._toggleInlinePanel(
            `audio-${type}`,
            output ? 'audio-speakers-symbolic' : 'audio-input-microphone-symbolic',
            output ? _('Sound output devices') : _('Sound input devices'),
            body => this._fillAudioDeviceList(body, type),
            output ? this._audioOutputGroup : this._audioInputGroup
        );
    }

    _fillAudioDeviceList(body, type) {
        const restoreFocus = this._parkInlineFocus(body);
        body.destroy_all_children();
        const list = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-inline-list' });
        const devices = this._audioDevices[type] || [];
        const activeId = this._activeAudioDeviceIds[type];
        if (!devices.length) {
            list.add_child(new St.Label({ text: _('No sound devices'), style_class: 'caramos-cc-expand-empty' }));
        } else {
            devices.forEach(info => {
                const activate = () => {
                    const device = this._audioDevice(type, info.id);
                    if (device) this._control[`change_${type}`](device);
                };
                const item = createAudioDeviceRow(
                    type === 'output' ? 'audio-speakers-symbolic' : 'audio-input-microphone-symbolic',
                    info.origin ? `${info.description} · ${info.origin}` : info.description,
                    info.id === activeId,
                    activate
                );
                if (this._audioPointerSelection[type] && this._audioPointerDeviceIds[type] === info.id) {
                    item.actor.add_style_class_name('caramos-cc-audio-pointer-selection');
                }
                item.actor.connect('button-press-event', () => {
                    this._audioPointerSelection[type] = true;
                    this._audioPointerDeviceIds[type] = info.id;
                    item.actor.add_style_class_name('caramos-cc-audio-pointer-selection');
                    return Clutter.EVENT_PROPAGATE;
                });
                item.actor.connect('key-press-event', () => {
                    this._audioPointerSelection[type] = false;
                    this._audioPointerDeviceIds[type] = -1;
                    item.actor.remove_style_class_name('caramos-cc-audio-pointer-selection');
                    return Clutter.EVENT_PROPAGATE;
                });
                list.add_child(item.actor);
            });
        }
        body.add_child(list);
        if (type === 'output' && this._accentSettings && this._accentSettings.settings_schema.has_key(VOLUME_STEP_KEY)) {
            body.add_child(new St.Widget({ style_class: 'caramos-cc-expand-separator' }));
            body.add_child(createStepChooser(this._volumeStep(), step => {
                try { this._accentSettings.set_int(VOLUME_STEP_KEY, step); } catch (e) { global.logError(e); }
                this._fillAudioDeviceList(body, type);
            }));
        }
        body.add_child(new St.Widget({ style_class: 'caramos-cc-expand-separator' }));
        body.add_child(createIconRow('preferences-desktop-sound-symbolic', _('Open sound settings'), null, () => {
            this._closeSubmenus();
            ccDebug('menu-close-explicit-sound-settings', { menuOpen: !!(this.menu && this.menu.isOpen) });
            if (this.menu && this.menu.isOpen) this.menu.close();
            this._addOneShot(1, () => spawnAllowed('soundSettings'));
        }));
        restoreFocus();
    }

    _applyStreamVolume(stream, value) {
        if (!stream || !this._volumeNorm) return;
        const volume = Math.round(this._volumeNorm * value / 100);
        stream.volume = Math.max(0, Math.min(this._volumeMax, volume));
        stream.push_volume();
        if (stream.is_muted && value > 0) stream.change_is_muted(false);
    }

    _setAudioSliderDragging(type, dragging) {
        this._audioSliderDragging[type] = dragging;
        if (!dragging) this._scheduleAudioSync();
    }

    _scheduleAudioSync() {
        if (this._audioSyncId) return;
        this._audioSyncId = Mainloop.timeout_add(120, () => {
            this._audioSyncId = 0;
            this._syncAudioUi();
            return false;
        });
    }

    _syncAudioUi() {
        if (this._removed) return;
        const output = this._output;
        const input = this._input;
        const volume = this._streamPercent(output);
        const mic = this._streamPercent(input);
        this._panelVolumeIcon.set_icon_name(this._volumeIconName(volume, output && output.is_muted));
        this._volumeRow.icon.set_icon_name(this._volumeIconName(volume, output && output.is_muted));
        this._micRow.icon.set_icon_name(input && input.is_muted
            ? 'microphone-sensitivity-muted-symbolic' : 'microphone-sensitivity-high-symbolic');
        if (!this._audioSliderDragging.output && !this._outputVolumeApplyId) {
            const displayedVolume = this._outputVolumePending === null ? volume : this._outputVolumePending;
            this._updatingSliders = true;
            setSliderValue(this._volumeRow, displayedVolume / 100);
            this._updatingSliders = false;
            this._outputVolumePending = null;
        }
        if (!this._audioSliderDragging.input && !this._inputVolumeApplyId) {
            const displayedMic = this._inputVolumePending === null ? mic : this._inputVolumePending;
            this._updatingSliders = true;
            setSliderValue(this._micRow, displayedMic / 100);
            this._updatingSliders = false;
            this._inputVolumePending = null;
        }
    }

    _setStreamVolume(stream, value) {
        if (!stream || !this._volumeNorm) return;
        const isOutput = stream === this._output;
        const sourceKey = isOutput ? '_outputVolumeApplyId' : '_inputVolumeApplyId';
        const pendingKey = isOutput ? '_outputVolumePending' : '_inputVolumePending';

        this[pendingKey] = value;
        if (this[sourceKey]) Mainloop.source_remove(this[sourceKey]);
        this[sourceKey] = Mainloop.timeout_add(90, () => {
            const pending = this[pendingKey];
            this[sourceKey] = 0;
            this._applyStreamVolume(stream, pending);
            this._scheduleAudioSync();
            return false;
        });
    }

    _streamPercent(stream) {
        if (!stream || stream.is_muted || !this._volumeNorm) return 0;
        return Math.max(0, Math.min(100, Math.round(stream.volume / this._volumeNorm * 100)));
    }

    _volumeStep() {
        let step = CINNAMON_VOLUME_STEP;
        try {
            if (this._accentSettings && this._accentSettings.settings_schema.has_key(VOLUME_STEP_KEY)) {
                step = this._accentSettings.get_int(VOLUME_STEP_KEY);
            }
        } catch (e) {
            global.logError(e);
        }
        return Math.max(1, Math.min(20, step || CINNAMON_VOLUME_STEP));
    }

    // Scrolling over the panel icon changes the volume, as over Cinnamon's sound applet (ticket H-1180).
    _onPanelScroll(event) {
        // A wheel click arrives twice, as a smooth scroll and as an emulated up/down: count one, as GNOME's sliders do.
        if (event.is_pointer_emulated()) return Clutter.EVENT_STOP;
        const direction = event.get_scroll_direction();
        let steps = 0;
        if (direction === Clutter.ScrollDirection.UP) steps = 1;
        else if (direction === Clutter.ScrollDirection.DOWN) steps = -1;
        else if (direction === Clutter.ScrollDirection.SMOOTH) {
            const [, dy] = event.get_scroll_delta();
            this._scrollDelta -= dy;
            steps = Math.trunc(this._scrollDelta);
            this._scrollDelta -= steps;
        }
        if (!steps) return Clutter.EVENT_PROPAGATE;
        this._stepVolume(steps);
        return Clutter.EVENT_STOP;
    }

    _stepVolume(steps) {
        const stream = this._output;
        if (!stream || !this._volumeNorm) return;
        const step = this._volumeNorm * this._volumeStep() / 100;
        let volume = Math.max(0, Math.min(this._volumeMax, Math.round(stream.volume + steps * step)));
        // 100 % is magnetic, as with Cinnamon's own keys.
        if (volume !== this._volumeNorm && Math.abs(volume - this._volumeNorm) < step / 2) volume = this._volumeNorm;
        stream.volume = volume;
        stream.push_volume();
        if (steps > 0 && stream.is_muted) stream.change_is_muted(false);
        const percent = Math.round(volume / this._volumeNorm * 100);
        const muted = stream.is_muted && steps < 0;
        Main.osdWindowManager.show(-1, Gio.ThemedIcon.new(this._volumeIconName(percent, muted)), null, percent, false);
    }

    // With a step other than Cinnamon's 5 % the applet handles the volume keys: Cinnamon's bindings are emptied
    // and given back (reset) when the step returns to 5 % or the applet leaves the panel. At startup `force`
    // also repairs a takeover a crash left behind.
    _syncVolumeKeys(force) {
        if (!this._mediaKeySettings) return;
        const take = !this._removed && this._audioAvailable && this._volumeStep() !== CINNAMON_VOLUME_STEP;
        if (!force && take === this._volumeKeysTaken) return;
        if (take) {
            try {
                VOLUME_KEYS.forEach(([key, accelerator, steps]) => {
                    this._mediaKeySettings.set_strv(key, []);
                    Main.keybindingManager.addHotKey(`caramos-cc-${key}`, accelerator, () => this._stepVolume(steps));
                });
                this._volumeKeysTaken = true;
            } catch (e) {
                global.logError(e);
            }
        } else if (this._volumeKeysTaken || VOLUME_KEYS.some(([key]) => this._mediaKeySettings.get_strv(key).length === 0)) {
            this._releaseVolumeKeys();
        }
    }

    _releaseVolumeKeys() {
        VOLUME_KEYS.forEach(([key]) => {
            try { Main.keybindingManager.removeHotKey(`caramos-cc-${key}`); } catch (e) { /* not added */ }
            try { if (this._mediaKeySettings) this._mediaKeySettings.reset(key); } catch (e) { global.logError(e); }
        });
        this._volumeKeysTaken = false;
    }

    _toggleDoNotDisturb() {
        if (!this._notificationSettings) return;
        const shown = this._notificationSettings.get_boolean(NOTIFICATIONS_KEY);
        this._notificationSettings.set_boolean(NOTIFICATIONS_KEY, !shown);
        this._refreshDoNotDisturbTile();
    }

    _refreshDoNotDisturbTile() {
        const quietNow = !!this._notificationSettings && !this._notificationSettings.get_boolean(NOTIFICATIONS_KEY);
        if (this._panelQuietIcon) {
            if (quietNow) this._panelQuietIcon.show();
            else this._panelQuietIcon.hide();
        }
        const tile = this._dndTile;
        if (!tile) return;
        setTileEnabled(tile, !!this._notificationSettings);
        if (!this._notificationSettings) return;
        const quiet = !this._notificationSettings.get_boolean(NOTIFICATIONS_KEY);
        const label = quiet ? _('Notifications hidden') : _('Disabled');
        setTileText(tile.subtitleLabel, label);
        setAccessibleName(tile.button, _('%s: %s').format(_('Do not disturb'), label));
        this._setSimpleTileState(tile, quiet, false);
    }

    _refreshDdc() {
        if (this._ddcListing || !GLib.file_test(DDC_HELPER, GLib.FileTest.IS_EXECUTABLE)) return;
        this._ddcListing = true;
        this._ddcAskedAt = GLib.get_monotonic_time();
        commandOutputAsync([DDC_HELPER, 'list'], DDC_LIST_TIMEOUT_S, (ok, stdout) => {
            this._ddcListing = false;
            if (this._removed) return;
            this._showDdcDisplays(ok ? ddcDisplays(stdout) : []);
        });
    }

    _showDdcDisplays(displays) {
        if (!this._ddcGroup) return;
        const buses = displays.map(display => display.bus).join(',');
        if (buses !== this._ddcBuses) {
            this._ddcBuses = buses;
            this._ddcGroup.destroy_all_children();
            this._ddcRows.clear();
            for (const display of displays) {
                const name = display.name
                    // Translators: accessible name of the brightness slider of an external monitor; %s is its model.
                    ? _('Brightness of %s').format(display.name)
                    : _('Monitor brightness');
                const row = createSliderRow('video-display-symbolic', name, display.percent, value => {
                    if (!this._updatingSliders) this._setDdcBrightness(display, value);
                });
                this._ddcRows.set(display.bus, row);
                this._ddcGroup.add_child(row.actor);
            }
        }
        for (const display of displays) {
            const row = this._ddcRows.get(display.bus);
            const write = this._ddcWrites.get(display.bus);
            if (!row || (write && (write.busy || write.pending !== null))) continue;
            this._updatingSliders = true;
            setSliderValue(row, display.percent / 100);
            this._updatingSliders = false;
        }
    }

    // DDC is slow: one write at a time for each monitor, and the last value wins.
    _setDdcBrightness(display, percent) {
        let write = this._ddcWrites.get(display.bus);
        if (!write) {
            write = { busy: false, pending: null };
            this._ddcWrites.set(display.bus, write);
        }
        write.pending = Math.max(0, Math.min(100, Math.round(percent)));
        if (write.busy) return;
        const send = () => {
            if (this._removed || write.pending === null) {
                write.busy = false;
                return;
            }
            const value = write.pending;
            write.pending = null;
            write.busy = true;
            spawnArgvChecked([DDC_HELPER, 'set', String(display.bus), String(value), String(display.max)], () => send());
        };
        send();
    }

    _volumeIconName(percent, muted) {
        if (muted || percent <= 0) return 'audio-volume-muted-symbolic';
        if (percent < 34) return 'audio-volume-low-symbolic';
        if (percent < 67) return 'audio-volume-medium-symbolic';
        return 'audio-volume-high-symbolic';
    }

    _onMixerStateChanged() {
        if (this._control.get_state() === Cvc.MixerControlState.READY) {
            this._audioAvailable = true;
            this._readOutput();
            this._readInput();
            this._refresh();
            this._syncVolumeKeys(true);
        } else {
            this._audioAvailable = false;
            this._audioDevices = { output: [], input: [] };
            this._readOutput();
            this._readInput();
            this._refresh();
        }
    }

    _readOutput() {
        if (this._output && this._outputVolumeChangedId) this._output.disconnect(this._outputVolumeChangedId);
        if (this._output && this._outputMutedChangedId) this._output.disconnect(this._outputMutedChangedId);
        this._outputVolumeChangedId = 0;
        this._outputMutedChangedId = 0;
        this._output = this._control.get_default_sink();
        if (this._output) {
            this._outputVolumeChangedId = this._output.connect('notify::volume', () => this._scheduleAudioSync());
            this._outputMutedChangedId = this._output.connect('notify::is-muted', () => this._scheduleAudioSync());
        }
        this._syncAudioUi();
    }

    _readInput() {
        if (this._input && this._inputVolumeChangedId) this._input.disconnect(this._inputVolumeChangedId);
        if (this._input && this._inputMutedChangedId) this._input.disconnect(this._inputMutedChangedId);
        this._inputVolumeChangedId = 0;
        this._inputMutedChangedId = 0;
        this._input = this._control.get_default_source();
        if (this._input) {
            this._inputVolumeChangedId = this._input.connect('notify::volume', () => this._scheduleAudioSync());
            this._inputMutedChangedId = this._input.connect('notify::is-muted', () => this._scheduleAudioSync());
        }
        this._syncAudioUi();
    }

    _onStreamAdded(control, id) {
        const stream = control.lookup_stream_id(id);
        if (stream instanceof Cvc.MixerSourceOutput) {
            this._streams.push({ id, type: 'SourceOutput' });
            this._recordingAppsNum++;
            this._refresh();
        }
    }

    _onStreamRemoved(control, id) {
        for (let i = 0; i < this._streams.length; i++) {
            if (this._streams[i].id === id) {
                if (this._streams[i].type === 'SourceOutput') {
                    this._recordingAppsNum = Math.max(0, this._recordingAppsNum - 1);
                }
                this._streams.splice(i, 1);
                this._refresh();
                break;
            }
        }
    }

    _initBrightness() {
        const generation = ++this._brightnessRequestGeneration;
        try {
            Interfaces.getDBusProxyAsync(BRIGHTNESS_BUS_NAME, Lang.bind(this, function (proxy, error) {
                if (this._removed || generation !== this._brightnessRequestGeneration) return;
                if (error || !proxy) {
                    this._disableBrightness();
                    return;
                }
                this._brightnessProxy = proxy;
                this._brightnessProxy.GetPercentageRemote(Lang.bind(this, function (value, getError) {
                    if (this._removed || generation !== this._brightnessRequestGeneration) return;
                    if (getError) {
                        this._disableBrightness();
                        return;
                    }
                    this._brightnessReady = true;
                    this._updateBrightness(value);
                    this._brightnessSignalId = this._brightnessProxy.connectSignal('Changed', () => this._readBrightness());
                }));
            }));
        } catch (e) {
            global.logError(e);
            this._disableBrightness();
        }
    }

    _disableBrightness() {
        this._brightnessReady = false;
        if (this._brightnessRow) {
            setSliderEnabled(this._brightnessRow, false);
            this._brightnessRow.actor.hide();
        }
    }

    _readBrightness() {
        if (this._removed || !this._brightnessReady || !this._brightnessProxy) return;
        if (this._brightnessSliderDragging || this._brightnessApplyId || this._brightnessInFlight) {
            this._scheduleBrightnessSync();
            return;
        }
        const generation = this._brightnessWriteGeneration;
        this._brightnessProxy.GetPercentageRemote(Lang.bind(this, function (value, error) {
            if (this._removed || error || generation !== this._brightnessWriteGeneration) return;
            this._brightnessPending = null;
            this._updateBrightness(value);
        }));
    }

    _updateBrightness(value) {
        const numericValue = Number(value);
        if (!Number.isFinite(numericValue) || numericValue < 0) {
            this._disableBrightness();
            return;
        }
        const percent = Math.max(0, Math.min(100, Math.round(numericValue)));
        setSliderEnabled(this._brightnessRow, true);
        if (!this._rowsAside.includes(this._brightnessRow.actor)) this._brightnessRow.actor.show();
        if (this._brightnessSliderDragging || this._brightnessApplyId || this._brightnessInFlight || this._brightnessPending !== null) return;
        this._updatingSliders = true;
        setSliderValue(this._brightnessRow, percent / 100);
        this._updatingSliders = false;
    }

    _setBrightnessSliderDragging(dragging) {
        this._brightnessSliderDragging = dragging;
        if (!dragging) this._scheduleBrightnessSync();
    }

    _scheduleBrightnessSync() {
        if (this._brightnessSyncId) Mainloop.source_remove(this._brightnessSyncId);
        this._brightnessSyncId = Mainloop.timeout_add(140, () => {
            this._brightnessSyncId = 0;
            if (!this._brightnessSliderDragging && !this._brightnessApplyId && !this._brightnessInFlight) this._readBrightness();
            return false;
        });
    }

    _setBrightness(value) {
        if (!this._brightnessReady || !this._brightnessProxy) {
            this._disableBrightness();
            return;
        }
        const percent = Math.max(0, Math.min(100, Math.round(value)));
        this._brightnessPending = percent;
        const generation = ++this._brightnessWriteGeneration;
        if (this._brightnessApplyId) Mainloop.source_remove(this._brightnessApplyId);
        this._brightnessApplyId = Mainloop.timeout_add(90, () => {
            this._brightnessApplyId = 0;
            if (this._removed || generation !== this._brightnessWriteGeneration || !this._brightnessProxy) return false;
            this._brightnessInFlight = true;
            this._brightnessProxy.SetPercentageRemote(percent, Lang.bind(this, function (_result, error) {
                if (this._removed || generation !== this._brightnessWriteGeneration) return;
                this._brightnessInFlight = false;
                if (error) global.logError(error);
                this._scheduleBrightnessSync();
            }));
            return false;
        });
    }

    _setTileLoading(tile, loading) {
        if (!tile.iconSlot) return;
        const frames = ['◐', '◓', '◑', '◒'];
        if (loading) {
            if (!tile.loadingLabel) {
                tile.loadingLabel = new St.Label({ text: frames[0], style_class: 'caramos-cc-loading-label' });
            }
            tile.iconSlot.set_child(tile.loadingLabel);
            if (!tile.loadingId) {
                tile.loadingFrame = 0;
                tile.loadingId = Mainloop.timeout_add(100, () => {
                    tile.loadingFrame = (tile.loadingFrame + 1) % frames.length;
                    tile.loadingLabel.set_text(frames[tile.loadingFrame]);
                    return true;
                });
            }
        } else {
            if (tile.loadingId) {
                Mainloop.source_remove(tile.loadingId);
                tile.loadingId = 0;
            }
            tile.loadingFrame = 0;
            tile.iconSlot.set_child(tile.icon);
            setIconNames(tile.icon, tile.normalIconName);
        }
    }

    _setSplitTileState(tile, active, loading) {
        tile.tile.set_style_class_name(
            `caramos-cc-split-tile${active ? ' caramos-cc-tile-active' : ''}${loading ? ' caramos-cc-loading' : ''}${tile.enabled === false ? ' caramos-cc-disabled' : ''}`
        );
        this._setTileLoading(tile, loading);
    }

    _setSimpleTileState(tile, active, loading) {
        tile.tile.set_style_class_name(
            `caramos-cc-simple-tile${active ? ' caramos-cc-tile-active' : ''}${loading ? ' caramos-cc-loading' : ''}${tile.enabled === false ? ' caramos-cc-disabled' : ''}`
        );
        this._setTileLoading(tile, loading);
    }

    _currentAppearance() {
        const read = (settings, key) => {
            try { return settings ? settings.get_string(key) : ''; } catch (e) { return ''; }
        };
        return {
            gtk: read(this._themeSettings, 'gtk-theme'),
            icons: read(this._themeSettings, 'icon-theme'),
            cursor: read(this._themeSettings, 'cursor-theme'),
            cinnamon: read(this._cinnamonThemeSettings, 'name'),
            colorScheme: read(this._portalSettings, 'color-scheme'),
        };
    }

    _onAppearanceChanged() {
        if (this._removed) return;
        this._appearanceStyles = loadAppearanceStyles();
        this._updateThemeClasses();
        this._refreshAppearanceTile();
        this._scheduleWallpaperForMode();
    }

    // A switch writes several keys (color scheme, GTK, icons, shell, cursor) and passes through mixed
    // states, so the wallpaper follows the mode only once the keys have settled, and so do the tray icons.
    _scheduleWallpaperForMode() {
        if (this._wallpaperModeId) Mainloop.source_remove(this._wallpaperModeId);
        this._wallpaperModeId = Mainloop.timeout_add(WALLPAPER_MODE_SETTLE_MS, () => {
            this._wallpaperModeId = 0;
            if (this._removed) return false;
            const dark = appearanceIsDark(this._appearanceStyles, this._currentAppearance());
            if (dark !== this._lastAppearanceDark) {
                this._lastAppearanceDark = dark;
                this._applyWallpaperForMode(dark);
            }
            this._refreshTrayIcons();
            return false;
        });
    }

    _refreshTrayIcons() {
        const current = this._currentAppearance();
        const args = trayRefreshArgs(this._trayAppearance, current);
        this._trayAppearance = current;
        if (args && GLib.file_test(TRAY_REFRESH, GLib.FileTest.IS_EXECUTABLE)) spawnArgvAsync([TRAY_REFRESH].concat(args));
    }

    _applyWallpaperForMode(dark) {
        if (!this._backgroundSettings) return;
        const marker = wallpaperMarkerPath();
        let savedUri = '';
        try {
            const [ok, bytes] = GLib.file_get_contents(marker);
            if (ok) savedUri = new TextDecoder('utf-8').decode(bytes).trim();
        } catch (e) { /* nothing remembered */ }
        const uri = shownWallpaperUri(this._backgroundSettings);
        let slideshow = false;
        try { slideshow = !!this._slideshowSettings && this._slideshowSettings.get_boolean('slideshow-enabled'); } catch (e) { /* schema variation */ }
        const listed = listedWallpaperState(this._backgroundSettings);
        if (listed) slideshow = listed.slideshow || listed.several;
        // A remembered wallpaper that no longer exists falls back to the light default.
        const remembered = savedUri && !uriPathExists(savedUri) ? LIGHT_DEFAULT_WALLPAPERS[0] : savedUri;
        const plan = planWallpaperSwitch(dark, {
            uri,
            savedUri: remembered,
            slideshow,
            darkAvailable: uriPathExists(DARK_DEFAULT_WALLPAPER),
        });
        try {
            if (plan.saved) {
                GLib.mkdir_with_parents(GLib.path_get_dirname(marker), 0o700);
                GLib.file_set_contents(marker, plan.saved);
            } else if (savedUri) {
                Gio.File.new_for_path(marker).delete(null);
            }
            if (plan.uri) {
                // On Cinnamon 6.8 the key can still hold this very picture while another is shown: the same value again
                // would be no change, and Cinnamon would not hear of it.
                if (listed && this._backgroundSettings.get_string('picture-uri') === plan.uri) {
                    this._backgroundSettings.set_string('picture-uri', '');
                }
                this._backgroundSettings.set_string('picture-uri', plan.uri);
                // Keep the GNOME key in step when it mirrored the Cinnamon one (as CaramOS sets it up).
                if (this._gnomeBackgroundSettings && this._gnomeBackgroundSettings.get_string('picture-uri') === uri) {
                    this._gnomeBackgroundSettings.set_string('picture-uri', plan.uri);
                }
            }
        } catch (e) {
            global.logError(e);
        }
    }

    _accentChoice() {
        try {
            return this._accentSettings ? this._accentSettings.get_string(ACCENT_KEY) : 'auto';
        } catch (e) {
            return 'auto';
        }
    }

    _customAccentColor() {
        try {
            const color = this._accentSettings ? this._accentSettings.get_string(ACCENT_CUSTOM_KEY) : '';
            return parseHexColor(color) ? color.toLowerCase() : ACCENTS[0].color;
        } catch (e) {
            return ACCENTS[0].color;
        }
    }

    _currentAccentKey() {
        const choice = this._accentChoice();
        if (choice === 'custom') return 'custom';
        const look = ACCENTS.some(accent => accent.key === choice) ? null : activeLook();
        if (look && look.accent) return look.accent;
        return accentKeyFor(choice, this._appearanceStyles, this._currentAppearance());
    }

    // The colour of 'auto': a look of CaramOS Looks brings its own (design 7.13), else the theme's.
    _themedAccentKey() {
        const look = activeLook();
        if (look && look.accent) return look.accent;
        return accentFromAppearance(this._appearanceStyles, this._currentAppearance());
    }

    _applyAccentClass(actor) {
        actor = actor || (this.menu && this.menu.actor);
        if (!actor) return;
        const key = this._currentAccentKey();
        const color = this._customAccentColor();
        const loaded = key === 'custom' && this._loadCustomAccent(color);
        ACCENTS.forEach(accent => actor.remove_style_class_name(`caramos-cc-accent-${accent.key}`));
        if (this._customAccentClass) actor.remove_style_class_name(this._customAccentClass);
        this._customAccentClass = null;
        if (loaded) {
            this._customAccentClass = customAccentClass(color);
            actor.add_style_class_name(this._customAccentClass);
        } else if (key !== 'orange' && key !== 'custom') {
            actor.add_style_class_name(`caramos-cc-accent-${key}`);
        }
        if (key !== 'custom') this._unloadCustomAccent();
        this._refreshAccentTile();
    }

    // Write the stylesheet of a picked colour and load it into the current theme; true when it is in use.
    _loadCustomAccent(color) {
        let theme = null;
        try {
            theme = this._themeContext ? this._themeContext.get_theme() : null;
        } catch (e) {
            theme = null;
        }
        if (!theme) return false;
        const dir = GLib.build_filenamev([GLib.get_user_cache_dir(), 'caramos-control-center']);
        const path = GLib.build_filenamev([dir, `accent-${color.slice(1)}.css`]);
        if (path === this._customAccentPath && theme === this._customAccentTheme) return true;
        try {
            GLib.mkdir_with_parents(dir, 0o755);
            GLib.file_set_contents(path, customAccentCss(color));
            theme.load_stylesheet(path);
        } catch (e) {
            global.logError(e);
            return false;
        }
        const old = { path: this._customAccentPath, theme: this._customAccentTheme };
        this._customAccentPath = path;
        this._customAccentTheme = theme;
        if (old.path && (old.path !== path || old.theme !== theme)) {
            try { if (old.theme) old.theme.unload_stylesheet(old.path); } catch (e) { /* that theme is gone */ }
            if (old.path !== path) this._deleteFile(old.path);
        }
        return true;
    }

    _unloadCustomAccent() {
        if (!this._customAccentPath) return;
        try {
            if (this._customAccentTheme) this._customAccentTheme.unload_stylesheet(this._customAccentPath);
        } catch (e) { /* the theme is gone */ }
        this._deleteFile(this._customAccentPath);
        this._customAccentPath = null;
        this._customAccentTheme = null;
    }

    _deleteFile(path) {
        try {
            Gio.File.new_for_path(path).delete(null);
        } catch (e) { /* already gone */ }
    }

    _refreshAccentTile() {
        const tile = this._accentTile;
        if (!tile) return;
        const key = this._currentAccentKey();
        // Translators: subtitle of the accent colour tile for a colour picked with the colour chooser.
        const name = key === 'custom' ? _('Custom colour') : accentName(key);
        // Translators: subtitle of the accent colour tile when the colour follows the theme; %s is a colour name.
        const label = this._accentChoice() === 'auto' ? _('%s · from the theme').format(name) : name;
        setTileText(tile.subtitleLabel, label);
        setAccessibleName(tile.button, _('%s: %s').format(_('Accent colour'), label));
    }

    _onAccentChanged() {
        this._applyAccentClass();
        if (this._expandedKind === 'accent' && this._expandedPanel && this._expandedPanel.visible) this._fillAccentList();
    }

    _openAccentPanel() {
        this._toggleInlinePanel('accent', 'applications-graphics-symbolic', _('Accent colour'),
            body => this._fillAccentList(body), this._powerRow);
    }

    // The list stays open after a choice, so colours can be tried one after another.
    _fillAccentList(body) {
        body = body || this._expandedBody;
        if (!body) return;
        const restoreFocus = this._parkInlineFocus(body);
        body.destroy_all_children();
        const choice = this._accentChoice();
        const list = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-inline-list' });
        const themed = this._themedAccentKey();
        const auto = choice !== 'custom' && !ACCENTS.some(accent => accent.key === choice);
        // Translators: first choice of the accent colour list: use the colour of the current theme.
        list.add_child(createAccentRow(accentColor(themed), _('Follow the theme'), auto, () => this._setAccent('auto')).actor);
        list.add_child(createAccentSwatches(choice, key => this._setAccent(key)));
        // Translators: last row of the accent colour list; opens a colour chooser for any colour.
        list.add_child(createAccentRow(this._customAccentColor(), _('Other colour…'), choice === 'custom', () => {
            this.menu.close();
            spawnAllowed('accentPicker');
        }).actor);
        body.add_child(list);
        restoreFocus();
    }

    _setAccent(choice) {
        if (!this._accentSettings) return;
        try {
            this._accentSettings.set_string(ACCENT_KEY, choice);
        } catch (e) {
            global.logError(e);
        }
    }

    _refreshAppearanceTile() {
        const tile = this._darkModeTile;
        if (!tile) return;
        const available = !!this._themeSettings && (!!this._portalSettings || this._appearanceStyles.length > 0);
        setTileEnabled(tile, available);
        if (!available) {
            setTileText(tile.subtitleLabel, _('Unavailable'));
            this._setSimpleTileState(tile, false, false);
            return;
        }
        const pending = this._appearancePending !== null;
        const look = pending ? null : activeLook();
        const dark = pending ? this._appearancePending
            : look ? look.dark : appearanceIsDark(this._appearanceStyles, this._currentAppearance());
        const label = dark ? _('Enabled') : _('Disabled');
        // A CaramOS Looks look switches by its engine, some seconds: "Đang đổi…" with the spinner until it is done.
        setTileText(tile.subtitleLabel, pending ? _('Changing…') : label);
        setAccessibleName(tile.button, _('%s: %s').format(_('Dark mode'), label));
        this._setSimpleTileState(tile, dark, pending);
    }

    _refreshLookTile(look) {
        const tile = this._lookTile;
        if (!tile) return;
        if (look === undefined) look = activeLook();
        const name = look ? look.name : 'CaramOS';
        setTileText(tile.subtitleLabel, name);
        setAccessibleName(tile.button, _('%s: %s').format(_('CaramOS Looks'), name));
    }

    // A CaramOS Looks look: its engine switches the whole look to its light or dark half (and Hoàn tác can take it back).
    // That takes several seconds; the tile shows the new state meanwhile.
    _switchLookVariant(wantDark) {
        if (!this._runLookEngine(['variant', wantDark ? 'dark' : 'light'], () => {
            this._appearancePending = null;
            this._onAppearanceChanged();
        })) return;
        this._appearancePending = wantDark;
        this._refreshAppearanceTile();
    }

    // Runs the look engine (it takes several seconds); done() once it ends, unless the applet went away. False when
    // it could not start.
    _runLookEngine(args, done) {
        let pid = 0;
        try {
            [, pid] = GLib.spawn_async(null, ['python3', '-I', LOOK_ENGINE, ...args],
                null, GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.DO_NOT_REAP_CHILD, null);
        } catch (e) {
            global.logError(e);
            return false;
        }
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, pid, () => {
            GLib.spawn_close_pid(pid);
            if (!this._removed) done();
        });
        return true;
    }

    _toggleDarkMode() {
        if (!this._themeSettings || this._appearancePending !== null) return;
        const look = activeLook();
        if (look) {
            this._switchLookVariant(!look.dark);
            return;
        }
        this._appearanceStyles = loadAppearanceStyles();
        const current = this._currentAppearance();
        const wantDark = !appearanceIsDark(this._appearanceStyles, current);
        const plan = planAppearanceSwitch(this._appearanceStyles, current, wantDark);
        this._appearancePending = wantDark;
        this._refreshAppearanceTile();
        // Same order as Cinnamon Settings: color scheme first, then GTK, icons, shell and cursor.
        try {
            if (this._portalSettings) this._portalSettings.set_string('color-scheme', plan.colorScheme);
            if (plan.variant) {
                this._themeSettings.set_string('gtk-theme', plan.variant.gtk);
                if (!plan.keep.icons) this._themeSettings.set_string('icon-theme', plan.variant.icons);
                if (this._cinnamonThemeSettings) this._cinnamonThemeSettings.set_string('name', plan.variant.cinnamon);
                if (!plan.keep.cursor) this._themeSettings.set_string('cursor-theme', plan.variant.cursor);
            }
        } catch (e) {
            global.logError(e);
        }
        this._addOneShot(APPEARANCE_SETTLE_MS, () => {
            this._appearancePending = null;
            this._onAppearanceChanged();
        });
    }

    _toggleNightLight() {
        if (!this._nightLightSettings) return;
        const enabled = this._nightLightSettings.get_boolean(NIGHT_LIGHT_KEY);
        const target = !enabled;
        this._setSimpleTileState(this._nightLightTile, target, true);
        this._nightLightSettings.set_boolean(NIGHT_LIGHT_KEY, target);
        this._addOneShot(1000, () => this._refresh());
    }

    _openSettings(command) {
        ccDebug('menu-close-explicit-open-settings', { menuOpen: !!(this.menu && this.menu.isOpen) });
        if (this.menu && this.menu.isOpen) this.menu.close();
        spawnAllowed(command);
    }

    _toggleWifi() {
        const state = this._wifiBackend ? this._wifiBackend.snapshot() : null;
        if (!state || !state.available || !state.hardwareEnabled) {
            this._openSettings('networkSettings');
            return;
        }
        const target = !state.enabled;
        this._wifiPendingTarget = target;
        setTileText(this._wifiTile.subtitleLabel, target ? _('On') : _('Off'));
        this._setSplitTileState(this._wifiTile, target, true);
        if (!this._wifiBackend.setEnabled(target)) {
            this._wifiPendingTarget = null;
            this._onWifiStateChanged(state);
        }
    }

    _onWifiStateChanged(state) {
        this._wifiState = state;
        if (!this._wifiTile) return;
        if (this._wifiPendingTarget !== null && state.enabled === this._wifiPendingTarget) this._wifiPendingTarget = null;
        const active = state.networks.find(network => network.active) || null;
        const pending = this._wifiPendingTarget !== null;
        const renderedEnabled = pending ? this._wifiPendingTarget : state.enabled;
        setTileEnabled(this._wifiTile, state.available && state.hardwareEnabled);
        setTileText(this._wifiTile.subtitleLabel, !state.available ? _('No device')
                : !state.hardwareEnabled ? _('Blocked by hardware')
                    : pending ? (this._wifiPendingTarget ? _('On') : _('Off'))
                        : !state.enabled ? _('Off')
                            : active ? active.ssid : _('On')
        );
        this._setSplitTileState(
            this._wifiTile,
            !!(state.available && state.hardwareEnabled && renderedEnabled),
            pending || state.scanning
        );
        if (this._expandedKind === 'wifi' && this._expandedBody) this._scheduleWifiListRefresh();
    }

    _onBluezStateChanged(state) {
        this._bluezState = state;
        if (!this._bluetoothTile) return;
        const powered = !!(state.available && state.adapter && state.adapter.powered);
        setTileEnabled(this._bluetoothTile, state.available);
        this._setBluetoothUi(powered);
        if (this._expandedKind === 'bluetooth' && this._expandedBody) this._scheduleBluetoothListRefresh();
    }

    _setBluetoothUi(powered) {
        this._bluetoothPowered = powered;
        if (!this._bluetoothTile) return;
        setTileText(this._bluetoothTile.subtitleLabel, powered ? _('On') : _('Off'));
        this._setSplitTileState(this._bluetoothTile, powered, false);
    }

    _watchBluetoothStatus() {
        try {
            this._bluetoothSignalId = Gio.DBus.session.signal_subscribe(
                'org.blueman.Applet',
                'org.blueman.Applet',
                'BluetoothStatusChanged',
                '/org/blueman/Applet',
                null,
                Gio.DBusSignalFlags.NONE,
                (_connection, _sender, _objectPath, _interfaceName, _signalName, parameters) => {
                    const unpacked = parameters.deep_unpack();
                    if (unpacked.length > 0) this._setBluetoothUi(!!unpacked[0]);
                }
            );
        } catch (e) {
            global.logError(e);
        }
    }

    _toggleBluetooth() {
        const bluezState = this._bluezBackend ? this._bluezBackend.snapshot() : null;
        if (bluezState && bluezState.available && bluezState.adapter) {
            const target = !bluezState.adapter.powered;
            setTileText(this._bluetoothTile.subtitleLabel, target ? _('On') : _('Off'));
            this._setSplitTileState(this._bluetoothTile, target, true);
            if (!this._bluezBackend.setPowered(target)) {
                this._setBluetoothUi(bluezState.adapter.powered);
            }
            return;
        }
        this._openSettings('bluetoothSettings');
    }

    _normalizeVpnType(type) {
        const normalized = String(type || '').toLowerCase();
        if (normalized === 'wireguard') return 'wireguard';
        if (normalized === 'vpn') return 'vpn';
        return '';
    }

    _parseVpnState(activeOutput, savedOutput) {
        const activeByUuid = {};
        activeOutput.split('\n').forEach(line => {
            const fields = this._splitNmcliEscaped(line);
            const type = this._normalizeVpnType(fields[2]);
            if (!type || !fields[0]) return;
            activeByUuid[fields[0]] = true;
        });

        const profiles = [];
        savedOutput.split('\n').forEach(line => {
            const fields = this._splitNmcliEscaped(line);
            const type = this._normalizeVpnType(fields[2]);
            if (!type || !fields[0]) return;
            profiles.push({
                uuid: fields[0],
                name: fields[1] || _('VPN'),
                type,
                active: !!activeByUuid[fields[0]],
            });
        });
        profiles.sort((left, right) => {
            if (left.active !== right.active) return left.active ? -1 : 1;
            return left.name.localeCompare(right.name);
        });
        return profiles;
    }

    _queryVpnState(showLoading) {
        this._vpnAskedAt = GLib.get_monotonic_time();
        const networkAvailable = this._networkBackend && this._networkBackend.available;
        if (!networkAvailable || !commandExists('nmcli')) {
            this._vpnQueryGeneration++;
            this._vpnQueryInFlight = false;
            this._vpnRefreshQueued = false;
            this._setVpnUi({ available: false, loading: false, profiles: [], error: '' });
            return;
        }
        if (this._vpnQueryInFlight) {
            this._vpnRefreshQueued = true;
            return;
        }

        const generation = ++this._vpnQueryGeneration;
        this._vpnQueryInFlight = true;
        this._setVpnUi({ ...this._vpnState, available: true, loading: showLoading === true });
        commandOutputAsync([
            'nmcli', '-t', '--escape', 'yes', '-f', 'UUID,NAME,TYPE', 'connection', 'show', '--active'
        ], 2, (activeOk, activeOutput, activeError) => {
            if (this._removed || generation !== this._vpnQueryGeneration) return;
            if (!activeOk) {
                this._finishVpnQuery(generation, null, activeError);
                return;
            }
            commandOutputAsync([
                'nmcli', '-t', '--escape', 'yes', '-f', 'UUID,NAME,TYPE', 'connection', 'show'
            ], 2, (savedOk, savedOutput, savedError) => {
                if (this._removed || generation !== this._vpnQueryGeneration) return;
                const profiles = savedOk ? this._parseVpnState(activeOutput, savedOutput) : null;
                this._finishVpnQuery(generation, profiles, savedError);
            });
        });
    }

    _finishVpnQuery(generation, profiles, error) {
        if (this._removed || generation !== this._vpnQueryGeneration) return;
        this._vpnQueryInFlight = false;
        const networkAvailable = this._networkBackend && this._networkBackend.available;
        this._setVpnUi({
            available: !!networkAvailable,
            loading: false,
            profiles: profiles || [],
            error: profiles ? '' : error || _('Could not read the VPN status'),
        });
        if (this._vpnRefreshQueued) {
            this._vpnRefreshQueued = false;
            this._queryVpnState(false);
        }
    }

    _splitNmcliEscaped(line) {
        const fields = [];
        let value = '';
        let escaped = false;
        for (let i = 0; i < String(line || '').length; i++) {
            const character = line[i];
            if (escaped) {
                value += character;
                escaped = false;
            } else if (character === '\\') {
                escaped = true;
            } else if (character === ':') {
                fields.push(value);
                value = '';
            } else {
                value += character;
            }
        }
        if (escaped) value += '\\';
        fields.push(value);
        return fields;
    }

    _setVpnUi(state) {
        if (this._vpnState && this._vpnState.error && !state.error) state.error = this._vpnState.error;
        this._vpnState = state;
        if (!this._vpnTile) return;
        const active = state.profiles.filter(profile => profile.active);
        setTileEnabled(this._vpnTile, state.available);
        setTileText(this._vpnTile.subtitleLabel, !state.available ? _('Unavailable')
                : active.length === 1 ? active[0].name
                    : active.length > 1 ? ngettext('%d active connection', '%d active connections', active.length).format(active.length)
                        : state.profiles.length ? _('Not connected') : _('No profiles')
        );
        this._setSplitTileState(this._vpnTile, active.length > 0, this._vpnActionPending || state.loading);
        if (active.length) this._panelVpnIcon.show();
        else this._panelVpnIcon.hide();
        if (this._expandedKind === 'vpn' && this._expandedBody) this._fillVpnList(this._expandedBody);
    }

    _refreshVpnState(showLoading) {
        this._queryVpnState(showLoading === true);
    }

    _toggleVpn() {
        if (!this._vpnState.available) {
            this._openSettings('vpnSettings');
            return;
        }
        const active = this._vpnState.profiles.filter(profile => profile.active);
        if (active.length === 1) {
            this._setVpnProfileActive(active[0], false);
            return;
        }
        if (active.length > 1) {
            this._openVpnOverlay();
            return;
        }
        this._openVpnOverlay();
    }

    _setVpnProfileActive(profile, active) {
        if (!profile || !profile.uuid || this._vpnActionPending) return;
        this._vpnActionPending = true;
        this._setSplitTileState(this._vpnTile, active, true);
        spawnArgvChecked(['nmcli', 'connection', active ? 'up' : 'down', 'uuid', profile.uuid], (success, error) => {
            this._vpnActionPending = false;
            this._vpnState.error = success ? '' : error || _('Could not change the VPN connection');
            this._refreshVpnState();
            if (success) this._scheduleVpnRefresh();
        });
    }

    _scheduleVpnRefresh() {
        if (this._vpnRefreshId) Mainloop.source_remove(this._vpnRefreshId);
        this._vpnRefreshId = Mainloop.timeout_add_seconds(1, () => {
            this._vpnRefreshId = 0;
            this._refreshVpnState();
            return false;
        });
    }

    _vpnProfileSubtitle(profile) {
        return profile.active
            ? profile.type === 'wireguard' ? _('WireGuard active') : _('Active')
            : profile.type === 'wireguard' ? _('WireGuard') : _('Disconnected');
    }

    _fillVpnList(body) {
        body = body || this._expandedBody;
        if (!body) return;
        const restoreFocus = this._parkInlineFocus(body);
        body.destroy_all_children();
        const state = this._vpnState;
        const list = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-inline-list' });
        if (!state.available) {
            list.add_child(new St.Label({ text: _('NetworkManager unavailable'), style_class: 'caramos-cc-expand-empty' }));
        } else if (state.loading && !state.profiles.length) {
            list.add_child(new St.Label({ text: _('Reading VPN profiles…'), style_class: 'caramos-cc-expand-empty' }));
        } else if (state.error) {
            list.add_child(new St.Label({ text: state.error, style_class: 'caramos-cc-expand-empty' }));
            list.add_child(createIconRow('view-refresh-symbolic', _('Try again'), null, () => this._refreshVpnState()));
        } else if (!state.profiles.length) {
            list.add_child(new St.Label({ text: _('No VPN profiles'), style_class: 'caramos-cc-expand-empty' }));
        } else {
            state.profiles.slice(0, VPN_LIST_LIMIT).forEach(profile => {
                const button = createIconRow(
                    profile.type === 'wireguard' ? 'network-vpn-symbolic' : 'network-vpn-symbolic',
                    `${profile.name} · ${this._vpnProfileSubtitle(profile)}`,
                    profile.active ? 'object-select-symbolic' : null,
                    () => this._setVpnProfileActive(profile, !profile.active)
                );
                list.add_child(button);
            });
        }
        body.add_child(list);
        body.add_child(new St.Widget({ style_class: 'caramos-cc-expand-separator' }));
        body.add_child(createIconRow('preferences-system-symbolic', _('Open VPN settings'), null, () => {
            this._closeInlinePanel();
            spawnAllowed('vpnSettings');
        }));
        restoreFocus();
    }

    _openVpnOverlay() {
        this._toggleInlinePanel('vpn', 'network-vpn-symbolic', _('VPN'), body => this._fillVpnList(body), this._connectionsRow);
    }

    _openEthernetOverlay() {
        this._toggleInlinePanel('ethernet', 'network-wired-symbolic', _('Wired network'), body => {
            this._fillEthernetList(body);
        }, this._networkRow);
    }

    _networkDetailText(label, value) {
        return value ? _('%s: %s').format(label, value) : '';
    }

    _fillEthernetList(body) {
        body = body || this._expandedBody;
        if (!body) return;
        body.destroy_all_children();
        const state = this._readNetworkState();
        const devices = state.devices.filter(device => device.type === 'ethernet');
        const list = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-inline-list' });
        if (!state.available) {
            list.add_child(new St.Label({ text: _('NetworkManager unavailable'), style_class: 'caramos-cc-expand-empty' }));
        } else if (!devices.length) {
            list.add_child(new St.Label({ text: _('No wired network devices'), style_class: 'caramos-cc-expand-empty' }));
        } else {
            devices.forEach(device => {
                const deviceName = device.device || _('Wired network');
                // Translators: %s is a network interface name; marks the device that carries the default route.
                const deviceLabel = device.device === state.defaultDevice ? _('%s · default route').format(deviceName) : deviceName;
                list.add_child(createIconRow(
                    device.active ? 'network-wired-symbolic' : 'network-wired-disconnected-symbolic',
                    deviceLabel,
                    device.active ? 'object-select-symbolic' : null,
                    () => this._openSettings('networkSettings')
                ));
                const lines = [
                    this._networkDetailText(_('Status'), networkDeviceStateText(device.state)),
                    this._networkDetailText(_('Profile'), device.connection),
                    this._networkDetailText(_('Link'), device.carrier === null ? '' : device.carrier ? _('Signal detected') : _('No signal')),
                    this._networkDetailText(_('Speed'), device.speed ? `${device.speed} Mb/s` : ''),
                    this._networkDetailText(_('Address'), device.addresses.join(', ')),
                    this._networkDetailText(_('Gateway'), device.gateway),
                    this._networkDetailText(_('DNS'), device.dns.join(', ')),
                ].filter(Boolean);
                if (lines.length) {
                    list.add_child(new St.Label({
                        text: lines.join('\n'),
                        style_class: 'caramos-cc-expand-empty',
                        x_align: Clutter.ActorAlign.START,
                    }));
                }
            });
        }
        body.add_child(list);
        body.add_child(new St.Widget({ style_class: 'caramos-cc-expand-separator' }));
        if (state.connectivity === 2 || state.connectivity === 3) {
            body.add_child(createIconRow('web-browser-symbolic', _('Open network sign-in page'), null, () => {
                this._closeInlinePanel();
                spawnArgvAsync(['xdg-open', 'http://nmcheck.gnome.org/']);
            }));
        }
        body.add_child(createIconRow('preferences-system-symbolic', _('Open network settings'), null, () => {
            this._closeInlinePanel();
            spawnAllowed('networkSettings');
        }));
    }

    _openWifiOverlay() {
        this._toggleInlinePanel('wifi', 'network-wireless-symbolic', _('Wi‑Fi'), body => {
            if (this._wifiBackend) this._wifiBackend.requestScan();
            this._fillWifiList(body);
        }, this._networkRow);
    }

    _openBluetoothOverlay() {
        this._toggleInlinePanel('bluetooth', 'bluetooth-symbolic', _('Bluetooth'), body => {
            const state = this._bluezBackend ? this._bluezBackend.snapshot() : null;
            if (state && state.available && state.adapter && state.adapter.powered && !state.adapter.discovering) {
                this._bluezBackend.startDiscovery();
            }
            this._fillBluetoothList(body);
        }, this._connectionsRow);
    }

    // What the open Wi-Fi list draws: a change in anything else (a strength within the same bars) leaves it as it is.
    _wifiListSignature() {
        const state = this._wifiBackend ? this._wifiBackend.snapshot() : null;
        if (!state || !state.available) return 'unavailable';
        return JSON.stringify([
            !!state.hardwareEnabled,
            !!state.enabled,
            state.networks.length ? false : !!state.scanning,
            state.networks.slice(0, WIFI_LIST_LIMIT).map(network => [
                network.ssid, wifiSignalIcon(network.strength, network.secure), !!network.active]),
        ]);
    }

    _scheduleWifiListRefresh() {
        if (this._wifiRefreshId) return;
        this._wifiRefreshId = Mainloop.timeout_add(WIFI_LIST_REFRESH_MS, () => {
            this._wifiRefreshId = 0;
            if (this._removed || this._expandedKind !== 'wifi' || !this._expandedBody) return false;
            if (this._wifiListSignature() !== this._wifiRenderSignature) this._fillWifiList(this._expandedBody);
            return false;
        });
    }

    _fillWifiList(body) {
        body = body || this._expandedBody;
        if (!body) return;
        const restoreFocus = this._parkInlineFocus(body);
        body.destroy_all_children();
        this._wifiRenderSignature = this._wifiListSignature();

        const state = this._wifiBackend ? this._wifiBackend.snapshot() : null;
        const list = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-inline-list' });
        if (!state || !state.available) {
            list.add_child(new St.Label({ text: _('No Wi‑Fi device'), style_class: 'caramos-cc-expand-empty' }));
        } else if (!state.hardwareEnabled) {
            list.add_child(new St.Label({ text: _('Wi‑Fi is blocked by hardware'), style_class: 'caramos-cc-expand-empty' }));
        } else if (!state.enabled) {
            list.add_child(new St.Label({ text: _('Wi‑Fi is off'), style_class: 'caramos-cc-expand-empty' }));
        } else if (!state.networks.length) {
            list.add_child(new St.Label({
                text: state.scanning ? _('Searching for Wi‑Fi networks…') : _('No Wi‑Fi networks found'),
                style_class: 'caramos-cc-expand-empty',
            }));
        } else {
            state.networks.slice(0, WIFI_LIST_LIMIT).forEach(network => {
                list.add_child(createIconRow(
                    wifiSignalIcon(network.strength, network.secure),
                    network.ssid,
                    network.active ? 'object-select-symbolic' : null,
                    () => this._onWifiNetworkClicked(network)
                ));
            });
        }
        body.add_child(list);
        body.add_child(new St.Widget({ style_class: 'caramos-cc-expand-separator' }));
        if (state && state.available && state.enabled) {
            body.add_child(createIconRow('view-refresh-symbolic', _('Scan for Wi‑Fi networks again'), null, () => {
                if (this._wifiBackend) this._wifiBackend.requestScan();
            }));
        }
        body.add_child(createIconRow('preferences-system-symbolic', _('Open network settings'), null, () => {
            this._closeInlinePanel();
            spawnAllowed('networkSettings');
        }));
        restoreFocus();
    }

    // The network a row was drawn for, as NetworkManager has it now: the open list is drawn again only when what it
    // shows changes, so its access points and saved profiles may have changed since; null once it is gone.
    _currentWifiNetwork(shown) {
        const state = this._wifiBackend ? this._wifiBackend.snapshot() : null;
        if (!state || !state.networks || !shown) return null;
        return state.networks.find(network => network.key === shown.key) || null;
    }

    // Connect or disconnect as the row showed it; its access point and profiles as they are now.
    _onWifiNetworkClicked(shown) {
        if (!this._wifiBackend || !shown) return;
        const network = this._currentWifiNetwork(shown);
        // Gone, or connected or disconnected since the row was drawn (NetworkManager marks the network active as soon
        // as it starts connecting, before the list is drawn again: a double click would connect, then disconnect).
        // The list as it is now, and nothing done.
        if (!network || !!network.active !== !!shown.active) {
            this._fillWifiList(this._expandedBody);
            return;
        }
        if (!network.active && network.secure && !network.saved) {
            this._closeInlinePanel();
            this._openSettings('networkSettings');
            return;
        }
        this._wifiActionPending = true;
        this._setSplitTileState(this._wifiTile, !network.active, true);
        if (!this._wifiBackend.activate(network)) {
            this._wifiPendingTarget = null;
            this._openSettings('networkSettings');
        }
    }

    _bluetoothListSignature() {
        const state = this._bluezBackend ? this._bluezBackend.snapshot() : null;
        if (!state || !state.available) return 'unavailable';
        const adapter = state.adapter || {};
        return JSON.stringify([
            !!adapter.powered,
            !!adapter.discovering,
            state.devices.slice(0, BT_LIST_LIMIT).map(device => [device.path, device.name, !!device.connected, device.battery]),
        ]);
    }

    // Rebuild the open Bluetooth list at most once per BT_LIST_REFRESH_MS, and only when what it shows changed.
    _scheduleBluetoothListRefresh() {
        if (this._bluetoothRefreshId) return;
        this._bluetoothRefreshId = Mainloop.timeout_add(BT_LIST_REFRESH_MS, () => {
            this._bluetoothRefreshId = 0;
            if (this._removed || this._expandedKind !== 'bluetooth' || !this._expandedBody) return false;
            if (this._bluetoothListSignature() !== this._bluetoothRenderSignature) this._fillBluetoothList(this._expandedBody);
            return false;
        });
    }

    _fillBluetoothList(body) {
        body = body || this._expandedBody;
        if (!body) return;
        const restoreFocus = this._parkInlineFocus(body);
        body.destroy_all_children();
        this._bluetoothRenderSignature = this._bluetoothListSignature();

        const bluezState = this._bluezBackend ? this._bluezBackend.snapshot() : null;
        // Off: nothing to search with and nothing to connect, as the Wi-Fi list says it. The tile switches it on.
        const off = !!(bluezState && bluezState.available && !(bluezState.adapter && bluezState.adapter.powered));
        const bluezDevices = bluezState && bluezState.available && !off ? bluezState.devices : [];
        const list = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-inline-list' });
        if (bluezState && bluezState.adapter && bluezState.adapter.discovering) {
            list.add_child(new St.Label({
                text: _('Searching for Bluetooth devices…'),
                style_class: 'caramos-cc-expand-empty',
            }));
        }

        if (bluezDevices.length) {
            bluezDevices.slice(0, BT_LIST_LIMIT).forEach(device => {
                const label = device.battery === null ? device.name : `${device.name} · ${device.battery}%`;
                list.add_child(createIconRow(
                    'bluetooth-symbolic',
                    label,
                    device.connected ? 'object-select-symbolic' : null,
                    () => this._onBluezDeviceClicked(device)
                ));
            });
        } else {
            list.add_child(new St.Label({
                text: off ? _('Bluetooth is off')
                    : bluezState && bluezState.available ? _('No available or connected devices')
                        : _('BlueZ unavailable; open Bluetooth settings'),
                style_class: 'caramos-cc-expand-empty',
            }));
        }

        body.add_child(list);
        body.add_child(new St.Widget({ style_class: 'caramos-cc-expand-separator' }));
        const discovering = !!(bluezState && bluezState.adapter && bluezState.adapter.discovering);
        if (bluezState && bluezState.available && !off) {
            body.add_child(createIconRow(
                discovering ? 'media-playback-stop-symbolic' : 'view-refresh-symbolic',
                discovering ? _('Stop searching') : _('Search for new devices'),
                null,
                () => {
                    if (!this._bluezBackend) return;
                    if (discovering) this._bluezBackend.stopDiscovery();
                    else this._bluezBackend.startDiscovery();
                }
            ));
        }
        body.add_child(createIconRow('preferences-system-symbolic', _('Bluetooth settings'), null, () => {
            this._closeInlinePanel();
            spawnAllowed('bluetoothSettings');
        }));
        restoreFocus();
    }

    _onBluezDeviceClicked(device) {
        if (!this._bluezBackend) return;
        this._bluezBackend.callDevice(device, device.connected ? 'Disconnect' : 'Connect');
    }

    _refresh() {
        const battery = this._readBatteryStatus();
        const networkState = this._renderNetworkState();
        if (battery.available) {
            this._panelBatteryLabel.set_text(battery.percentText);
            this._panelBatteryIcon.set_gicon(Gio.icon_new_for_string(battery.icon));
            this._panelBattery.show();
            if (this._batteryPill) {
                this._batteryPill.get_child().get_children()[0].set_gicon(Gio.icon_new_for_string(battery.icon));
                this._updateBatteryUi(this._powerState.battery);
                this._batteryPill.show();
            }
        } else {
            this._panelBattery.hide();
            if (this._batteryPill) this._batteryPill.hide();
        }

        const volume = this._streamPercent(this._output);
        const mic = this._streamPercent(this._input);
        setSliderEnabled(this._volumeRow, this._audioAvailable && this._output !== null);
        setSliderEnabled(this._micRow, this._audioAvailable && this._input !== null);
        this._refreshAudioDeviceUi('output');
        this._refreshAudioDeviceUi('input');
        this._syncAudioUi();
        if (this._audioSliderDragging.output || this._audioSliderDragging.input) {
            // Keep local drag position stable while backend emits Cvc notifications.
        } else {
            this._scheduleAudioSync();
        }

        if (this._recordingAppsNum > 0) this._panelMicIcon.show();
        else this._panelMicIcon.hide();

        const bluezState = this._bluezBackend ? this._bluezBackend.snapshot() : null;
        const hasBluetooth = !!(bluezState && bluezState.available && bluezState.adapter);
        setTileEnabled(this._bluetoothTile, hasBluetooth);
        if (hasBluetooth) {
            this._setBluetoothUi(!!bluezState.adapter.powered);
        } else {
            setTileText(this._bluetoothTile.subtitleLabel, _('Unavailable'));
            this._setSplitTileState(this._bluetoothTile, false, false);
        }

        setTileEnabled(this._nightLightTile, this._nightLightSettings !== null);
        if (this._nightLightSettings) {
            const enabled = this._nightLightSettings.get_boolean(NIGHT_LIGHT_KEY);
            setTileText(this._nightLightTile.subtitleLabel, enabled ? _('Enabled') : _('Disabled'));
            this._setSimpleTileState(this._nightLightTile, enabled, false);
        } else {
            setTileText(this._nightLightTile.subtitleLabel, _('Unavailable'));
            this._setSimpleTileState(this._nightLightTile, false, false);
        }
    }

    _onNetworkStateChanged(state) {
        this._networkState = state;
        if (this._ethernetTile && this._wifiTile) this._renderNetworkState();
        if (this._vpnTile) this._refreshVpnState();
    }

    _renderNetworkState() {
        const networkState = this._readNetworkState();
        this._panelNetworkIcon.set_icon_name(
            !networkState.primary ? 'network-offline-symbolic'
                : networkState.primary.type === 'ethernet' ? 'network-wired-symbolic'
                    : networkState.primary.type === 'wifi' ? 'network-wireless-symbolic'
                        : 'network-transmit-receive-symbolic'
        );
        this._updateNetworkTiles(networkState);
        return networkState;
    }

    _networkDeviceConnected(device) {
        if (!device) return false;
        return device.state === 'connected' || device.state === 100;
    }

    _readNetworkState() {
        const snapshot = this._networkBackend ? this._networkBackend.snapshot() : null;
        const base = emptyNetworkState(snapshot, this._networkBackend);
        base.devices = Array.isArray(base.devices) ? base.devices : [];
        base.ethernetDevices = base.devices.filter(device => device.type === 'ethernet');
        base.wifiDevices = base.devices.filter(device => device.type === 'wifi');
        base.ethernet = base.ethernetDevices[0] || null;
        base.wifi = base.wifiDevices[0] || null;
        base.defaultDevice = base.primaryDevice || (base.primary ? base.primary.device : '');
        return base;
    }

    _readNetworkIcon() {
        const state = this._readNetworkState();
        if (!state.primary) return 'network-offline-symbolic';
        if (state.primary.type === 'ethernet') return 'network-wired-symbolic';
        if (state.primary.type === 'wifi') return 'network-wireless-symbolic';
        return 'network-transmit-receive-symbolic';
    }

    _updateNetworkTiles(state) {
        const ethernetAvailable = state.available && !!state.ethernet;
        const wifiAvailable = state.available && !!state.wifi;
        const ethernetConnected = ethernetAvailable && this._networkDeviceConnected(state.ethernet);
        const wifiConnected = wifiAvailable && this._networkDeviceConnected(state.wifi);

        setTileEnabled(this._ethernetTile, ethernetAvailable);
        setTileText(this._ethernetTile.subtitleLabel, !state.available ? _('Unavailable')
                : !ethernetAvailable ? _('No device')
                    : ethernetConnected ? (state.defaultDevice === state.ethernet.device ? _('In use for Internet') : networkDeviceStateText(state.ethernet.state))
                        : networkDeviceStateText(state.ethernet.state)
        );
        if (state.connectivity && state.connectivity !== 4 && ethernetConnected) {
            setTileText(this._ethernetTile.subtitleLabel, networkConnectivityText(state.connectivity));
        }
        this._setSplitTileState(this._ethernetTile, ethernetConnected, false);

        if (!this._wifiBackend || !this._wifiBackend.snapshot().available) {
            setTileEnabled(this._wifiTile, wifiAvailable);
            const wifiName = wifiAvailable && state.wifi.connection ? state.wifi.connection : '';
            setTileText(this._wifiTile.subtitleLabel, !state.available ? _('Unavailable')
                    : !wifiAvailable ? _('No device')
                        : wifiConnected ? (wifiName || networkDeviceStateText(state.wifi.state))
                            : networkDeviceStateText(state.wifi.state)
            );
            if (state.connectivity && state.connectivity !== 4 && wifiConnected && state.defaultDevice === state.wifi.device) {
                setTileText(this._wifiTile.subtitleLabel, networkConnectivityText(state.connectivity));
            }
            this._setSplitTileState(this._wifiTile, wifiConnected, false);
        }
    }

    _batteryIconName(percent, charging) {
        if (charging) {
            if (percent <= 10) return 'battery-caution-charging-symbolic';
            if (percent <= 30) return 'battery-low-charging-symbolic';
            if (percent <= 60) return 'battery-good-charging-symbolic';
            if (percent <= 90) return 'battery-good-charging-symbolic';
            return 'battery-full-charging-symbolic';
        }
        if (percent <= 10) return 'battery-empty-symbolic';
        if (percent <= 30) return 'battery-low-symbolic';
        if (percent <= 60) return 'battery-good-symbolic';
        if (percent <= 90) return 'battery-good-symbolic';
        return 'battery-full-symbolic';
    }

    _readBatteryStatus() {
        const power = this._powerState;
        if (power && power.available && power.battery) {
            const battery = power.battery;
            const charging = [
                UPowerGlib && UPowerGlib.DeviceState ? UPowerGlib.DeviceState.CHARGING : 1,
                UPowerGlib && UPowerGlib.DeviceState ? UPowerGlib.DeviceState.PENDING_CHARGE : 5,
                UPowerGlib && UPowerGlib.DeviceState ? UPowerGlib.DeviceState.FULLY_CHARGED : 4,
            ].indexOf(battery.state) !== -1;
            const percent = Math.round(battery.percentage);
            return {
                available: true,
                percentText: `${percent}%`,
                icon: this._batteryIconName(percent, charging),
            };
        }
        return { available: false, percentText: '', icon: '' };
    }

    _onPowerStateChanged(state) {
        this._powerState = state;
        this._refresh();
    }

    _batteryEstimateText(battery) {
        if (!battery) return '';
        const seconds = battery.state === (UPowerGlib && UPowerGlib.DeviceState ? UPowerGlib.DeviceState.CHARGING : 1)
            ? battery.timeToFull : battery.timeToEmpty;
        if (!seconds || seconds < 60) return '';
        const minutes = Math.round(seconds / 60);
        const hours = Math.floor(minutes / 60);
        // Translators: remaining battery time, abbreviated hours and minutes (e.g. "2h 15m").
        if (hours) return _('%dh %dm').format(hours, minutes % 60);
        // Translators: remaining battery time, abbreviated minutes (e.g. "45m").
        return _('%dm').format(minutes);
    }

    _updateBatteryUi(battery) {
        if (!battery || !this._batteryPill) return;
        const estimate = this._batteryEstimateText(battery);
        const text = estimate ? `${Math.round(battery.percentage)}% · ${estimate}` : `${Math.round(battery.percentage)}%`;
        this._batteryPill.get_child().get_children()[1].set_text(text);
        const deviceCount = this._powerState && this._powerState.devices ? this._powerState.devices.length : 0;
        const source = battery.kind === (UPowerGlib && UPowerGlib.DeviceKind ? UPowerGlib.DeviceKind.UPS : 3)
            ? _('UPS') : deviceCount > 1 ? ngettext('%d power device', '%d power devices', deviceCount).format(deviceCount) : _('Battery');
        setAccessibleName(this._batteryPill, _('%s: %s').format(source, text));
    }

}

function main(metadata, orientation, panelHeight, instanceId) {
    return new CaramOSControlCenterApplet(metadata, orientation, panelHeight, instanceId);
}
