#include <gtk/gtk.h>
#include <json-glib/json-glib.h>
#include <webkit/webkit.h>

typedef struct {
    GMainLoop *loop;
    WebKitWebView *view;
    const char *expression;
    gboolean settled;
} Probe;

static const char diagnostics[] =
    "(() => {"
    " const channel = window.webkit.messageHandlers.diagnostics;"
    " const send = (kind, text) => channel.postMessage({kind, text});"
    " const nativeError = console.error.bind(console);"
    " console.error = (...args) => {"
    "   nativeError(...args);"
    "   try { send('console', args.map(String).join(' ')); } catch {}"
    " };"
    " window.addEventListener('error', (event) => {"
    "   if (event instanceof ErrorEvent) {"
    "     send('page-error', event.error?.message ?? event.message);"
    "   } else {"
    "     const url = event.target?.currentSrc || event.target?.src || event.target?.href;"
    "     if (url) send('resource-error', url);"
    "   }"
    " }, true);"
    " window.addEventListener('unhandledrejection', event =>"
    "   send('page-error', event.reason?.message ?? String(event.reason)));"
    " const requestFailed = url => {"
    "   try { send('request-error', new URL(url, document.baseURI).href); } catch {}"
    " };"
    " const nativeFetch = window.fetch;"
    " window.fetch = function (input, init) {"
    "   let request;"
    "   try { request = new Request(input, init); }"
    "   catch { return nativeFetch.call(this, input, init); }"
    "   return nativeFetch.call(this, request).catch(error => {"
    "     if (error instanceof TypeError) requestFailed(request.url);"
    "     throw error;"
    "   });"
    " };"
    " const urls = new WeakMap();"
    " const nativeOpen = XMLHttpRequest.prototype.open;"
    " XMLHttpRequest.prototype.open = function (method, url) {"
    "   const opened = nativeOpen.apply(this, arguments);"
    "   if (!urls.has(this)) this.addEventListener('error', () => requestFailed(urls.get(this)));"
    "   urls.set(this, url);"
    "   return opened;"
    " };"
    "})();";

static const char run_probe[] =
    "const target = (0, eval)(expression);"
    "const value = await (typeof target === 'function' ? target() : target);"
    "return JSON.stringify(value, (_key, item) => typeof item === 'bigint' ? Number(item) : item) ?? 'null';";

static void emit(const char *kind, const char *text)
{
    g_autoptr(JsonBuilder) builder = json_builder_new();
    json_builder_begin_object(builder);
    json_builder_set_member_name(builder, "kind");
    json_builder_add_string_value(builder, kind);
    json_builder_set_member_name(builder, "text");
    json_builder_add_string_value(builder, text);
    json_builder_end_object(builder);
    g_autoptr(JsonNode) node = json_builder_get_root(builder);
    g_autofree char *json = json_to_string(node, FALSE);
    g_print("%s\n", json);
}

static void script_message(WebKitUserContentManager *content, JSCValue *message, gpointer data)
{
    (void)content;
    (void)data;
    g_autoptr(JSCValue) kind_value = jsc_value_object_get_property(message, "kind");
    g_autoptr(JSCValue) text_value = jsc_value_object_get_property(message, "text");
    if (!jsc_value_is_string(kind_value) || !jsc_value_is_string(text_value))
        return;
    g_autofree char *kind = jsc_value_to_string(kind_value);
    g_autofree char *text = jsc_value_to_string(text_value);
    if (!g_strcmp0(kind, "console") || !g_strcmp0(kind, "page-error") ||
        !g_strcmp0(kind, "resource-error") || !g_strcmp0(kind, "request-error"))
        emit(kind, text);
}

static gboolean extension_message(WebKitWebView *view, WebKitUserMessage *message, gpointer data)
{
    (void)view;
    (void)data;
    const char *kind = webkit_user_message_get_name(message);
    const char *text = g_variant_get_string(webkit_user_message_get_parameters(message), NULL);
    emit(kind, text);
    return TRUE;
}

static void resource_failed(WebKitWebResource *resource, GError *error, gpointer data)
{
    (void)error;
    (void)data;
    emit("network-failed", webkit_web_resource_get_uri(resource));
}

static void resource_finished(WebKitWebResource *resource, gpointer data)
{
    (void)data;
    WebKitURIResponse *response = webkit_web_resource_get_response(resource);
    if (response && webkit_uri_response_get_status_code(response) >= 400) {
        g_autofree char *message = g_strdup_printf("%u %s", webkit_uri_response_get_status_code(response),
                                                  webkit_uri_response_get_uri(response));
        emit("http-error", message);
    }
}

static void resource_started(WebKitWebView *view, WebKitWebResource *resource,
                             WebKitURIRequest *request, gpointer data)
{
    (void)view;
    (void)request;
    (void)data;
    g_signal_connect(resource, "failed", G_CALLBACK(resource_failed), NULL);
    g_signal_connect(resource, "finished", G_CALLBACK(resource_finished), NULL);
}

