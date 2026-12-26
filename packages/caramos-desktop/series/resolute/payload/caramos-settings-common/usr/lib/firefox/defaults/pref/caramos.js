// CaramOS: no second tab with an English page at Firefox's first start. Without this, Mozilla's privacy notice (a page of
// mozilla.org without a Vietnamese version) opens in a tab behind the welcome page. With no address Firefox tells the
// same in its own bar above the page, in the language of the session, a minute after the first start, and it uploads no
// telemetry before that.
pref("datareporting.policy.firstRunURL", "");
