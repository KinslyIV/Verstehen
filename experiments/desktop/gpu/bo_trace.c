/* LD_PRELOAD: logs every amdgpu buffer allocated, imported and freed, with who asked for it.
   gcc -shared -fPIC -O1 -I/usr/include/libdrm bo_trace.c -o bo_trace.so -ldl -lpthread */
#define _GNU_SOURCE
#include <amdgpu.h>
#include <dlfcn.h>
#include <execinfo.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int log_fd = -1;
static pid_t log_pid;

/* The real function: Mesa loads libdrm_amdgpu privately, so RTLD_NEXT alone cannot see it. */
static void *real(const char *name) {
    void *found = dlsym(RTLD_NEXT, name);
    if (found) return found;
    void *library = dlopen("libdrm_amdgpu.so.1", RTLD_NOW | RTLD_LOCAL);
    return library ? dlsym(library, name) : NULL;
}

static void record(const char *line, int length) {
    const char *dir = getenv("BO_TRACE_DIR");
    if (!dir) return;
    if (log_pid != getpid()) {
        char path[512];
        snprintf(path, sizeof path, "%s/%d.log", dir, getpid());
        log_fd = open(path, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0600);
        log_pid = getpid();
    }
    if (log_fd >= 0 && write(log_fd, line, length) != length) log_fd = -1;
}

/* The libraries on the stack outside the driver, innermost first, with a symbol when exported. */
static int callers(char *out, int room) {
    void *frames[48];
    int count = backtrace(frames, 48), used = 0;
    char last[128] = "";
    for (int i = 2; i < count && used < room - 160; i++) {
        Dl_info info;
        if (!dladdr(frames[i], &info) || !info.dli_fname) continue;
        const char *name = strrchr(info.dli_fname, '/');
        name = name ? name + 1 : info.dli_fname;
        if (strstr(name, "libgallium") || strstr(name, "libdrm") || strstr(name, "bo_trace")) continue;
        char entry[128];
        snprintf(entry, sizeof entry, "%.40s!%.80s", name, info.dli_sname ? info.dli_sname : "");
        if (strcmp(entry, last) == 0) continue;
        strcpy(last, entry);
        used += snprintf(out + used, room - used, "%s|", entry);
    }
    out[used] = 0;
    return used;
}

static void allocated(char kind, const void *handle, unsigned long long size, unsigned heap) {
    char line[2400], stack[2200], thread[32] = "?";
    pthread_getname_np(pthread_self(), thread, sizeof thread);
    callers(stack, sizeof stack);
    int length = snprintf(line, sizeof line, "%c\t%p\t%llu\t%u\t%s\t%s\n", kind, handle, size, heap,
                          thread, stack);
    record(line, length < (int)sizeof line ? length : (int)sizeof line - 1);
}

int amdgpu_bo_alloc(amdgpu_device_handle dev, struct amdgpu_bo_alloc_request *request,
                    amdgpu_bo_handle *handle) {
    static int (*next)(amdgpu_device_handle, struct amdgpu_bo_alloc_request *, amdgpu_bo_handle *);
    if (!next) next = real("amdgpu_bo_alloc");
    int result = next(dev, request, handle);
    if (!result) allocated('A', *handle, request->alloc_size, request->preferred_heap);
    return result;
}

int amdgpu_bo_import(amdgpu_device_handle dev, enum amdgpu_bo_handle_type type, uint32_t shared,
                     struct amdgpu_bo_import_result *output) {
    static int (*next)(amdgpu_device_handle, enum amdgpu_bo_handle_type, uint32_t,
                       struct amdgpu_bo_import_result *);
    if (!next) next = real("amdgpu_bo_import");
    int result = next(dev, type, shared, output);
    if (!result) allocated('I', output->buf_handle, output->alloc_size, 0);
    return result;
}

int amdgpu_bo_free(amdgpu_bo_handle handle) {
    static int (*next)(amdgpu_bo_handle);
    if (!next) next = real("amdgpu_bo_free");
    char line[64];
    record(line, snprintf(line, sizeof line, "F\t%p\n", (void *)handle));
    return next(handle);
}