static void probe_finished(GObject *source, GAsyncResult *result, gpointer data)
{
    Probe *probe = data;
    g_autoptr(GError) error = NULL;
    g_autoptr(JSCValue) value =
        webkit_web_view_call_async_javascript_function_finish(WEBKIT_WEB_VIEW(source), result, &error);
    if (value) {
        g_autofree char *json = jsc_value_to_string(value);
        emit("probe", json);
    } else {
        emit("probe-error", error->message);
    }
    g_main_loop_quit(probe->loop);
}

static gboolean run_after_settle(gpointer data)
{
    Probe *probe = data;
    if (!probe->expression) {
        g_main_loop_quit(probe->loop);
        return G_SOURCE_REMOVE;
    }
    GVariantDict arguments;
    g_variant_dict_init(&arguments, NULL);
    g_variant_dict_insert(&arguments, "expression", "s", probe->expression);
    g_autoptr(GVariant) values = g_variant_ref_sink(g_variant_dict_end(&arguments));
    webkit_web_view_call_async_javascript_function(
        probe->view, run_probe, -1, values, NULL, NULL, NULL, probe_finished, probe);
    return G_SOURCE_REMOVE;
}

static void load_changed(WebKitWebView *view, WebKitLoadEvent event, gpointer data)
{
    (void)view;
    Probe *probe = data;
    if (event == WEBKIT_LOAD_FINISHED && !probe->settled) {
        probe->settled = TRUE;
        g_timeout_add(2000, run_after_settle, probe);
    }
}

static gboolean timed_out(gpointer data)
{
    Probe *probe = data;
    emit("timeout", "The page or probe did not finish in 30 seconds");
    g_main_loop_quit(probe->loop);
    return G_SOURCE_REMOVE;
}

int main(int argc, char **argv)
{
    const char *extension_dir = g_getenv("VERSTEHEN_WEBKIT_EXTENSION_DIR");
    if (argc < 2 || argc > 3 || !extension_dir) {
        g_printerr("Usage: VERSTEHEN_WEBKIT_EXTENSION_DIR=... probe HTML_FILE [EXPRESSION]\n");
        return 2;
    }
    g_autofree char *html = NULL;
    g_autoptr(GError) error = NULL;
    if (!g_file_get_contents(argv[1], &html, NULL, &error)) {
        g_printerr("%s\n", error->message);
        return 2;
    }

    gtk_init();
    g_autoptr(WebKitWebContext) context = webkit_web_context_new();
    webkit_web_context_set_web_process_extensions_directory(context, extension_dir);
    g_autoptr(WebKitNetworkSession) session = webkit_network_session_new_ephemeral();
    g_autoptr(WebKitUserContentManager) content = webkit_user_content_manager_new();
    g_signal_connect(content, "script-message-received::diagnostics", G_CALLBACK(script_message), NULL);
    webkit_user_content_manager_register_script_message_handler(content, "diagnostics", NULL);
    WebKitUserScript *script = webkit_user_script_new(
        diagnostics, WEBKIT_USER_CONTENT_INJECT_ALL_FRAMES, WEBKIT_USER_SCRIPT_INJECT_AT_DOCUMENT_START,
        NULL, NULL);
    webkit_user_content_manager_add_script(content, script);
    webkit_user_script_unref(script);

    WebKitWebView *view = g_object_new(WEBKIT_TYPE_WEB_VIEW, "web-context", context,
                                      "network-session", session, "user-content-manager", content, NULL);
    WebKitSettings *settings = webkit_web_view_get_settings(view);
    webkit_settings_set_enable_html5_local_storage(settings, FALSE);
    GtkWindow *window = GTK_WINDOW(gtk_window_new());
    gtk_window_set_default_size(window, 1280, 720);
    gtk_window_set_child(window, GTK_WIDGET(view));
    gtk_window_present(window);

    g_autoptr(GMainLoop) loop = g_main_loop_new(NULL, FALSE);
    Probe probe = {.loop = loop, .view = view, .expression = argc == 3 ? argv[2] : NULL};
    g_signal_connect(view, "user-message-received", G_CALLBACK(extension_message), NULL);
    g_signal_connect(view, "resource-load-started", G_CALLBACK(resource_started), NULL);
    g_signal_connect(view, "load-changed", G_CALLBACK(load_changed), &probe);
    g_timeout_add_seconds(30, timed_out, &probe);
    g_autofree char *version = g_strdup_printf("%u.%u.%u", webkit_get_major_version(),
                                              webkit_get_minor_version(), webkit_get_micro_version());
    emit("engine", version);
    g_autofree char *encoded = g_base64_encode((const guchar *)html, strlen(html));
    g_autofree char *uri = g_strconcat("data:text/html;charset=utf-8;base64,", encoded, NULL);
    webkit_web_view_load_uri(view, uri);
    g_main_loop_run(loop);
    gtk_window_destroy(window);
    return 0;
}
