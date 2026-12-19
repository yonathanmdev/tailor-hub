package com.ltbdev.mekes;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;
import android.window.OnBackInvokedDispatcher;

public final class MainActivity extends Activity {
    private static final String HOST = "mekes.ltbdev.com";
    // Django sends signed-in visitors to their dashboard and shows guests the welcome page.
    private static final String HOME = "https://" + HOST + "/";
    private WebView shop;
    private View loading;
    private View error;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.shop);
        shop = findViewById(R.id.shop);
        loading = findViewById(R.id.loading);
        error = findViewById(R.id.error);

        // The shop calendar and assistant use scripts served by Django.
        WebSettings settings = shop.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        CookieManager.getInstance().setAcceptThirdPartyCookies(shop, false);
        shop.setWebViewClient(new ShopClient());
        shop.setWebChromeClient(new WebChromeClient());

        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::goBack);
        }
        // A fresh GET avoids repeating a payment or order form after a network failure.
        findViewById(R.id.retry).setOnClickListener(button -> openShop());
        openShop();
    }

    private void openShop() {
        error.setVisibility(View.GONE);
        shop.setVisibility(View.VISIBLE);
        shop.loadUrl(HOME);
    }

    private void goBack() {
        String url = shop.getUrl();
        if (error.getVisibility() == View.VISIBLE) {
            finish();
        } else if (url != null && "/login/".equals(Uri.parse(url).getPath())) {
            // Never go back to a private page or resubmit a sign-in form.
            openShop();
        } else if (shop.canGoBack()) {
            shop.goBack();
        } else {
            finish();
        }
    }

    @Override
    @SuppressWarnings("deprecation") // Android 8–12 use this callback for Back.
    public void onBackPressed() {
        goBack();
    }

    @Override
    protected void onDestroy() {
        ((ViewGroup) shop.getParent()).removeView(shop);
        shop.destroy();
        super.onDestroy();
    }

    private static boolean isShop(Uri url) {
        return "https".equals(url.getScheme()) && HOST.equalsIgnoreCase(url.getEncodedAuthority());
    }

    private final class ShopClient extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri url = request.getUrl();
            if (isShop(url)) return false;
            if (request.isForMainFrame() && request.hasGesture() && "tel".equals(url.getScheme())
                    && url.getSchemeSpecificPart().matches("\\+?[0-9]+")) {
                try {
                    startActivity(new Intent(Intent.ACTION_DIAL, url));
                } catch (ActivityNotFoundException unavailable) {
                    Toast.makeText(MainActivity.this, R.string.no_dialer, Toast.LENGTH_SHORT).show();
                }
            }
            return true;
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            if (isShop(request.getUrl())) return null;
            return new WebResourceResponse("text/plain", "UTF-8", null);
        }

        @Override
        public void onPageStarted(WebView view, String url, Bitmap icon) {
            loading.setVisibility(View.VISIBLE);
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            loading.setVisibility(View.GONE);
            // Discard the previous account's pages and completed sign-in or trial forms.
            String path = Uri.parse(url).getPath();
            if ("/login/".equals(path) || "/".equals(path) || "/dashboard/".equals(path)) {
                view.clearHistory();
            }
        }

        private void showError() {
            loading.setVisibility(View.GONE);
            shop.setVisibility(View.INVISIBLE);
            error.setVisibility(View.VISIBLE);
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError reason) {
            if (request.isForMainFrame()) showError();
        }

        @Override
        public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
            if (request.isForMainFrame() && response.getStatusCode() >= 500) showError();
        }
    }
}
