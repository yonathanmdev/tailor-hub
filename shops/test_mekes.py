from django.test import TestCase, override_settings


class PublicPageTests(TestCase):
    @override_settings(ALLOWED_HOSTS=["tailorhub.ltbdev.com", "mekes.ltbdev.com"])
    def test_bookmarks(self):
        page = "/login/?next=%2Ffinance%2F"
        response = self.client.get(page, HTTP_HOST="tailorhub.ltbdev.com", secure=True)
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response.url, "https://mekes.ltbdev.com" + page)
        self.assertEqual(self.client.get(page, HTTP_HOST="mekes.ltbdev.com", secure=True).status_code, 200)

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
