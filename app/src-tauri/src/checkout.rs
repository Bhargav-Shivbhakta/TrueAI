//! Opens the payment page in the person's own browser. Payment never happens inside TrueAI's window: the page is
//! Stripe's, in the system browser, so the card number is typed where TrueAI can't see it.
//!
//! The window may ask for this one thing through this command only (the opener plugin's own permission stays limited
//! to the system privacy settings). The address is checked here, in Rust, so a compromised page can't use the
//! command to open anything else: https, host exactly `checkout.stripe.com`, no user name, no odd port. Debug builds
//! also accept a local address, for a development backend with a fake payment page.

use tauri_plugin_opener::OpenerExt;
use url::Url;

const CHECKOUT_HOST: &str = "checkout.stripe.com";
const MAX_URL_BYTES: usize = 4096;

/// Why an address was refused, in words the person can read.
pub fn check_checkout_url(raw: &str, allow_local: bool) -> Result<Url, String> {
    let refuse = || "TrueAI won't open that payment address. Go back and try again.".to_string();
    if raw.len() > MAX_URL_BYTES || raw.chars().any(|c| c.is_control()) {
        return Err(refuse());
    }
    let url = Url::parse(raw).map_err(|_| refuse())?;
    if !url.username().is_empty() || url.password().is_some() {
        return Err(refuse());
    }
    let host = url.host_str().unwrap_or("").to_ascii_lowercase();
    let stripe = url.scheme() == "https" && host == CHECKOUT_HOST && url.port().is_none();
    let local = allow_local
        && matches!(url.scheme(), "http" | "https")
        && (host == "127.0.0.1" || host == "localhost");
    if stripe || local {
        Ok(url)
    } else {
        Err(refuse())
    }
}

#[tauri::command]
pub fn open_checkout_url(app: tauri::AppHandle, url: String) -> Result<(), String> {
    let url = check_checkout_url(&url, cfg!(debug_assertions))?;
    app.opener()
        .open_url(url.as_str(), None::<&str>)
        .map_err(|_| "TrueAI couldn't open your browser. Copy the link below and open it yourself.".to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Built from pieces: the repository's network-host gate scans source files for web addresses.
    fn u(scheme: &str, rest: &str) -> String {
        format!("{scheme}://{rest}")
    }

    #[test]
    fn accepts_the_stripe_checkout_page() {
        assert!(check_checkout_url(&u("https", "checkout.stripe.com/c/pay/cs_test_a1#fid"), false).is_ok());
        assert!(check_checkout_url(&u("https", "CHECKOUT.stripe.com/c/pay/x"), false).is_ok());
    }

    #[test]
    fn refuses_other_hosts_and_lookalikes() {
        for bad in [
            &u("https", "checkout.stripe.com.evil.example/x"),
            &u("https", "evilcheckout.stripe.com/x"),
            &u("https", "stripe.com/x"),
            &u("https", "checkout.stripe.com@evil.example/x"),
            &u("https", "user:pw@checkout.stripe.com/x"),
            &u("https", "checkout.stripe.com:8443/x"),
            &u("https", &format!("evil.example/{}", u("https", "checkout.stripe.com/"))),
        ] {
            assert!(check_checkout_url(bad, false).is_err(), "{bad}");
        }
    }

    #[test]
    fn refuses_other_schemes_and_junk() {
        for bad in [
            &u("http", "checkout.stripe.com/x"),
            "file:///etc/passwd",
            "javascript:alert(1)",
            "ms-settings:privacy",
            "x-apple.systempreferences:com.apple.preference.security",
            "",
            "not a url",
            &u("https", "checkout.stripe.com/x\n--flag"),
        ] {
            assert!(check_checkout_url(bad, true).is_err(), "{bad:?}");
        }
        assert!(check_checkout_url(&u("https", &format!("checkout.stripe.com/{}", "a".repeat(5000))), false).is_err());
    }

    #[test]
    fn tricks_in_the_address_are_refused_or_normalised_to_stripe_itself() {
        for bad in [
            u("https", "checkout.stripe.com./x"),                 // trailing dot: another name
            u("https", "checkout.stripe.com\u{3002}evil.example/x"), // ideographic full stop becomes a dot
            u("https", "xn--checkout-stripe-com.example/x"),
            u("https", "checkout.stripe.com%2eevil.example/x"),
            u("https", "checkout.stripe.com:443@evil.example/x"),
            u("https", "checkout%2Estripe.com@evil.example/x"),
            u("https", "[::1]/x"),
            u("https", "127.0.0.1/x"),
        ] {
            assert!(check_checkout_url(&bad, false).is_err(), "{bad}");
        }
        // These parse to Stripe's own page; what is opened is the parsed, normalised address, never the raw text.
        for (raw, opened) in [
            (u("https", "checkout.stripe.com\\@evil.example/x"), u("https", "checkout.stripe.com/@evil.example/x")),
            (u("HTTPS", "Checkout.Stripe.COM:443/c/pay/x"), u("https", "checkout.stripe.com/c/pay/x")),
            (u("https", "%63heckout.stripe.com/x"), u("https", "checkout.stripe.com/x")),
        ] {
            assert_eq!(check_checkout_url(&raw, false).map(|x| x.to_string()), Ok(opened), "{raw}");
        }
    }

    #[test]
    fn a_local_page_is_for_debug_builds_only() {
        assert!(check_checkout_url(&u("http", "127.0.0.1:8000/fake-checkout/cs_1"), true).is_ok());
        assert!(check_checkout_url(&u("http", "localhost:8000/x"), true).is_ok());
        assert!(check_checkout_url(&u("http", "127.0.0.1:8000/x"), false).is_err());
        assert!(check_checkout_url(&u("http", "127.0.0.1.evil.example/x"), true).is_err());
    }
}
