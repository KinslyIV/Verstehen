#include "../demo_view.h"

#include <gtk/gtk.h>
#include <json-glib/json-glib.h>
#include <webkit/webkit.h>

static void emit(uintptr_t handle, const char *kind, const char *text)
{
    if (g_str_equal(kind, "finished")) {
        g_main_loop_quit((GMainLoop *)handle);
        return;
    }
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
    g_autoptr(GMainLoop) loop = g_main_loop_new(NULL, FALSE);
    g_autofree char *version = g_strdup_printf("%u.%u.%u", webkit_get_major_version(),
                                              webkit_get_minor_version(), webkit_get_micro_version());
    emit((uintptr_t)loop, "engine", version);
    GtkWindow *window = GTK_WINDOW(gtk_window_new());
    gtk_window_set_default_size(window, 1280, 720);
    gtk_window_set_child(window, gtk_box_new(GTK_ORIENTATION_VERTICAL, 0));
    gtk_window_present(window);
    if (!demo_view_start(window, html, argc == 3 ? argv[2] : "", extension_dir, emit, (uintptr_t)loop)) {
        gtk_window_destroy(window);
        return 2;
    }
    g_main_loop_run(loop);
    gtk_window_destroy(window);
    return 0;
}
