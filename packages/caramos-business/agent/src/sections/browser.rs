//! `browser`: Firefox's policies, the Chromium family's managed policy files, and the block in /etc/hosts.
//!
//! - Firefox reads one policies file, `/etc/firefox/policies/policies.json`, which administrators and CaramOS write
//!   too. Every round starts from the file as it is and sets only the company's keys; a key the company gives up gets
//!   its earlier value back. A missing file starts as a copy of Mint's `/usr/lib/firefox/distribution/policies.json`
//!   and goes away again when nothing else came into it. A file with a mistake in it, or a link, is left as it is and
//!   reported.
//! - Chromium-family browsers each read `caramos-business.json` in their managed folder. Cốc Cốc's folder is
//!   `/etc/opt/coccoc/policies/managed` (its binary holds `/etc/opt/coccoc/policies`, checked on 154.0.8037.106).
//! - Blocking: `0.0.0.0 d`, `www.d` and `m.d` between `# BEGIN caramos-business` and `# END caramos-business` in
//!   /etc/hosts, all the time or only inside `block_hours`. DNS over HTTPS is turned off in both browser families,
//!   or it would go around /etc/hosts. Nothing a user visits is ever recorded.

use std::collections::BTreeMap;
use std::fs::{self, Metadata};
use std::io;
use std::os::unix::fs::MetadataExt;
use std::path::Path;

use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};

use super::{remove_if_present, write_if_changed, Managed, System};
use crate::clock::LocalTime;
use crate::settings::Browser;
use crate::store;

pub const FIREFOX_POLICIES: &str = "/etc/firefox/policies/policies.json";
pub const FIREFOX_DISTRIBUTION: &str = "/usr/lib/firefox/distribution/policies.json";
pub const HOSTS: &str = "/etc/hosts";
const POLICY_FILE: &str = "caramos-business.json";
const BEGIN: &str = "# BEGIN caramos-business";
const END: &str = "# END caramos-business";
/// Every key the agent may set in Firefox's policies (`firefox_keys`).
const FIREFOX_KEYS: [&str; 4] = ["Homepage", "ManagedBookmarks", "DisplayBookmarksToolbar", "DNSOverHTTPS"];
/// The byte order mark some editors begin a file with; Firefox accepts it, serde_json does not.
const BOM: &str = "\u{feff}";
/// The folder the bookmarks appear in.
const BOOKMARKS_FOLDER: &str = "CaramOS Doanh nghiệp";

/// The Chromium-family browsers: name, where its program is (any of), its managed policy folder.
pub const CHROMIUM_FAMILY: [(&str, &[&str], &str); 5] = [
    ("Chrome", &["/opt/google/chrome/chrome"], "/etc/opt/chrome/policies/managed"),
    ("Chromium", &["/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/lib/chromium/chromium"], "/etc/chromium/policies/managed"),
    ("Edge", &["/opt/microsoft/msedge/msedge"], "/etc/opt/edge/policies/managed"),
    ("Brave", &["/opt/brave.com/brave/brave"], "/etc/brave/policies/managed"),
    ("Cốc Cốc", &["/opt/coccoc/browser/browser"], "/etc/opt/coccoc/policies/managed"),
];

/// Writes managed.json now, in the middle of a section, instead of at the end of the round.
pub type Save<'a> = &'a dyn Fn(&Managed) -> io::Result<()>;

/// Applies the section, or puts things back when it is None. `now` decides the block during `block_hours`.
pub fn apply(system: &System, browser: Option<&Browser>, managed: &mut Managed, now: &LocalTime, save: Save) -> Result<(), String> {
    let mut errors = Vec::new();
    if let Err(error) = firefox(system, browser, managed, save) {
        errors.push(format!("Firefox: {error}"));
    }
    if let Err(error) = chromium(system, browser, managed) {
        errors.push(error);
    }
    if let Err(error) = block(system, browser, managed, now) {
        errors.push(format!("/etc/hosts: {error}"));
    }
    if errors.is_empty() {
        Ok(())
    } else {
        Err(errors.join("; "))
    }
}

/// The company's keys in Firefox's policies, all of them in FIREFOX_KEYS.
pub fn firefox_keys(browser: &Browser) -> BTreeMap<String, Value> {
    let mut keys = BTreeMap::new();
    if let Some(homepage) = &browser.homepage {
        keys.insert("Homepage".into(), json!({"URL": homepage, "Locked": false, "StartPage": "homepage"}));
    }
    if !browser.bookmarks.is_empty() {
        keys.insert("ManagedBookmarks".into(), bookmarks(browser));
        keys.insert("DisplayBookmarksToolbar".into(), json!("always"));
    }
    keys.insert("DNSOverHTTPS".into(), json!({"Enabled": false, "Locked": true}));
    keys
}

/// Managed bookmarks, in the form both Firefox and Chromium read.
fn bookmarks(browser: &Browser) -> Value {
    let mut list = vec![json!({"toplevel_name": BOOKMARKS_FOLDER})];
    list.extend(browser.bookmarks.iter().map(|bookmark| json!({"name": bookmark.name, "url": bookmark.url})));
    Value::Array(list)
}

/// Firefox's policies before the company's keys (`managed.json`).
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct FirefoxBefore {
    /// Whether there was a policies file; the agent made it otherwise.
    pub existed: bool,
    /// The document the agent made the file from: the file goes when only this is left in it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub start: Option<Value>,
    /// The keys the company manages now, each with its earlier value (None: it had none). Missing in the states of
    /// 0.4.2 and earlier.
    #[serde(default)]
    pub earlier: Option<BTreeMap<String, Option<Value>>>,
    /// The newly managed keys, with the company's values that are about to be written: managed.json is saved with them
    /// just before the file is written, and without them just after. A state that still has them comes from an agent
    /// that was stopped in between (`settled`).
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub writing: BTreeMap<String, Value>,
    /// In the states of 0.4.2 and earlier, the whole file as it was. Now only a text that held no policies (an empty
    /// file, or one with a mistake that the old agent wrote over), put back when nothing else is left in the file.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub contents: Option<String>,
}

impl FirefoxBefore {
    /// The state once it is known which of the keys in `writing` reached the file, `document` now. A key that holds the
    /// company's value was written, and its recorded earlier value counts. Any other value is the person's, whether the
    /// company's never came into the file or they changed it since: the key is forgotten, and a round that still wants
    /// it records it afresh. (Kept here it would count as managed, and after a second write that fails, a newer value
    /// of the person's as an edit of the company's.) None when no key is left: the file is as if the agent had never
    /// been there.
    fn settled(mut self, document: &Value) -> Option<FirefoxBefore> {
        let mut not_written = 0;
        for (key, ours) in std::mem::take(&mut self.writing) {
            let now = document["policies"].get(&key);
            if now != Some(&ours) {
                self.earlier.get_or_insert_default().remove(&key);
                not_written += 1;
            }
        }
        (not_written == 0 || self.earlier.as_ref().is_some_and(|earlier| !earlier.is_empty())).then_some(self)
    }

