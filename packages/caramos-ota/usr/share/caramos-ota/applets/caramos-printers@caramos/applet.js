// CaramOS Print Queue on the panel: a printer and the number of print jobs, only while there are jobs (ticket
// H-1251). A job sent to a printer that is off or not connected waits there; this shows it, and a click opens Print
// Queue (caramos-print-queue): every job of every printer, to cancel it or move it to another printer.
//
// Cinnamon 6.6's own printers applet (printers@cinnamon.org) lists the jobs from lpstat output it reads wrongly:
// each entry of its menu shows the whole queue. Cinnamon rewrote it after 6.6.
//
// CUPS sends org.cups.cupsd.Notifier signals on the system bus when a printer or a job changes, for the
// subscription that cinnamon-settings-daemon's print notifications keep (Cinnamon's printers applet listens to
// them too). After each burst of them the jobs are counted again with `lpstat -o`: one line per job, in any
// language. Nothing is asked of CUPS in between.

const Applet = imports.ui.applet;
const Gio = imports.gi.Gio;
const Main = imports.ui.main;
const GLib = imports.gi.GLib;
const Util = imports.misc.util;

// The texts are in the caramos-ota catalog, together with Print Queue.
const Gettext = imports.gettext;
const TEXT_DOMAIN = 'caramos-ota';
Gettext.bindtextdomain(TEXT_DOMAIN, '/usr/share/locale');

function _(text) {
    return Gettext.dgettext(TEXT_DOMAIN, text);
}

function ngettext(singular, plural, count) {
    return Gettext.dngettext(TEXT_DOMAIN, singular, plural, count);
}

// The icon theme's printer, drawn like the other panel icons.
const ICON = 'printer-symbolic';
const LPSTAT = '/usr/bin/lpstat';
const PRINT_QUEUE = 'caramos-print-queue';
const PANEL_EDIT_MODE_KEY = 'panel-edit-mode';
// A job that is created, starts and ends sends several signals within a moment: one count after them.
const SIGNALS_SETTLE_MS = 500;

// The lines of `lpstat -o` that name a job.
function countJobs(text) {
    return String(text || '').split('\n').filter(line => line.trim()).length;
}

class CaramosPrintersApplet extends Applet.TextIconApplet {
    constructor(metadata, orientation, panelHeight, instanceId) {
        super(orientation, panelHeight, instanceId);
        this.setAllowedLayout(Applet.AllowedLayout.BOTH);
        this.set_applet_icon_symbolic_name(ICON);

        this._jobs = 0;
        this._counting = false;
        this._countAgain = false;
        this._settleId = 0;
        this._removed = false;
        this._cupsSignal = Gio.DBus.system.signal_subscribe(
            null, 'org.cups.cupsd.Notifier', null, '/org/cups/cupsd/Notifier', null,
            Gio.DBusSignalFlags.NONE, () => this._countSoon());
        this._editModeId = global.settings.connect(`changed::${PANEL_EDIT_MODE_KEY}`, () => this._show());

        this._show();
        this._count();
    }

    on_applet_clicked() {
        Util.spawn([PRINT_QUEUE]);
    }

    on_applet_removed_from_panel() {
        this._removed = true;
        Gio.DBus.system.signal_unsubscribe(this._cupsSignal);
        global.settings.disconnect(this._editModeId);
        if (this._settleId) {
            GLib.source_remove(this._settleId);
            this._settleId = 0;
        }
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

    _countSoon() {
        if (this._settleId)
            return;
        this._settleId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, SIGNALS_SETTLE_MS, () => {
            this._settleId = 0;
            this._count();
            return GLib.SOURCE_REMOVE;
        });
    }

    _count() {
        if (this._counting) {
            this._countAgain = true;
            return;
        }
        this._counting = true;
        const done = (stdout, exitCode) => {
            this._counting = false;
            if (this._removed)
                return;
            // CUPS stopped, or lpstat missing: no jobs to show.
            this._jobs = exitCode === 0 ? countJobs(stdout) : 0;
            this._show();
            if (this._countAgain) {
                this._countAgain = false;
                this._count();
            }
        };
        try {
            Util.spawnCommandLineAsyncIO('', (stdout, _stderr, exitCode) => done(stdout, exitCode),
                                         {argv: [LPSTAT, '-o']});
        } catch (e) {
            done('', -1);
        }
    }

    _show() {
        const jobs = this._jobs;
        this.set_applet_label(jobs > 0 ? String(jobs) : '');
        this.set_applet_tooltip(jobs > 0
            ? ngettext('%d print job is waiting. Click to see it or cancel it.',
                       '%d print jobs are waiting. Click to see them or cancel them.', jobs).format(jobs)
            : _('Print Queue'));
        // In panel edit mode it shows too, to be moved or removed.
        if (jobs > 0 || global.settings.get_boolean(PANEL_EDIT_MODE_KEY))
            this.actor.show();
        else
            this.actor.hide();
    }
}

function main(metadata, orientation, panelHeight, instanceId) {
    return new CaramosPrintersApplet(metadata, orientation, panelHeight, instanceId);
}
