from django.test import TestCase


class PublicPageTests(TestCase):
    def test_languages(self):
        for lang, slogan in (("en", "From first fitting"), ("am", "ከመጀመሪያው ልክ")):
            response = self.client.get("/", HTTP_ACCEPT_LANGUAGE=lang)
            self.assertContains(response, slogan)
            self.assertContains(response, "MEKES")
            self.assertContains(response, "landing.css")

    def test_public_boundary(self):
        self.assertEqual(self.client.post("/").status_code, 405)
        for url in ("/assistant/", "/finance/", "/dashboard/"):
            self.assertRedirects(self.client.get(url), "/login/?next=" + url, fetch_redirect_response=False)