    /// The state in today's form: of the old one's whole file only the earlier values of the agent's keys are taken,
    /// all of them, since it does not say which the company managed.
    fn in_new_form(mut self, system: &System) -> FirefoxBefore {
        if self.earlier.is_some() {
            return self;
        }
        let before = if self.existed {
            let before = self.contents.as_deref().and_then(|text| parse_policies(text).ok());
            if before.is_some() {
                self.contents = None;
            }
            before
        } else {
            // The old agent made the file from Mint's in every round.
            self.start = Some(distribution(system));
            self.start.clone()
        };
        let value = |key: &str| before.as_ref().and_then(|document| document["policies"].get(key)).cloned();
        self.earlier = Some(FIREFOX_KEYS.iter().map(|key| (key.to_string(), value(key))).collect());
        self
    }
}

/// Firefox's policies file as it is now.
struct PoliciesFile {
    text: String,
    document: Value,
    metadata: Metadata,
}

/// A policies document, always with its `policies` object; or what is wrong with the text.
fn parse_policies(text: &str) -> Result<Value, String> {
    let mut document: Value = serde_json::from_str(text.strip_prefix(BOM).unwrap_or(text))
        .map_err(|error| format!("a mistake in line {}, column {}", error.line(), error.column()))?;
    let policies = document.as_object_mut().map(|object| object.entry("policies").or_insert_with(|| json!({})));
    if policies.is_some_and(|policies| policies.is_object()) {
        Ok(document)
    } else {
        Err("no JSON object of policies".to_string())
    }
}

/// Mint's policies, which a missing file starts from, or none.
fn distribution(system: &System) -> Value {
    let text = fs::read_to_string(system.path(FIREFOX_DISTRIBUTION)).ok();
    text.and_then(|text| parse_policies(&text).ok()).unwrap_or_else(|| json!({"policies": {}}))
}

/// Reads the policies file; None when there is none. An error for one the agent must not change: a link, something
/// else than a file, or a text that is not policies (Firefox does not read it either). An empty one holds no policies.
fn read_policies(path: &Path) -> Result<Option<PoliciesFile>, String> {
    let left = |why: &str| format!("{FIREFOX_POLICIES}: {why}; left as it is");
    let metadata = match fs::symlink_metadata(path) {
        Ok(metadata) => metadata,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(None),
        Err(error) => return Err(left(&error.to_string())),
    };
    if metadata.is_symlink() {
        return Err(left("a link"));
    }
    if !metadata.is_file() {
        return Err(left("no regular file"));
    }
    let data = fs::read(path).map_err(|error| left(&error.to_string()))?;
    let text = String::from_utf8(data).map_err(|_| left("not UTF-8"))?;
    let document = if text.trim().is_empty() { json!({"policies": {}}) } else { parse_policies(&text).map_err(|why| left(&why))? };
    Ok(Some(PoliciesFile { text, document, metadata }))
}

/// Fails when the file is no longer the one that was read (or still missing): someone else wrote it meanwhile. The
/// next round starts from theirs.
fn unchanged(path: &Path, before: Option<&Metadata>) -> io::Result<()> {
    let key = |file: &Metadata| (file.dev(), file.ino(), file.size(), file.mtime(), file.mtime_nsec(), file.ctime(), file.ctime_nsec());
    let now = match fs::symlink_metadata(path) {
        Ok(now) => Some(now),
        Err(error) if error.kind() == io::ErrorKind::NotFound => None,
        Err(error) => return Err(error),
    };
    if now.as_ref().map(key) == before.map(key) {
        Ok(())
    } else {
        Err(io::Error::other("it changed while it was written"))
    }
}

/// The order on the disk, so that the agent can be stopped at any moment (a power cut, a restart of the service)
/// without losing a value of the person's: managed.json with the earlier values, then the policies file, then
/// managed.json without the keys that were given back.
fn firefox(system: &System, browser: Option<&Browser>, managed: &mut Managed, save: Save) -> Result<(), String> {
    if browser.is_none() && managed.firefox.is_none() {
        return Ok(());
    }
    let path = system.path(FIREFOX_POLICIES);
    let found = read_policies(&path)?;
    let state = match &found {
        Some(file) => managed.firefox.clone().and_then(|before| before.settled(&file.document)),
        None => None,
    };
    let (mut document, mut before) = match (&found, state) {
        (None, _) if browser.is_none() => {
            // Someone removed the file, and the company's keys with it.
            managed.firefox = None;
            return Ok(());
        }
        (None, _) => {
            let start = distribution(system);
            (start.clone(), FirefoxBefore { start: Some(start), ..FirefoxBefore::default() })
        }
        (Some(file), Some(before)) => (file.document.clone(), before.in_new_form(system)),
        (Some(file), None) => {
            let contents = file.text.trim().is_empty().then(|| file.text.clone());
            (file.document.clone(), FirefoxBefore { existed: true, contents, ..FirefoxBefore::default() })
        }
    };

    let policies = document["policies"].as_object_mut().expect("parse_policies and distribution give an object");
    let wanted = browser.map(firefox_keys).unwrap_or_default();
    let mut earlier = before.earlier.take().unwrap_or_default();
    // What managed.json holds while the file is written: also the keys that are being given back.
    let mut recorded = earlier.clone();
    let mut writing = BTreeMap::new();
    earlier.retain(|key, value| {
        if wanted.contains_key(key) {
            return true;
        }
        match value.take() {
            Some(value) => policies.insert(key.clone(), value),
            None => policies.remove(key),
        };
        false
    });
    for (key, value) in wanted {
        let old = policies.insert(key.clone(), value.clone());
        if !earlier.contains_key(&key) {
            earlier.insert(key.clone(), old.clone());
            recorded.insert(key.clone(), old);
            writing.insert(key, value);
        }
    }

    let changed = found.as_ref().is_none_or(|file| file.document != document);
    if changed && browser.is_some() {
        let saved = FirefoxBefore { earlier: Some(recorded), writing, ..before.clone() };
        let previous = managed.firefox.replace(saved);
        if let Err(error) = save(managed) {
            managed.firefox = previous;
            return Err(format!("{FIREFOX_POLICIES}: not written: managed.json: {error}"));
        }
    }
    before.earlier = Some(earlier);

    let metadata = found.as_ref().map(|file| &file.metadata);
    let written = if browser.is_none() && !before.existed && before.start.as_ref() == Some(&document) {
        unchanged(&path, metadata).and_then(|()| remove_if_present(&path)).map(|_| ())
    } else if !changed {
        Ok(())
    } else {
        let text = match &before.contents {
            Some(contents) if browser.is_none() && document == json!({"policies": {}}) => contents.clone(),
            _ => {
                let bom = if found.as_ref().is_some_and(|file| file.text.starts_with(BOM)) { BOM } else { "" };
                let json = serde_json::to_string_pretty(&document).map_err(|error| error.to_string())?;
                format!("{bom}{json}\n")
            }
        };
        write_policies(&path, text.as_bytes(), metadata)
    };
    written.map_err(|error| format!("{FIREFOX_POLICIES}: {error}"))?;
    let person_text = before.contents.as_ref().is_some_and(|text| !text.trim().is_empty());
    if browser.is_none() && person_text && document != json!({"policies": {}}) {
        log!("{FIREFOX_POLICIES}: the text with a mistake in it that 0.4.2 or earlier wrote over is not put back: the file holds other policies now");
    }
    managed.firefox = browser.is_some().then_some(before);
    if changed {
        // The round may still take long (`apps`). When this fails, the end of the round tries again and logs it.
        let _ = save(managed);
    }
    if browser.is_some() {
        read_by_everyone(&path)?;
    }
    Ok(())
}

