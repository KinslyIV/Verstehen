#include "demo_view.h"

#include <gtk/gtk.h>
#include <webkit/webkit.h>

struct DemoView {
    GtkOverlay *host;
    WebKitWebView *view;
    WebKitUserContentManager *content;
    GCancellable *cancel;
    char *uri;
    char *expression;
    DemoEvent report;
    uintptr_t handle;
    guint deadline;
    guint settle;
    guint refs;
    gboolean ready;
    gboolean committed;
    gboolean settling;
    gboolean finished;
};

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

static void emit(DemoView *demo, const char *kind, const char *text)
{
    if (!demo->finished && text)
        demo->report(demo->handle, kind, text);
}

static DemoView *retain(DemoView *demo)
{
    demo->refs++;
    return demo;
}

static void release(DemoView *demo)
{
    if (--demo->refs)
        return;
    g_object_unref(demo->cancel);
    g_free(demo->expression);
    g_free(demo->uri);
    g_free(demo);
}

static void release_resource(gpointer data, GClosure *closure)
{
    (void)closure;
    release(data);
}

void demo_view_abort(DemoView *demo)
{
    demo->finished = TRUE;
    if (demo->deadline)
        g_source_remove(demo->deadline);
    if (demo->settle)
        g_source_remove(demo->settle);
    g_cancellable_cancel(demo->cancel);
    g_signal_handlers_disconnect_by_data(demo->content, demo);
    g_signal_handlers_disconnect_by_data(demo->view, demo);
    gtk_overlay_remove_overlay(demo->host, GTK_WIDGET(demo->view));
    g_object_unref(demo->host);
    demo->report(demo->handle, "finished", "");
    release(demo);
}

static void script_message(WebKitUserContentManager *content, JSCValue *message, gpointer data)
{
    (void)content;
    if (!jsc_value_is_object(message))
        return;
    g_autoptr(JSCValue) kind_value = jsc_value_object_get_property(message, "kind");
    g_autoptr(JSCValue) text_value = jsc_value_object_get_property(message, "text");
    if (!jsc_value_is_string(kind_value) || !jsc_value_is_string(text_value))
        return;
    g_autofree char *kind = jsc_value_to_string(kind_value);
    g_autofree char *text = jsc_value_to_string(text_value);
    if (g_str_equal(kind, "console") || g_str_equal(kind, "page-error") ||
        g_str_equal(kind, "resource-error") || g_str_equal(kind, "request-error"))
        emit(data, kind, text);
}

static gboolean extension_message(WebKitWebView *view, WebKitUserMessage *message, gpointer data)
{
    DemoView *demo = data;
    const char *kind = webkit_user_message_get_name(message);
    GVariant *parameters = webkit_user_message_get_parameters(message);
    if (parameters && g_variant_is_of_type(parameters, G_VARIANT_TYPE_STRING))
        emit(demo, kind, g_variant_get_string(parameters, NULL));
    if (g_str_equal(kind, "extension-ready") && !demo->ready) {
        demo->ready = TRUE;
        webkit_web_view_load_uri(view, demo->uri);
    }
    return TRUE;
}

static void resource_failed(WebKitWebResource *resource, GError *error, gpointer data)
{
    (void)error;
    emit(data, "network-failed", webkit_web_resource_get_uri(resource));
}

static void resource_finished(WebKitWebResource *resource, gpointer data)
{
    WebKitURIResponse *response = webkit_web_resource_get_response(resource);
    if (response && webkit_uri_response_get_status_code(response) >= 400) {
        g_autofree char *message = g_strdup_printf("%u %s", webkit_uri_response_get_status_code(response),
                                                  webkit_uri_response_get_uri(response));
        emit(data, "http-error", message);
    }
}

static void resource_started(WebKitWebView *view, WebKitWebResource *resource,
                             WebKitURIRequest *request, gpointer data)
{
    (void)view;
    (void)request;
    DemoView *demo = data;
    if (!demo->ready)
        return;
    g_signal_connect_data(resource, "failed", G_CALLBACK(resource_failed),
                          retain(demo), release_resource, 0);
    g_signal_connect_data(resource, "finished", G_CALLBACK(resource_finished),
                          retain(demo), release_resource, 0);
}

static void probe_finished(GObject *source, GAsyncResult *result, gpointer data)
{
    DemoView *demo = data;
    g_autoptr(GError) error = NULL;
    g_autoptr(JSCValue) value =
        webkit_web_view_call_async_javascript_function_finish(WEBKIT_WEB_VIEW(source), result, &error);
    if (!demo->finished) {
        if (value) {
            g_autofree char *json = jsc_value_to_string(value);
            emit(demo, "probe", json);
        } else {
            emit(demo, "probe-error", error->message);
        }
        demo_view_abort(demo);
    }
    release(demo);
}

