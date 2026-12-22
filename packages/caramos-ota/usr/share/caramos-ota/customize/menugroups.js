// CaramOS looks: the groups of the classic Start menu for the menus that replace it (launcher.js, launchpad.js,
// winstart.js), so every menu keeps apps in the same folders with the same names. Cinnamenu loads it with require().
const CMenu = imports.gi.CMenu;
const Cinnamon = imports.gi.Cinnamon;

// The groups of the classic Start menu (Cinnamenu): the XDG menu's folders with their own names, in Cinnamenu's
// order (by name, Quản trị and Cài đặt last), but CaramOS's own folder (caramos-ota's caramos.menu) first.
const LAST = ['ADMINISTRATION', 'PREFERENCES'];
const FIRST_GROUP = 'CARAMOS';

function menuGroups(keep) {
    const sys = Cinnamon.AppSystem.get_default();
    const walk = (dir, apps, seen) => {
        const iter = dir.iter();
        let type;
        while ((type = iter.next()) !== CMenu.TreeItemType.INVALID) {
            if (type === CMenu.TreeItemType.ENTRY) {
                const id = iter.get_entry().get_desktop_file_id();
                const app = sys.lookup_app(id);
                if (app && keep(app) && !seen.has(id)) {
                    seen.add(id);
                    apps.push(app);
                }
            } else if (type === CMenu.TreeItemType.DIRECTORY) {
                const sub = iter.get_directory();
                if (!sub.get_is_nodisplay()) walk(sub, apps, seen);
            }
        }
    };
    const groups = [];
    const tree = sys.get_tree();
    const root = tree && tree.get_root_directory();
    if (!root) return groups;
    const iter = root.iter();
    let type;
    while ((type = iter.next()) !== CMenu.TreeItemType.INVALID) {
        if (type !== CMenu.TreeItemType.DIRECTORY) continue;
        const dir = iter.get_directory();
        if (dir.get_is_nodisplay()) continue;
        const apps = [];
        walk(dir, apps, new Set());
        if (!apps.length) continue;
        apps.sort((a, b) => a.get_name().localeCompare(b.get_name(), 'vi'));
        groups.push({id: (dir.get_menu_id() || '').toUpperCase(), name: dir.get_name() || '', apps});
    }
    const rank = g => (g.id === FIRST_GROUP ? 0 : LAST.includes(g.id) ? 2 : 1);
    groups.sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name, 'vi'));
    return groups;
}

module.exports = {menuGroups, FIRST_GROUP};