/// Fails when the users of the machine cannot read the policies file: Firefox then ignores it. The mode is somebody's
/// choice and stays.
fn read_by_everyone(path: &Path) -> Result<(), String> {
    let mode = fs::metadata(path).map_err(|error| format!("{FIREFOX_POLICIES}: {error}"))?.mode() & 0o7777;
    if mode & 0o004 == 0 {
        return Err(format!("{FIREFOX_POLICIES}: users cannot read it (mode {mode:04o}), so Firefox ignores it"));
    }
    Ok(())
}

/// Writes the policies file atomically, with the mode and the owner it had (0644 for a new one).
fn write_policies(path: &Path, data: &[u8], before: Option<&Metadata>) -> io::Result<()> {
    if let Some(dir) = path.parent() {
        fs::create_dir_all(dir)?;
    }
    let mode = before.map_or(0o644, |file| file.mode() & 0o7777);
    let owner = before.map(|file| (file.uid(), file.gid()));
    store::write_atomic_checked(path, data, mode, owner, || unchanged(path, before))
}

/// The Chromium family's managed policies for the section.
pub fn chromium_policies(browser: &Browser) -> Value {
    let mut policies = Map::new();
    if let Some(homepage) = &browser.homepage {
        policies.insert("HomepageLocation".into(), json!(homepage));
        policies.insert("HomepageIsNewTabPage".into(), json!(false));
        policies.insert("RestoreOnStartup".into(), json!(4));
        policies.insert("RestoreOnStartupURLs".into(), json!([homepage]));
    }
    if !browser.bookmarks.is_empty() {
        policies.insert("ManagedBookmarks".into(), bookmarks(browser));
    }
    policies.insert("DnsOverHttpsMode".into(), json!("off"));
    if browser.safe_search {
        policies.insert("ForceGoogleSafeSearch".into(), json!(true));
        policies.insert("ForceYouTubeRestrict".into(), json!(1));
    }
    if browser.block_hours.is_none() && !browser.block.is_empty() {
        policies.insert("URLBlocklist".into(), json!(browser.block));
    }
    Value::Object(policies)
}

fn chromium(system: &System, browser: Option<&Browser>, managed: &mut Managed) -> Result<(), String> {
    let mut errors = Vec::new();
    let mut written = Vec::new();
    if let Some(browser) = browser {
        let mut text = serde_json::to_string_pretty(&chromium_policies(browser)).map_err(|error| error.to_string())?;
        text.push('\n');
        for (name, programs, folder) in CHROMIUM_FAMILY {
            if !system.has_any(programs) {
                continue;
            }
            let file = format!("{folder}/{POLICY_FILE}");
            match write_if_changed(&system.path(&file), text.as_bytes(), 0o644) {
                Ok(_) => written.push(file),
                Err(error) => errors.push(format!("{name}: {error}")),
            }
        }
    }
    // Files the agent wrote that are no longer wanted (the section went away, the browser left).
    for file in managed.chromium.clone() {
        if !written.contains(&file) {
            if let Err(error) = remove_if_present(&system.path(&file)) {
                errors.push(format!("{file}: {error}"));
                written.push(file);
            }
        }
    }
    managed.chromium = written;
    if errors.is_empty() {
        Ok(())
    } else {
        Err(errors.join("; "))
    }
}

/// The domains to block now: None removes the block, an empty list leaves it empty (outside `block_hours`).
pub fn blocked_now(browser: Option<&Browser>, now: &LocalTime) -> Option<Vec<String>> {
    let browser = browser?;
    let active = match &browser.block_hours {
        None => true,
        Some(hours) => hours.contains(now.weekday(), now.minute_of_day()),
    };
    Some(if active { browser.block.clone() } else { Vec::new() })
}

/// /etc/hosts with the agent's block set to `domains` (None: no block), the other lines kept as they are.
pub fn hosts_text(current: &str, domains: Option<&[String]>) -> String {
    let mut out = String::with_capacity(current.len() + 256);
    let mut inside = false;
    for line in current.lines() {
        if line.trim() == BEGIN {
            inside = true;
            continue;
        }
        if inside {
            if line.trim() == END {
                inside = false;
            }
            continue;
        }
        out.push_str(line);
        out.push('\n');
    }
    if let Some(domains) = domains {
        out.push_str(BEGIN);
        out.push('\n');
        out.push_str("# ");
        out.push_str(super::MANAGED_BY);
        out.push('\n');
        for domain in domains {
            for name in [domain.clone(), format!("www.{domain}"), format!("m.{domain}")] {
                out.push_str("0.0.0.0 ");
                out.push_str(&name);
                out.push('\n');
            }
        }
        out.push_str(END);
        out.push('\n');
    }
    out
}