static gboolean run_after_settle(gpointer data)
{
    DemoView *demo = data;
    demo->settle = 0;
    if (!*demo->expression) {
        demo_view_abort(demo);
        return G_SOURCE_REMOVE;
    }
    GVariantDict arguments;
    g_variant_dict_init(&arguments, NULL);
    g_variant_dict_insert(&arguments, "expression", "s", demo->expression);
    g_autoptr(GVariant) values = g_variant_ref_sink(g_variant_dict_end(&arguments));
    webkit_web_view_call_async_javascript_function(
        demo->view, run_probe, -1, values, NULL, NULL, demo->cancel, probe_finished, retain(demo));
    return G_SOURCE_REMOVE;
}

static void load_changed(WebKitWebView *view, WebKitLoadEvent event, gpointer data)
{
    DemoView *demo = data;
    if (event == WEBKIT_LOAD_COMMITTED) {
        if (g_strcmp0(webkit_web_view_get_uri(view), demo->uri) == 0) {
            demo->committed = TRUE;
        } else if (demo->committed) {
            emit(demo, "page-error", "The demo navigated away before the check finished.");
            demo_view_abort(demo);
            return;
        }
    }
    if (event == WEBKIT_LOAD_FINISHED && demo->committed && !demo->settling) {
        demo->settling = TRUE;
        demo->settle = g_timeout_add(2000, run_after_settle, demo);
    }
}

static gboolean timed_out(gpointer data)
{
    DemoView *demo = data;
    demo->deadline = 0;
    if (demo->ready)
        emit(demo, "timeout", "The page or probe did not finish in 30 seconds");
    else
        emit(demo, "checker-error", "The WebKit request guard did not start.");
    demo_view_abort(demo);
    return G_SOURCE_REMOVE;
}

static void process_terminated(WebKitWebView *view, WebKitWebProcessTerminationReason reason,
                               gpointer data)
{
    (void)view;
    (void)reason;
    DemoView *demo = data;
    emit(demo, "checker-error", "The WebKit demo process stopped.");
    demo_view_abort(demo);
}

static gboolean decide_policy(WebKitWebView *view, WebKitPolicyDecision *decision,
                              WebKitPolicyDecisionType type, gpointer data)
{
    (void)view;
    (void)data;
    if (type == WEBKIT_POLICY_DECISION_TYPE_NEW_WINDOW_ACTION ||
        (type == WEBKIT_POLICY_DECISION_TYPE_RESPONSE &&
         !webkit_response_policy_decision_is_mime_type_supported(WEBKIT_RESPONSE_POLICY_DECISION(decision)))) {
        webkit_policy_decision_ignore(decision);
        return TRUE;
    }
    return FALSE;
}

static gboolean dismiss_script_dialog(WebKitWebView *view, WebKitScriptDialog *dialog, gpointer data)
{
    (void)view;
    (void)dialog;
    (void)data;
    return TRUE;
}

static gboolean dismiss_print(WebKitWebView *view, WebKitPrintOperation *print, gpointer data)
{
    (void)view;
    (void)print;
    (void)data;
    return TRUE;
}

static gboolean dismiss_file_chooser(WebKitWebView *view, WebKitFileChooserRequest *request, gpointer data)
{
    (void)view;
    (void)data;
    webkit_file_chooser_request_cancel(request);
    return TRUE;
}

static void cover_demo(GtkDrawingArea *area, cairo_t *cr, int width, int height, gpointer data)
{
    (void)area;
    (void)width;
    (void)height;
    (void)data;
    cairo_set_source_rgb(cr, 15.0 / 255, 16.0 / 255, 16.0 / 255);
    cairo_paint(cr);
}

static GtkOverlay *demo_host(GtkWindow *window)
{
    GtkOverlay *host = g_object_get_data(G_OBJECT(window), "verstehen-demo-host");
    if (host)
        return host;
    GtkWidget *content = gtk_window_get_child(window);
    if (!content)
        return NULL;
    GtkWidget *focus = gtk_window_get_focus(window);
    if (focus)
        g_object_ref(focus);
    host = GTK_OVERLAY(gtk_overlay_new());
    GtkWidget *cover = gtk_drawing_area_new();
    gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(cover), cover_demo, NULL, NULL);
    gtk_widget_set_can_target(cover, FALSE);
    gtk_overlay_add_overlay(host, cover);
    g_object_ref(content);
    gtk_window_set_child(window, NULL);
    gtk_overlay_add_overlay(host, content);
    gtk_overlay_set_measure_overlay(host, content, TRUE);
    g_object_unref(content);
    gtk_window_set_child(window, GTK_WIDGET(host));
    if (focus) {
        gtk_window_set_focus(window, focus);
        g_object_unref(focus);
    }
    g_object_set_data(G_OBJECT(window), "verstehen-demo-host", host);
    g_object_set_data(G_OBJECT(host), "verstehen-demo-cover", cover);
    return host;
}

