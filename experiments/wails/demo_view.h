#ifndef VERSTEHEN_DEMO_VIEW_H
#define VERSTEHEN_DEMO_VIEW_H

#include <stdint.h>

typedef struct DemoView DemoView;
typedef void (*DemoEvent)(uintptr_t handle, const char *kind, const char *text);

DemoView *demo_view_start(void *window, const char *html, const char *expression, const char *extension_dir,
                          DemoEvent report, uintptr_t handle);
void demo_view_abort(DemoView *demo);

#endif