/// Writes or empties the block for `now`; the scheduler calls this every 30 s for `block_hours`.
pub fn block(system: &System, browser: Option<&Browser>, managed: &mut Managed, now: &LocalTime) -> Result<(), String> {
    let path = system.path(HOSTS);
    let current = fs::read_to_string(&path).map_err(|error| error.to_string())?;
    let domains = blocked_now(browser, now);
    if domains.is_none() && !managed.hosts && !current.contains(BEGIN) {
        return Ok(());
    }
    let text = hosts_text(&current, domains.as_deref());
    write_if_changed(&path, text.as_bytes(), 0o644).map_err(|error| error.to_string())?;
    managed.hosts = domains.is_some();
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::settings::{Bookmark, Hours};
    use crate::testutil::TempDir;

    fn browser(hours: Option<Hours>) -> Browser {
        Browser {
            homepage: Some("https://amis.misa.vn".into()),
            bookmarks: vec![Bookmark { name: "Thuế điện tử".into(), url: "https://thuedientu.gdt.gov.vn".into() }],
            block: vec!["facebook.com".into(), "tiktok.com".into()],
            block_hours: hours,
            safe_search: true,
        }
    }

    /// For the tests that look at one run of the agent only.
    fn no_save(_: &Managed) -> io::Result<()> {
        Ok(())
    }

    fn work_hours() -> Hours {
        Hours { days: vec![1, 2, 3, 4, 5, 6], ranges: vec![["08:00".into(), "12:00".into()], ["13:30".into(), "17:30".into()]] }
    }

    #[test]
    fn the_companys_firefox_keys() {
        let keys = firefox_keys(&browser(None));
        assert_eq!(keys["Homepage"], json!({"URL": "https://amis.misa.vn", "Locked": false, "StartPage": "homepage"}));
        assert_eq!(keys["ManagedBookmarks"][1]["url"], "https://thuedientu.gdt.gov.vn");
        assert_eq!(keys["DisplayBookmarksToolbar"], "always");
        assert_eq!(keys["DNSOverHTTPS"], json!({"Enabled": false, "Locked": true}));
        let mut all = FIREFOX_KEYS;
        all.sort_unstable();
        assert!(keys.keys().eq(all), "FIREFOX_KEYS lists every key");
    }

    #[test]
    fn chromium_blocklist_only_when_blocking_all_the_time() {
        let all_day = chromium_policies(&browser(None));
        assert_eq!(all_day["URLBlocklist"], json!(["facebook.com", "tiktok.com"]));
        assert_eq!(all_day["RestoreOnStartup"], 4);
        assert_eq!(all_day["ForceYouTubeRestrict"], 1);
        assert_eq!(all_day["DnsOverHttpsMode"], "off");
        assert!(chromium_policies(&browser(Some(work_hours()))).get("URLBlocklist").is_none());
    }

    #[test]
    fn hosts_block_follows_the_hours() {
        let hosts = "127.0.0.1 localhost\n127.0.1.1 caramos-disk\n";
        let with = hosts_text(hosts, Some(&["facebook.com".to_string()]));
        assert!(with.starts_with(hosts));
        assert!(with.contains("0.0.0.0 facebook.com\n0.0.0.0 www.facebook.com\n0.0.0.0 m.facebook.com\n"));
        assert_eq!(hosts_text(&with, None), hosts);
        let empty = hosts_text(&with, Some(&[]));
        assert!(empty.contains(BEGIN) && !empty.contains("facebook"));
        assert_eq!(hosts_text(&empty, Some(&["facebook.com".to_string()])), with);

        // 2026-11-23 12:00 in Vietnam, a Monday.
        let monday_noon = LocalTime::from_unix(1_795_410_000);
        assert_eq!((monday_noon.weekday(), monday_noon.minute_of_day()), (1, 12 * 60));
        let hours = browser(Some(work_hours()));
        assert_eq!(blocked_now(Some(&hours), &monday_noon), Some(vec![]));
        let monday_ten = LocalTime::from_unix(1_795_410_000 - 2 * 3600);
        assert_eq!(blocked_now(Some(&hours), &monday_ten).unwrap().len(), 2);
        assert_eq!(blocked_now(None, &monday_ten), None);
    }

    #[test]
    fn files_are_written_and_put_back() {
        let root = TempDir::new("browser");
        let system = System::test(root.path());
        fs::create_dir_all(root.path().join("etc")).unwrap();
        fs::write(root.path().join("etc/hosts"), "127.0.0.1 localhost\n").unwrap();
        fs::create_dir_all(root.path().join("usr/lib/firefox/distribution")).unwrap();
        fs::write(root.path().join(FIREFOX_DISTRIBUTION.trim_start_matches('/')), r#"{"policies": {"DisableAppUpdate": true}}"#).unwrap();
        fs::create_dir_all(root.path().join("opt/coccoc/browser")).unwrap();
        fs::write(root.path().join("opt/coccoc/browser/browser"), "").unwrap();
        let mut managed = Managed::default();
        let now = LocalTime::from_unix(1_795_410_000 - 2 * 3600);

        apply(&system, Some(&browser(Some(work_hours()))), &mut managed, &now, &no_save).unwrap();
        let firefox: Value = serde_json::from_str(&fs::read_to_string(system.path(FIREFOX_POLICIES)).unwrap()).unwrap();
        assert_eq!(firefox["policies"]["DisableAppUpdate"], true);
        assert_eq!(firefox["policies"]["Homepage"]["URL"], "https://amis.misa.vn");
        assert_eq!(managed.chromium, ["/etc/opt/coccoc/policies/managed/caramos-business.json"]);
        assert!(system.path("/etc/opt/coccoc/policies/managed/caramos-business.json").exists());
        assert!(!system.path("/etc/opt/chrome/policies/managed/caramos-business.json").exists());
        assert!(fs::read_to_string(system.path(HOSTS)).unwrap().contains("0.0.0.0 tiktok.com"));
        assert!(managed.firefox.as_ref().is_some_and(|before| !before.existed));

        apply(&system, None, &mut managed, &now, &no_save).unwrap();
        assert!(!system.path(FIREFOX_POLICIES).exists());
        assert!(!system.path("/etc/opt/coccoc/policies/managed/caramos-business.json").exists());
        assert_eq!(fs::read_to_string(system.path(HOSTS)).unwrap(), "127.0.0.1 localhost\n");
        assert_eq!(managed, Managed::default());

        // A policies file that was there before stays, without the company's keys.
        fs::create_dir_all(system.path("/etc/firefox/policies")).unwrap();
        fs::write(system.path(FIREFOX_POLICIES), r#"{"policies": {"BlockAboutConfig": true}}"#).unwrap();
        apply(&system, Some(&browser(None)), &mut managed, &now, &no_save).unwrap();
        let firefox: Value = serde_json::from_str(&fs::read_to_string(system.path(FIREFOX_POLICIES)).unwrap()).unwrap();
        assert_eq!(firefox["policies"]["BlockAboutConfig"], true);
        assert!(firefox["policies"].get("DisableAppUpdate").is_none());
        apply(&system, None, &mut managed, &now, &no_save).unwrap();
        assert_eq!(policies(&system), json!({"policies": {"BlockAboutConfig": true}}));
    }

    /// A test system with an empty /etc/hosts.
    fn system_in(root: &TempDir) -> System {
        fs::create_dir_all(root.path().join("etc/firefox/policies")).unwrap();
        fs::write(root.path().join("etc/hosts"), "127.0.0.1 localhost\n").unwrap();
        System::test(root.path())
    }

    fn put(system: &System, path: &str, text: &str) {
        fs::create_dir_all(system.path(path).parent().unwrap()).unwrap();
        fs::write(system.path(path), text).unwrap();
    }

    fn policies(system: &System) -> Value {
        serde_json::from_str(&fs::read_to_string(system.path(FIREFOX_POLICIES)).unwrap()).unwrap()
    }

    fn round(system: &System, browser: Option<&Browser>, managed: &mut Managed) -> Result<(), String> {
        apply(system, browser, managed, &LocalTime::from_unix(1_795_410_000), &no_save)
    }

    /// Someone else changes the file: an administrator, or CaramOS's own entries.
    fn edit(system: &System, change: impl FnOnce(&mut Map<String, Value>)) {
        let mut document = policies(system);
        change(document["policies"].as_object_mut().unwrap());
        put(system, FIREFOX_POLICIES, &document.to_string());
    }

    #[test]
    fn firefox_changes_by_others_stay() {
        let root = TempDir::new("firefox-others");
        let system = system_in(&root);
        let mut managed = Managed::default();
        put(&system, FIREFOX_POLICIES, r#"{"policies": {"BlockAboutConfig": true, "DNSOverHTTPS": {"Enabled": true}}, "note": 1}"#);
        round(&system, Some(&browser(None)), &mut managed).unwrap();

        // One policy more and one less, and one of the company's keys changed by hand.
        edit(&system, |policies| {
            policies.insert("DisablePocket".into(), json!(true));
            policies.remove("BlockAboutConfig");
            policies.insert("Homepage".into(), json!({"URL": "https://example.com"}));
        });
        round(&system, Some(&browser(None)), &mut managed).unwrap();
        let now = policies(&system);
        assert_eq!(now["note"], 1);
        assert_eq!(now["policies"]["DisablePocket"], true);
        assert!(now["policies"].get("BlockAboutConfig").is_none(), "what was removed stays removed");
        assert_eq!(now["policies"]["Homepage"]["URL"], "https://amis.misa.vn");

        // The company gives up its home page only, then the whole section.
        let fewer = Browser { homepage: None, ..browser(None) };
        round(&system, Some(&fewer), &mut managed).unwrap();
        assert!(policies(&system)["policies"].get("Homepage").is_none());
        assert_eq!(policies(&system)["policies"]["DNSOverHTTPS"]["Locked"], true);
        edit(&system, |policies| {
            policies.insert("Homepage".into(), json!({"URL": "https://example.org"}));
        });
        round(&system, Some(&fewer), &mut managed).unwrap();
        round(&system, None, &mut managed).unwrap();
        let theirs = json!({"policies": {"DisablePocket": true, "DNSOverHTTPS": {"Enabled": true}, "Homepage": {"URL": "https://example.org"}}, "note": 1});
        assert_eq!(policies(&system), theirs);
        assert_eq!(managed, Managed::default());
    }

    #[test]
    fn firefox_is_written_only_when_something_changes() {
        use std::os::unix::fs::{MetadataExt, PermissionsExt};
        let root = TempDir::new("firefox-quiet");
        let system = system_in(&root);
        let path = system.path(FIREFOX_POLICIES);
        let mut managed = Managed::default();
        // The byte order mark that some editors write, which Firefox accepts.
        put(&system, FIREFOX_POLICIES, "\u{feff}{\"policies\": {\"BlockAboutConfig\": true}}");
        fs::set_permissions(&path, fs::Permissions::from_mode(0o664)).unwrap();
        round(&system, Some(&browser(None)), &mut managed).unwrap();
        let text = fs::read_to_string(&path).unwrap();
        assert!(text.starts_with("\u{feff}{") && text.contains("BlockAboutConfig") && text.contains("amis.misa.vn"));
        assert_eq!(fs::metadata(&path).unwrap().mode() & 0o7777, 0o664);

        // Another layout of the same content is no reason to write.
        let document: Value = serde_json::from_str(text.trim_start_matches('\u{feff}')).unwrap();
        fs::write(&path, document.to_string()).unwrap();
        let (inode, state) = (fs::metadata(&path).unwrap().ino(), managed.clone());
        round(&system, Some(&browser(None)), &mut managed).unwrap();
        assert_eq!(fs::read_to_string(&path).unwrap(), document.to_string());
        assert_eq!(fs::metadata(&path).unwrap().ino(), inode);
        assert_eq!(managed, state);
    }

    #[test]
    fn firefox_states_of_the_old_form() {
        // Up to 0.4.2 managed.json held the whole file as it was before the first write.
        let old = |before: Value| -> Managed { serde_json::from_value(json!({"firefox": before})).unwrap() };
        let root = TempDir::new("firefox-old-state");
        let system = system_in(&root);
        let written = json!({"policies": {"DisablePocket": true, "Homepage": {"URL": "https://amis.misa.vn"}, "DNSOverHTTPS": {"Enabled": false, "Locked": true}}});
        let snapshot = r#"{"policies": {"BlockAboutConfig": true, "Homepage": {"URL": "https://old.example"}}}"#;
        for rounds in 0..3 {
            put(&system, FIREFOX_POLICIES, &written.to_string());
            let mut managed = old(json!({"existed": true, "contents": snapshot}));
            for _ in 0..rounds {
                round(&system, Some(&browser(None)), &mut managed).unwrap();
                assert_eq!(policies(&system)["policies"]["DisablePocket"], true);
                assert!(policies(&system)["policies"].get("BlockAboutConfig").is_none(), "nothing but the managed keys comes from the old state");
                // As over a restart of the agent.
                managed = serde_json::from_slice(&serde_json::to_vec(&managed).unwrap()).unwrap();
            }
            round(&system, None, &mut managed).unwrap();
            assert_eq!(policies(&system), json!({"policies": {"DisablePocket": true, "Homepage": {"URL": "https://old.example"}}}));
            assert_eq!(managed.firefox, None);
        }

        // The agent had made the file from Mint's: it goes again, unless someone added to it.
        put(&system, FIREFOX_DISTRIBUTION, r#"{"policies": {"DisableAppUpdate": true}}"#);
        for added in [false, true] {
            put(&system, FIREFOX_POLICIES, r#"{"policies": {"DisableAppUpdate": true, "DNSOverHTTPS": {"Enabled": false, "Locked": true}}}"#);
            let mut managed = old(json!({"existed": false, "contents": null}));
            round(&system, Some(&browser(None)), &mut managed).unwrap();
            if added {
                edit(&system, |policies| {
                    policies.insert("DisablePocket".into(), json!(true));
                });
            }
            round(&system, None, &mut managed).unwrap();
            assert_eq!(system.path(FIREFOX_POLICIES).exists(), added);
        }
        assert_eq!(policies(&system), json!({"policies": {"DisableAppUpdate": true, "DisablePocket": true}}));

        // The old agent wrote over a file with a mistake: the person's text comes back while nothing else is there.
        let mistake = r#"{"policies": {"BlockAboutConfig": true,}}"#;
        put(&system, FIREFOX_POLICIES, r#"{"policies": {"DNSOverHTTPS": {"Enabled": false, "Locked": true}}}"#);
        let mut managed = old(json!({"existed": true, "contents": mistake}));
        round(&system, Some(&browser(None)), &mut managed).unwrap();
        round(&system, None, &mut managed).unwrap();
        assert_eq!(fs::read_to_string(system.path(FIREFOX_POLICIES)).unwrap(), mistake);
    }

    #[test]
    fn firefox_survives_a_state_that_cannot_be_read() {
        let root = TempDir::new("firefox-bad-state");
        let system = system_in(&root);
        let state = root.path().join("managed.json");
        let theirs = json!({"policies": {"BlockAboutConfig": true}});
        for text in ["", "{\"firefox\": {\"exis", "[]", "{\"firefox\": 7}"] {
            put(&system, FIREFOX_POLICIES, &theirs.to_string());
            fs::write(&state, text).unwrap();
            let mut managed = Managed::load(&state);
            round(&system, None, &mut managed).unwrap();
            assert_eq!(policies(&system), theirs);
            round(&system, Some(&browser(None)), &mut managed).unwrap();
            assert_eq!(policies(&system)["policies"]["BlockAboutConfig"], true);
            round(&system, None, &mut managed).unwrap();
            assert_eq!(policies(&system), theirs);
        }
    }

    #[test]
    fn firefox_files_with_a_mistake_are_left_and_reported() {
        let root = TempDir::new("firefox-mistake");
        let system = system_in(&root);
        let path = system.path(FIREFOX_POLICIES);
        for (text, why) in [
            ("{\"policies\": {\n  \"BlockAboutConfig\": true,\n}}", "line 3"),
            ("[]", "no JSON object"),
            ("{\"policies\": []}", "no JSON object"),
        ] {
            // Found so at the first write, and made so while the company manages the browser.
            for earlier in [false, true] {
                let mut managed = Managed::default();
                if earlier {
                    put(&system, FIREFOX_POLICIES, "{}");
                    round(&system, Some(&browser(None)), &mut managed).unwrap();
                }
                put(&system, FIREFOX_POLICIES, text);
                let state = managed.firefox.clone();
                let error = round(&system, Some(&browser(None)), &mut managed).unwrap_err();
                assert!(error.starts_with("Firefox: ") && error.contains(why) && error.contains("left as it is"), "{error}");
                assert!(error.chars().count() < 110, "the health report cuts it: {error}");
                assert_eq!(round(&system, None, &mut managed).is_err(), earlier, "the company's keys may still be in it");
                assert_eq!(fs::read_to_string(&path).unwrap(), text);
                assert_eq!(managed.firefox, state);
            }
        }

        fs::remove_file(&path).unwrap();
        for target in ["../../../srv/policies.json", "missing.json"] {
            put(&system, "/srv/policies.json", "{}");
            std::os::unix::fs::symlink(target, &path).unwrap();
            let error = round(&system, Some(&browser(None)), &mut Managed::default()).unwrap_err();
            assert!(error.contains("a link") && error.contains("left as it is"), "{error}");
            assert_eq!(fs::read_link(&path).unwrap().to_str(), Some(target));
            assert_eq!(fs::read_to_string(system.path("/srv/policies.json")).unwrap(), "{}");
            fs::remove_file(&path).unwrap();
        }
        fs::create_dir(&path).unwrap();
        assert!(round(&system, Some(&browser(None)), &mut Managed::default()).unwrap_err().contains("no regular file"));
    }

    #[test]
    fn firefox_missing_and_empty_files() {
        let root = TempDir::new("firefox-missing");
        let system = system_in(&root);
        let path = system.path(FIREFOX_POLICIES);
        put(&system, FIREFOX_DISTRIBUTION, r#"{"policies": {"DisableAppUpdate": true}}"#);

        // Empty: nobody's work is in it. It is filled, and empty again in the end.
        for text in ["", " \n"] {
            let mut managed = Managed::default();
            put(&system, FIREFOX_POLICIES, text);
            round(&system, Some(&browser(None)), &mut managed).unwrap();
            assert!(policies(&system)["policies"].get("DisableAppUpdate").is_none());
            round(&system, None, &mut managed).unwrap();
            assert_eq!(fs::read_to_string(&path).unwrap(), text);
        }

        // Removed while the company manages it: made again from Mint's, with nothing of the file that was removed.
        let mut managed = Managed::default();
        put(&system, FIREFOX_POLICIES, r#"{"policies": {"BlockAboutConfig": true, "Homepage": {"URL": "https://old.example"}}}"#);
        round(&system, Some(&browser(None)), &mut managed).unwrap();
        fs::remove_file(&path).unwrap();
        round(&system, Some(&browser(None)), &mut managed).unwrap();
        assert!(policies(&system)["policies"].get("BlockAboutConfig").is_none());
        assert_eq!(policies(&system)["policies"]["DisableAppUpdate"], true);
        // Mint's own file may change meanwhile: the copy still goes.
        put(&system, FIREFOX_DISTRIBUTION, r#"{"policies": {"DisableAppUpdate": false}}"#);
        round(&system, None, &mut managed).unwrap();
        assert!(!path.exists());

        // Removed, then the company leaves: it stays away.
        round(&system, Some(&browser(None)), &mut managed).unwrap();
        fs::remove_file(&path).unwrap();
        round(&system, None, &mut managed).unwrap();
        assert!(!path.exists());
        assert_eq!(managed, Managed::default());
    }

    #[test]
    fn firefox_never_overwrites_a_change_made_meanwhile() {
        let root = TempDir::new("firefox-race");
        let path = root.path().join("policies.json");
        fs::write(&path, "{}").unwrap();
        let read = fs::symlink_metadata(&path).unwrap();
        fs::write(&path, "theirs").unwrap();
        for before in [Some(&read), None] {
            assert!(write_policies(&path, b"ours", before).unwrap_err().to_string().contains("changed"));
            assert_eq!(fs::read_to_string(&path).unwrap(), "theirs");
        }
        assert_eq!(fs::read_dir(root.path()).unwrap().count(), 1, "no temporary file is left");

        // A change of the same length, in the same file; the pause is for the clock of the file system.
        let read = fs::symlink_metadata(&path).unwrap();
        std::thread::sleep(std::time::Duration::from_millis(30));
        fs::write(&path, "THEIRS").unwrap();
        let now = fs::symlink_metadata(&path).unwrap();
        assert_eq!((now.ino(), now.size()), (read.ino(), read.size()));
        assert!(write_policies(&path, b"ours", Some(&read)).unwrap_err().to_string().contains("changed"));
        assert_eq!(fs::read_to_string(&path).unwrap(), "THEIRS");
    }

    /// What comes after a stop of the agent (a power cut, a restart of the service): only managed.json's state is left.
    fn restarted(state: &Path) -> Managed {
        Managed::load(state)
    }

    fn homepage(url: &str) -> Value {
        json!({"URL": url})
    }

    /// Which of a round's saves reach the disk.
    #[derive(Debug, Clone, Copy, PartialEq)]
    enum Stop {
        /// Stopped with the state saved and the file not written.
        BeforeTheFile,
        /// Stopped with the file written; nothing after that reached the disk.
        AfterTheFile,
        /// Stopped later in the round, in another section.
        AfterTheSection,
    }

    /// One round that is stopped: what is on the disk then is all that is left.
    fn stopped_round(system: &System, browser: Option<&Browser>, state: &Path, stop: Stop) {
        let mut managed = restarted(state);
        let saves = std::cell::Cell::new(0);
        let save = |managed: &Managed| {
            saves.set(saves.get() + 1);
            match (stop, saves.get()) {
                (Stop::BeforeTheFile, 1) => {
                    managed.save(state)?;
                    Err(io::Error::other("stopped"))
                }
                (Stop::AfterTheFile, 2) => Err(io::Error::other("stopped")),
                _ => managed.save(state),
            }
        };
        let result = apply(system, browser, &mut managed, &LocalTime::from_unix(1_795_410_000), &save);
        assert_eq!(result.is_err(), stop == Stop::BeforeTheFile, "{result:?}");
        assert_eq!(saves.get(), if stop == Stop::BeforeTheFile { 1 } else { 2 });
    }

    #[test]
    fn firefox_a_stop_between_two_steps_loses_no_earlier_value() {
        let dns_only = Browser { homepage: None, bookmarks: vec![], ..browser(None) };
        let other_homepage = Browser { homepage: Some("https://new.example".into()), ..browser(None) };
        let theirs = json!({"policies": {"BlockAboutConfig": true, "Homepage": homepage("https://old.example"), "DNSOverHTTPS": {"Enabled": true}}});
        for managed_before in [false, true] {
            for stop in [Stop::BeforeTheFile, Stop::AfterTheFile, Stop::AfterTheSection] {
                for changed_meanwhile in [false, true] {
                    // What follows the stop: the same settings, a new home page (stopped again), or the leave at once.
                    for after in ["round", "another home page", "leave"] {
                        let case = format!("{managed_before} {stop:?} {changed_meanwhile} {after}");
                        let root = TempDir::new("firefox-stop");
                        let system = system_in(&root);
                        let state = root.path().join("state/managed.json");
                        put(&system, FIREFOX_POLICIES, &theirs.to_string());
                        if managed_before {
                            let mut managed = Managed::default();
                            apply(&system, Some(&dns_only), &mut managed, &LocalTime::from_unix(1_795_410_000), &|state_now| state_now.save(&state)).unwrap();
                        }
                        stopped_round(&system, Some(&browser(None)), &state, stop);
                        let url = policies(&system)["policies"]["Homepage"]["URL"].clone();
                        assert_eq!(url, if stop == Stop::BeforeTheFile { "https://old.example" } else { "https://amis.misa.vn" }, "{case}");

                        let mut expected = theirs.clone();
                        if changed_meanwhile {
                            edit(&system, |policies| {
                                policies.insert("Homepage".into(), homepage("https://newer.example"));
                            });
                            // Once the state without `writing` is on the disk the key is the company's, and an edit of
                            // it is replaced like in any round.
                            if stop != Stop::AfterTheSection {
                                expected["policies"]["Homepage"] = homepage("https://newer.example");
                            }
                        }
                        let mut managed = restarted(&state);
                        if after == "round" {
                            round(&system, Some(&browser(None)), &mut managed).unwrap();
                            assert_eq!(policies(&system)["policies"]["Homepage"]["URL"], "https://amis.misa.vn", "{case}");
                        } else if after == "another home page" {
                            // A second stop must not take the company's first home page for the person's.
                            stopped_round(&system, Some(&other_homepage), &state, Stop::BeforeTheFile);
                            stopped_round(&system, Some(&other_homepage), &state, Stop::AfterTheFile);
                            managed = restarted(&state);
                            round(&system, Some(&other_homepage), &mut managed).unwrap();
                            assert_eq!(policies(&system)["policies"]["Homepage"]["URL"], "https://new.example", "{case}");
                        }
                        round(&system, None, &mut managed).unwrap();
                        assert_eq!(policies(&system), expected, "{case}");
                        assert_eq!(managed.firefox, None);
                    }
                }
            }
        }
    }

    #[test]
    fn firefox_a_stop_at_the_first_write_of_a_missing_or_empty_file() {
        for stop in [Stop::BeforeTheFile, Stop::AfterTheFile, Stop::AfterTheSection] {
            for before in [None, Some(""), Some("{}")] {
                let root = TempDir::new("firefox-stop-missing");
                let system = system_in(&root);
                let state = root.path().join("managed.json");
                let path = system.path(FIREFOX_POLICIES);
                put(&system, FIREFOX_DISTRIBUTION, r#"{"policies": {"DisableAppUpdate": true}}"#);
                if let Some(text) = before {
                    fs::write(&path, text).unwrap();
                }
                stopped_round(&system, Some(&browser(None)), &state, stop);
                let mut managed = restarted(&state);
                round(&system, None, &mut managed).unwrap();
                match before {
                    None => assert!(!path.exists(), "{stop:?}"),
                    Some("") => assert_eq!(fs::read_to_string(&path).unwrap(), "", "{stop:?}"),
                    Some(_) => assert!(policies(&system)["policies"].as_object().is_none_or(Map::is_empty), "{stop:?}"),
                }
            }
        }

        // The first write never came, and the person made the file meanwhile, by chance like Mint's: it is theirs.
        let root = TempDir::new("firefox-stop-theirs");
        let system = system_in(&root);
        let state = root.path().join("managed.json");
        let mint = r#"{"policies": {"DisableAppUpdate": true}}"#;
        put(&system, FIREFOX_DISTRIBUTION, mint);
        stopped_round(&system, Some(&browser(None)), &state, Stop::BeforeTheFile);
        put(&system, FIREFOX_POLICIES, mint);
        round(&system, None, &mut restarted(&state)).unwrap();
        assert_eq!(fs::read_to_string(system.path(FIREFOX_POLICIES)).unwrap(), mint);
    }

    #[test]
    fn firefox_a_key_given_back_leaves_the_state_after_the_file() {
        let root = TempDir::new("firefox-give-back-stop");
        let system = system_in(&root);
        let state = root.path().join("managed.json");
        let theirs = json!({"policies": {"Homepage": homepage("https://old.example")}});
        let fewer = Browser { homepage: None, ..browser(None) };
        for stop in [Stop::BeforeTheFile, Stop::AfterTheFile] {
            let _ = fs::remove_file(&state);
            put(&system, FIREFOX_POLICIES, &theirs.to_string());
            stopped_round(&system, Some(&browser(None)), &state, Stop::AfterTheSection);
            stopped_round(&system, Some(&fewer), &state, stop);
            let mut managed = restarted(&state);
            assert!(managed.firefox.as_ref().unwrap().earlier.as_ref().unwrap().contains_key("Homepage"), "{stop:?}: still to be given back");
            round(&system, Some(&fewer), &mut managed).unwrap();
            assert_eq!(policies(&system)["policies"]["Homepage"], homepage("https://old.example"));
            assert!(!managed.firefox.as_ref().unwrap().earlier.as_ref().unwrap().contains_key("Homepage"));
            round(&system, None, &mut managed).unwrap();
            assert_eq!(policies(&system), theirs);
        }
    }

    #[test]
    fn firefox_is_not_written_when_the_state_cannot_be_saved() {
        let root = TempDir::new("firefox-no-state");
        let system = system_in(&root);
        let state = root.path().join("managed.json");
        fs::create_dir(&state).unwrap(); // a folder in its place: the save fails, for root too
        let text = r#"{"policies": {"Homepage": {"URL": "https://old.example"}}}"#;
        put(&system, FIREFOX_POLICIES, text);
        let mut managed = Managed::default();
        let now = LocalTime::from_unix(1_795_410_000);
        let error = apply(&system, Some(&browser(None)), &mut managed, &now, &|managed| managed.save(&state)).unwrap_err();
        assert!(error.contains("not written: managed.json"), "{error}");
        assert_eq!(fs::read_to_string(system.path(FIREFOX_POLICIES)).unwrap(), text);
        assert_eq!(managed.firefox, None);
        assert!(managed.hosts, "the other parts of the section apply");
        fs::remove_dir(&state).unwrap();
        apply(&system, Some(&browser(None)), &mut managed, &now, &|managed| managed.save(&state)).unwrap();
        assert_eq!(policies(&system)["policies"]["Homepage"]["URL"], "https://amis.misa.vn");
        assert_eq!(Managed::load(&state).firefox, managed.firefox);
    }

    #[test]
    fn firefox_values_that_could_not_be_read_back_are_not_written_over() {
        let root = TempDir::new("firefox-deep");
        let system = system_in(&root);
        let state = root.path().join("managed.json");
        let now = LocalTime::from_unix(1_795_410_000);
        let mut refused = 0;
        for depth in 118..=127 {
            let text = format!(r#"{{"policies": {{"Homepage": {}{}}}}}"#, "[".repeat(depth), "]".repeat(depth));
            put(&system, FIREFOX_POLICIES, &text);
            fs::write(&state, r#"{"usb": ["/etc/udev/rules.d/x.rules"]}"#).unwrap();
            let mut managed = Managed::load(&state);
            let result = apply(&system, Some(&browser(None)), &mut managed, &now, &|managed| managed.save(&state));
            assert_eq!(Managed::load(&state).usb, ["/etc/udev/rules.d/x.rules"], "{depth}: the other sections' state is lost");
            if let Err(error) = result {
                refused += 1;
                assert!(error.chars().count() <= 120, "the health report cuts it: {error}");
                assert_eq!(fs::read_to_string(system.path(FIREFOX_POLICIES)).unwrap(), text);
            } else {
                round(&system, None, &mut Managed::load(&state)).unwrap();
                assert_eq!(policies(&system), serde_json::from_str::<Value>(&text).unwrap());
            }
        }
        assert!((1..10).contains(&refused), "both cases were tried: {refused}");
    }

    #[test]
    fn firefox_a_write_that_fails_while_the_company_leaves_keeps_the_state() {
        let root = TempDir::new("firefox-leave-fails");
        let system = system_in(&root);
        let mut managed = Managed::default();
        let theirs = json!({"policies": {"Homepage": homepage("https://old.example")}});
        put(&system, FIREFOX_POLICIES, &theirs.to_string());
        round(&system, Some(&browser(None)), &mut managed).unwrap();
        let state = managed.firefox.clone();
        // A folder where the temporary file goes: the write fails, for root too.
        let temp = system.path(FIREFOX_POLICIES).with_file_name(format!(".policies.json.{}.tmp", std::process::id()));
        fs::create_dir(&temp).unwrap();
        assert!(round(&system, None, &mut managed).unwrap_err().starts_with("Firefox: "));
        assert_eq!(managed.firefox, state);
        assert_eq!(policies(&system)["policies"]["Homepage"]["URL"], "https://amis.misa.vn");
        fs::remove_dir(&temp).unwrap();
        round(&system, None, &mut managed).unwrap();
        assert_eq!(policies(&system), theirs);
    }

    #[test]
    fn firefox_writes_that_fail_make_no_key_a_managed_one() {
        let dns_only = Browser { homepage: None, bookmarks: vec![], ..browser(None) };
        for managed_before in [false, true] {
            for failed_rounds in 1..=3 {
                for wanted_after in [false, true] {
                    let case = format!("{managed_before} {failed_rounds} {wanted_after}");
                    let root = TempDir::new("firefox-writes-fail");
                    let system = system_in(&root);
                    let mut managed = Managed::default();
                    let mut theirs = json!({"policies": {"Homepage": homepage("https://old.example")}});
                    put(&system, FIREFOX_POLICIES, &theirs.to_string());
                    if managed_before {
                        round(&system, Some(&dns_only), &mut managed).unwrap();
                    }
                    // A folder where the temporary file goes: the write fails, for root too.
                    let temp = system.path(FIREFOX_POLICIES).with_file_name(format!(".policies.json.{}.tmp", std::process::id()));
                    fs::create_dir(&temp).unwrap();
                    for _ in 0..failed_rounds {
                        assert!(round(&system, Some(&browser(None)), &mut managed).unwrap_err().starts_with("Firefox: "), "{case}");
                    }
                    fs::remove_dir(&temp).unwrap();
                    edit(&system, |policies| {
                        policies.insert("Homepage".into(), homepage("https://newer.example"));
                    });
                    theirs["policies"]["Homepage"] = homepage("https://newer.example");
                    if wanted_after {
                        round(&system, Some(&browser(None)), &mut managed).unwrap();
                        assert_eq!(policies(&system)["policies"]["Homepage"]["URL"], "https://amis.misa.vn", "{case}");
                    }
                    round(&system, None, &mut managed).unwrap();
                    assert_eq!(policies(&system), theirs, "{case}");
                    assert_eq!(managed.firefox, None, "{case}");
                }
            }
        }
    }

    #[test]
    fn firefox_an_entry_removed_since_an_old_state_stays_removed() {
        // The old state's file held one entry more; an administrator removed all that was left beside the company's.
        let root = TempDir::new("firefox-old-removed");
        let system = system_in(&root);
        put(&system, FIREFOX_POLICIES, r#"{"policies": {"DNSOverHTTPS": {"Enabled": false, "Locked": true}}}"#);
        let old = json!({"firefox": {"existed": true, "contents": r#"{"policies": {"BlockAboutConfig": true}}"#}});
        let mut managed: Managed = serde_json::from_value(old).unwrap();
        round(&system, Some(&browser(None)), &mut managed).unwrap();
        round(&system, None, &mut managed).unwrap();
        assert_eq!(policies(&system), json!({"policies": {}}));
    }

    #[test]
    fn firefox_keeps_the_owner_of_the_file() {
        if crate::process::uid() != Some(0) {
            eprintln!("skipped: only root can give a file to another user");
            return;
        }
        let root = TempDir::new("firefox-owner");
        let system = system_in(&root);
        let path = system.path(FIREFOX_POLICIES);
        let mut managed = Managed::default();
        put(&system, FIREFOX_POLICIES, r#"{"policies": {"BlockAboutConfig": true}}"#);
        std::os::unix::fs::chown(&path, Some(1234), Some(2345)).unwrap();
        for browser in [Some(&browser(None)), None] {
            let inode = fs::metadata(&path).unwrap().ino();
            round(&system, browser, &mut managed).unwrap();
            let file = fs::metadata(&path).unwrap();
            assert_ne!(file.ino(), inode, "it was written");
            assert_eq!((file.uid(), file.gid()), (1234, 2345));
        }
    }

    #[test]
    fn firefox_files_that_users_cannot_read_are_reported() {
        use std::os::unix::fs::PermissionsExt;
        let root = TempDir::new("firefox-unreadable");
        let system = system_in(&root);
        let path = system.path(FIREFOX_POLICIES);
        let mut managed = Managed::default();
        put(&system, FIREFOX_POLICIES, "{}");
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
        for _ in 0..2 {
            // Also in the rounds that write nothing.
            let error = round(&system, Some(&browser(None)), &mut managed).unwrap_err();
            assert!(error.contains("users cannot read it (mode 0600)") && error.chars().count() <= 120, "{error}");
            assert_eq!(fs::metadata(&path).unwrap().mode() & 0o7777, 0o600, "the mode stays");
            assert!(managed.firefox.is_some() && managed.hosts);
        }
        fs::set_permissions(&path, fs::Permissions::from_mode(0o644)).unwrap();
        round(&system, Some(&browser(None)), &mut managed).unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
        round(&system, None, &mut managed).unwrap();
    }

    /// CaramOS merges its own entries into the same file (caramos-settings-common's firefox-policies): with either side
    /// first, neither loses anything.
    #[test]
    fn firefox_together_with_caramos_entries() {
        const KEY: &str = "AutoLaunchProtocolsFromOrigins";
        let entries = json!([{"protocol": "caramos-app", "allowed_origins": ["https://apps.example"]}]);
        for (caramos_first, company_leaves_first) in [(false, false), (false, true), (true, false), (true, true)] {
            let root = TempDir::new("firefox-both");
            let system = system_in(&root);
            let mut managed = Managed::default();
            if caramos_first {
                put(&system, FIREFOX_POLICIES, &json!({"policies": {KEY: entries}}).to_string());
            } else {
                round(&system, Some(&browser(None)), &mut managed).unwrap();
                edit(&system, |policies| {
                    policies.insert(KEY.into(), entries.clone());
                });
            }
            round(&system, Some(&browser(None)), &mut managed).unwrap();
            round(&system, Some(&browser(None)), &mut managed).unwrap();
            assert_eq!(policies(&system)["policies"][KEY], entries);
            assert_eq!(policies(&system)["policies"]["Homepage"]["URL"], "https://amis.misa.vn");
            if company_leaves_first {
                round(&system, None, &mut managed).unwrap();
                assert_eq!(policies(&system), json!({"policies": {KEY: entries}}));
            } else {
                edit(&system, |policies| {
                    policies.remove(KEY);
                });
                round(&system, Some(&browser(None)), &mut managed).unwrap();
                assert!(policies(&system)["policies"].get(KEY).is_none());
                round(&system, None, &mut managed).unwrap();
                assert_eq!(system.path(FIREFOX_POLICIES).exists(), caramos_first);
            }
        }
    }
}
