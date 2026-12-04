#include <gmodule.h>
#include <webkit/webkit-web-process-extension.h>

static void report(WebKitWebPage *page, const char *kind, const char *text)
{
    WebKitUserMessage *message = webkit_user_message_new(kind, g_variant_new_string(text));
    webkit_web_page_send_message_to_view(page, message, NULL, NULL, NULL);
}

static gboolean send_request(WebKitWebPage *page, WebKitURIRequest *request,
                             WebKitURIResponse *redirect, gpointer data)
{
    (void)redirect;
    (void)data;
    const char *uri = webkit_uri_request_get_uri(request);
    g_autofree char *scheme = g_uri_parse_scheme(uri);
    if (g_strcmp0(scheme, "http") == 0 || g_strcmp0(scheme, "https") == 0 ||
        g_strcmp0(scheme, "data") == 0 || g_strcmp0(scheme, "blob") == 0 ||
        g_strcmp0(scheme, "about") == 0)
        return FALSE;
    report(page, "blocked", uri);
    return TRUE;
}

static void console_message(WebKitWebPage *page, WebKitConsoleMessage *message, gpointer data)
{
    (void)data;
    if (webkit_console_message_get_level(message) != WEBKIT_CONSOLE_MESSAGE_LEVEL_ERROR)
        return;
    const char *kind = webkit_console_message_get_source(message) == WEBKIT_CONSOLE_MESSAGE_SOURCE_CONSOLE_API
        ? "native-console" : "diagnostic";
    report(page, kind, webkit_console_message_get_text(message));
}

static void page_created(WebKitWebProcessExtension *extension, WebKitWebPage *page, gpointer data)
{
    (void)extension;
    (void)data;
    g_signal_connect(page, "send-request", G_CALLBACK(send_request), NULL);
    g_signal_connect(page, "console-message-sent", G_CALLBACK(console_message), NULL);
    report(page, "extension-ready", "");
}

G_MODULE_EXPORT void webkit_web_process_extension_initialize(WebKitWebProcessExtension *extension)
{
    g_signal_connect(extension, "page-created", G_CALLBACK(page_created), NULL);
}
