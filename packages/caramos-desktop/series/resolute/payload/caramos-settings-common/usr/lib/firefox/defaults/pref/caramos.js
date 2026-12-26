// CaramOS: Firefox's first start stays on its own Vietnamese welcome page. Without this, a few seconds after the first
// start Mozilla's privacy notice (an English page of mozilla.org) opens in a new tab in front of it. With no address
// Firefox tells the same in its own bar at the bottom of the window, in the language of the session.
pref("datareporting.policy.firstRunURL", "");
