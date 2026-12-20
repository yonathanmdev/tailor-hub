package com.ltbdev.mekes;

public final class ContactLinkTest {
    private static void check(ContactLink expected, String... urls) {
        for (String url : urls) {
            if (ContactLink.match(url) != expected) throw new AssertionError(url);
        }
    }

    public static void main(String[] args) {
        check(ContactLink.PHONE, "tel:0911234567", "tel:+251911234567", "tel:123456789012345678901234");
        check(ContactLink.EMAIL, "mailto:info@example.com", "mailto:team.help+app@my-shop.example.org",
                "mailto:team%2Bapp@example.org");
        check(ContactLink.TELEGRAM, "https://t.me/Shop_support1", "https://t.me/a");
        check(ContactLink.WHATSAPP, "https://wa.me/251911234567", "https://wa.me/123456789012345");
        check(null, "", "intent://t.me/shop", "http://t.me/shop", "https://example.org",
                "https://t.me.example.org/shop", "https://t.me@other.example/shop", "https://t.me:443/shop",
                "https://t.me/shop/join", "https://t.me/123", "https://t.me/@shop", "https://t.me/shop?text=x",
                "https://t.me/abcdefghijklmnopqrstuvwxyz1234567", "https://t.me/shop%2Fmore",
                "https://wa.me/123456", "https://wa.me/1234567890123456", "https://wa.me/+251911234567",
                "https://wa.me/0911234567", "https://wa.me/251911234567#more",
                "mailto:info@localhost", "mailto:info@example.org?subject=hello",
                "mailto:info@example.org,other@example.org", "mailto:info%0A@example.org",
                "mailto:info@-example.org", "tel:1234567,1", "tel:+251911234567#123", "tel:*123#");
        System.out.println("Contact link tests passed.");
    }
}