DemoView *demo_view_start(void *window, const char *html, const char *expression, const char *extension_dir,
                          DemoEvent report, uintptr_t handle)
{
    GtkOverlay *host = demo_host(GTK_WINDOW(window));
    if (!host)
        return NULL;
    DemoView *demo = g_new0(DemoView, 1);
    demo->refs = 1;
    demo->report = report;
    demo->handle = handle;
    demo->expression = g_strdup(expression);
    demo->cancel = g_cancellable_new();
    g_autofree char *encoded = g_base64_encode((const guchar *)html, strlen(html));
    demo->uri = g_strconcat("data:text/html;charset=utf-8;base64,", encoded, NULL);

    g_autoptr(WebKitWebContext) context = webkit_web_context_new();
    webkit_web_context_set_web_process_extensions_directory(context, extension_dir);
    g_autoptr(WebKitNetworkSession) session = webkit_network_session_new_ephemeral();
    g_autoptr(WebKitUserContentManager) content = webkit_user_content_manager_new();
    demo->content = content;
    g_signal_connect(content, "script-message-received::diagnostics", G_CALLBACK(script_message), demo);
    webkit_user_content_manager_register_script_message_handler(content, "diagnostics", NULL);
    WebKitUserScript *script = webkit_user_script_new(
        diagnostics, WEBKIT_USER_CONTENT_INJECT_ALL_FRAMES, WEBKIT_USER_SCRIPT_INJECT_AT_DOCUMENT_START,
        NULL, NULL);
    webkit_user_content_manager_add_script(content, script);
    webkit_user_script_unref(script);

    demo->view = g_object_new(WEBKIT_TYPE_WEB_VIEW, "web-context", context,
                             "network-session", session, "user-content-manager", content, NULL);
    WebKitSettings *settings = webkit_web_view_get_settings(demo->view);
    webkit_settings_set_enable_html5_local_storage(settings, FALSE);
    webkit_settings_set_javascript_can_open_windows_automatically(settings, FALSE);
    webkit_web_view_set_is_muted(demo->view, TRUE);
    g_signal_connect(demo->view, "user-message-received", G_CALLBACK(extension_message), demo);
    g_signal_connect(demo->view, "resource-load-started", G_CALLBACK(resource_started), demo);
    g_signal_connect(demo->view, "load-changed", G_CALLBACK(load_changed), demo);
    g_signal_connect(demo->view, "web-process-terminated", G_CALLBACK(process_terminated), demo);
    g_signal_connect(demo->view, "decide-policy", G_CALLBACK(decide_policy), demo);
    g_signal_connect(demo->view, "script-dialog", G_CALLBACK(dismiss_script_dialog), demo);
    g_signal_connect(demo->view, "print", G_CALLBACK(dismiss_print), demo);
    g_signal_connect(demo->view, "run-file-chooser", G_CALLBACK(dismiss_file_chooser), demo);

    demo->host = g_object_ref(host);
    GtkWidget *cover = g_object_get_data(G_OBJECT(demo->host), "verstehen-demo-cover");
    GtkWidget *checker = GTK_WIDGET(demo->view);
    gtk_widget_set_focusable(checker, FALSE);
    gtk_widget_set_can_target(checker, FALSE);
    gtk_accessible_update_state(GTK_ACCESSIBLE(checker), GTK_ACCESSIBLE_STATE_HIDDEN, TRUE, -1);
    gtk_widget_set_size_request(checker, 1280, 720);
    gtk_widget_set_halign(checker, GTK_ALIGN_START);
    gtk_widget_set_valign(checker, GTK_ALIGN_START);
    gtk_overlay_add_overlay(demo->host, checker);
    gtk_widget_insert_before(checker, GTK_WIDGET(demo->host), cover);
    gtk_overlay_set_clip_overlay(demo->host, checker, TRUE);
    demo->deadline = g_timeout_add_seconds(30, timed_out, demo);
    webkit_web_view_load_uri(demo->view, "about:blank");
    return demo;
}
